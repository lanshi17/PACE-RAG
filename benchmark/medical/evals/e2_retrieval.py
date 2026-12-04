"""E2 — retrieval-only evaluation on MedHopQA and TREC-COVID topics."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from itertools import islice

from benchmark.medical.data_ops.corpus import _chunk_text, build_base_corpus
from benchmark.medical.data_ops.datasets import (
    QARecord,
    load_medhopqa,
    load_trec_covid_qrels,
    load_trec_covid_topics,
)
from benchmark.medical.evals.metrics import mrr_at_k, ndcg_at_k, recall_at_k
from benchmark.medical.infra import TOP_KS
from benchmark.medical.retrievers.base import CorpusIndex, RetrievalHit
from benchmark.medical.runner.harness import RESULTS, save_results
from benchmark.medical.stats import MeanCI, mean_ci
from benchmark.medical.systems.base import RAGSystem

OUT = RESULTS / "e2"

Retriever = Callable[[str, int], list[RetrievalHit]]


def _max_k(ks: tuple[int, ...]) -> int:
    if not ks or min(ks) < 1:
        raise ValueError("ks must contain positive cutoffs")
    return max(ks)


def _medhopqa_gold(questions: list[QARecord]) -> dict[str, set[str]]:
    chunks = build_base_corpus()
    gold_by_doc: dict[str, set[str]] = {
        f"medhop-validation-{i}": set() for i in range(len(questions))
    }
    for chunk in chunks:
        if (gold := gold_by_doc.get(chunk.doc_id)) is not None:
            gold.add(chunk.chunk_id)

    gold_by_qid: dict[str, set[str]] = {}
    qids_by_text: dict[str, set[str]] = {}
    for i, question in enumerate(questions):
        doc_id = f"medhop-validation-{i}"
        gold = gold_by_doc[doc_id]
        gold_by_qid[question.qid] = gold
        if not gold:
            # Dedup uses text prefixes, so a matching prefix alone cannot
            # establish relevance. Require an exact normalized chunk window.
            for window in _chunk_text(question.context, doc_id, "medhopqa"):
                qids_by_text.setdefault(window.text, set()).add(question.qid)
    if qids_by_text:
        for chunk in chunks:
            for qid in qids_by_text.get(chunk.text, ()):
                gold_by_qid[qid].add(chunk.chunk_id)
    return gold_by_qid


def _evaluate_medhopqa(
    systems: Mapping[str, RAGSystem | Retriever],
    ks: tuple[int, ...],
    *,
    concurrency: int,
    reuse_prefixes: bool,
) -> tuple[dict, list[dict]]:
    max_k = _max_k(ks)
    if concurrency < 1:
        raise ValueError("concurrency must be positive")

    questions = load_medhopqa(split="validation")
    gold_by_qid = _medhopqa_gold(questions)
    evaluated = []
    excluded = []
    for question in questions:
        if gold_by_qid[question.qid]:
            evaluated.append(question)
        else:
            excluded.append(question.qid)
    if not evaluated:
        raise ValueError("No MedHopQA validation gold chunks found in the base corpus")

    summaries: dict[str, dict[str, MeanCI]] = {}
    rows: list[dict] = []
    for name, system in systems.items():
        retrieve = getattr(system, "retrieve", system)

        def score(question: QARecord) -> tuple[QARecord, dict[str, float], list[str] | None]:
            gold = gold_by_qid[question.qid]
            grades = dict.fromkeys(gold, 1)
            ranking = (
                [hit.chunk_id for hit in islice(retrieve(question.question, max_k), max_k)]
                if reuse_prefixes else None
            )
            metrics = {}
            for k in ks:
                ids = ranking if ranking is not None else [
                    hit.chunk_id for hit in islice(retrieve(question.question, k), k)
                ]
                metrics[f"recall@{k}"] = recall_at_k(ids, gold, k)
                metrics[f"mrr@{k}"] = mrr_at_k(ids, gold, k)
                metrics[f"ndcg@{k}"] = ndcg_at_k(ids, grades, k)
            return question, metrics, ranking

        values: dict[str, list[float]] = {}

        def collect(result: tuple[QARecord, dict[str, float], list[str] | None]) -> None:
            question, metrics, ranking = result
            for metric, value in metrics.items():
                values.setdefault(metric, []).append(value)
            if ranking is not None:
                rows.append({
                    "system": name,
                    "qid": question.qid,
                    "question": question.question,
                    "gold_chunk_ids": sorted(gold_by_qid[question.qid]),
                    "retrieved_chunk_ids": ranking,
                    "metrics": metrics,
                })

        pending = iter(evaluated)
        if concurrency == 1:
            for result in map(score, pending):
                collect(result)
        else:
            # Warm the retriever's lazy index before issuing concurrent queries.
            collect(score(next(pending)))
            with ThreadPoolExecutor(max_workers=concurrency) as executor:
                for result in executor.map(score, pending):
                    collect(result)
        summaries[name] = {metric: mean_ci(scores) for metric, scores in values.items()}

    return {
        "eval": "e2",
        "dataset": "medhopqa",
        "split": "validation",
        "n_questions": len(questions),
        "n_evaluated": len(evaluated),
        "n_excluded_empty_gold": len(excluded),
        "excluded_empty_gold_qids": excluded,
        "systems": summaries,
    }, rows


def eval_retrieval_medhopqa(
    systems: Mapping[str, RAGSystem | Retriever],
    ks: tuple[int, ...] = TOP_KS,
    concurrency: int = 1,
) -> dict:
    """Retrieve separately at each k and report coverage alongside the scores."""
    summary, _ = _evaluate_medhopqa(systems, ks, concurrency=concurrency, reuse_prefixes=False)
    return summary


def eval_retrieval(
    systems: Mapping[str, RAGSystem], ks: tuple[int, ...] = TOP_KS,
) -> dict[str, dict[str, MeanCI]]:
    """Score prefixes of one max-k retrieval per question and save E2 artifacts."""
    summary, rows = _evaluate_medhopqa(systems, ks, concurrency=1, reuse_prefixes=True)
    summaries = summary["systems"]
    summary["systems"] = {
        name: {metric: asdict(ci) for metric, ci in metrics.items()}
        for name, metrics in summaries.items()
    }
    save_results(rows, OUT / "e2_raw.jsonl")
    (OUT / "e2_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summaries


def _load_trec_covid() -> tuple[list[dict[str, str]], dict[str, dict[str, int]]]:
    topics = load_trec_covid_topics()
    qrels = load_trec_covid_qrels()
    return topics, {topic["number"]: qrels.get(topic["number"], {}) for topic in topics}


def trec_covid_relevance() -> dict[str, dict[str, int]]:
    """Return original TREC-COVID judgments, keyed by topic and CORD-19 ID."""
    _, qrels = _load_trec_covid()
    return qrels


def eval_trec_covid(
    retriever_callable: Retriever, index: CorpusIndex, ks: tuple[int, ...] = TOP_KS,
) -> dict:
    """Retrieve for TREC-COVID topics without treating unmatched IDs as misses."""
    max_k = _max_k(ks)
    topics, qrels = _load_trec_covid()
    judged = {doc_id for judgments in qrels.values() for doc_id in judgments}
    if not judged:
        raise ValueError("No TREC-COVID judgments for the loaded topics")
    matched = {chunk.doc_id for chunk in index.chunks if chunk.doc_id in judged}
    return {
        "coverage": len(matched) / len(judged),
        "reason": None if matched else "cord19_docids_not_in_corpus",
        "n_topics": len(topics),
        "n_judged_docids": len(judged),
        "n_covered_docids": len(matched),
        "ks": ks,
        "rankings": {
            topic["number"]: [
                hit.doc_id for hit in retriever_callable(topic["query"], max_k)[:max_k]
            ]
            for topic in topics
        },
    }

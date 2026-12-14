"""E2 — retrieval-only evaluation on MedHopQA and TREC-COVID topics."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from itertools import islice
from pathlib import Path
from typing import cast

from benchmark.medical.data_ops.corpus import _chunk_text, build_base_corpus
from benchmark.medical.data_ops.datasets import (
    QARecord,
    load_medhopqa,
    load_trec_covid_docids,
    load_trec_covid_qrels,
    load_trec_covid_topics,
)
from benchmark.medical.evals.metrics import mrr_at_k, ndcg_at_k, recall_at_k
from benchmark.medical.infra import TOP_KS
from benchmark.medical.retrievers.base import CorpusIndex, RetrievalHit
from benchmark.medical.runner.harness import RESULTS, save_results
from benchmark.medical.stats import MeanCI, mean_ci, paired_bootstrap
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
        retrieve = cast(Retriever, getattr(system, "retrieve", system))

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
        "ndcg_discount": "1 / log2(rank + 1), rank starts at 1",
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


def eval_trec_covid(
    systems: Mapping[str, RAGSystem], index: CorpusIndex, ks: tuple[int, ...] = TOP_KS,
    *, protocol: dict | None = None, textless_docs: frozenset[str] = frozenset(),
    output_dir: Path | None = None,
) -> dict:
    """Score TREC-COVID Complete on the frozen July 16 document universe."""
    max_k = _max_k(ks)
    if not systems or len(set(ks)) != len(ks) or 10 not in ks:
        raise ValueError("TREC-COVID needs systems and distinct cutoffs including 10")
    topics = {topic["number"]: topic["query"] for topic in load_trec_covid_topics()}
    qrels = load_trec_covid_qrels()
    docids = load_trec_covid_docids()
    indexed = {chunk.doc_id for chunk in index.chunks}
    if indexed & textless_docs:
        raise ValueError("TREC-COVID textless documents cannot have indexed chunks")
    seen = indexed | textless_docs
    if seen != docids:
        raise ValueError(f"TREC-COVID needs the July 16 CORD-19 corpus: {len(docids - seen)} missing, "
                         f"{len(seen - docids)} unexpected document IDs")
    if topics.keys() != qrels.keys():
        raise ValueError("TREC-COVID topic and cumulative-qrels IDs differ")
    if any(not set(grades).issubset(docids) for grades in qrels.values()):
        raise ValueError("TREC-COVID judgments refer to documents outside the frozen collection")
    metrics = [f"{metric}@{k}" for k in ks for metric in ("recall", "mrr")] + ["ndcg@10"]
    relevant = {qid: {docid for docid, grade in grades.items() if grade > 0} for qid, grades in qrels.items()}
    rows = []
    scores = {}
    for name, system in systems.items():
        bound = system.with_index(index)
        per_metric: dict[str, list[float]] = {metric: [] for metric in metrics}
        for qid, query in sorted(topics.items(), key=lambda item: int(item[0])):
            retrieved = [hit.doc_id for hit in islice(bound.retrieve(query, max_k), max_k)]
            if set(retrieved) - indexed:
                raise ValueError(f"{name} returned a document not indexed in TREC-COVID Complete")
            values = {}
            for k in ks:
                ranking = list(dict.fromkeys(retrieved[:k]))
                values[f"recall@{k}"] = recall_at_k(ranking, relevant[qid], k)
                values[f"mrr@{k}"] = mrr_at_k(ranking, relevant[qid], k)
                if k == 10:
                    values["ndcg@10"] = ndcg_at_k(ranking, qrels[qid], k)
            for metric, value in values.items():
                per_metric[metric].append(value)
            rows.append({"system": name, "topic": qid, "retrieved_chunk_docids": retrieved, "metrics": values})
        scores[name] = per_metric

    paired = {}
    if "ours" in scores:
        paired = {name: {metric: paired_bootstrap(scores["ours"][metric], values)
                         for metric, values in per_metric.items()}
                  for name, per_metric in scores.items() if name != "ours"}
    summary = {"eval": "e2_trec_covid", "collection": "TREC-COVID Complete", "cord19_release": "2020-07-16",
               "n_topics": len(topics), "n_corpus_docs": len(docids), "n_corpus_chunks": len(index.chunks),
               "n_indexed_docs": len(indexed), "n_textless_docs": len(textless_docs),
               "n_qrels_for_textless_docs": sum(len(grades.keys() & textless_docs) for grades in qrels.values()),
               "top_ks": list(ks), "cutoff_unit": "ranked chunks before CORD-UID deduplication",
               "ranking_protocol": "prefixes of the max-K ranking", "protocol": protocol,
               "ndcg_discount": "1 / log2(rank + 1), rank starts at 1",
               "bootstrap_unit": "topic", "systems": {name: {metric: asdict(mean_ci(values))
                                                               for metric, values in per_metric.items()}
                                                      for name, per_metric in scores.items()},
               "paired_ours_minus_baseline": paired}
    output = output_dir if output_dir is not None else OUT / "trec_covid_complete"
    save_results(rows, output / "items.jsonl")
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary

"""E3 — medical multi-hop reasoning on MedHopQA.

Tests multi-hop evidence synthesis. For each MedHopQA question, the answer
requires combining information across the source abstract(s). Measures:
  Answer Accuracy          — correct choice
  Evidence Recall          — fraction of gold evidence chunks retrieved
  Complete Evidence Recall — fraction of questions with ALL gold evidence retrieved

Because MedHopQA questions embed their source abstract in `context` and the
corpus chunks carry doc_id `medhop-{split}-{row}`, gold evidence is derivable.
"""

from __future__ import annotations

import json
from collections.abc import Collection

from benchmark.medical.data_ops.datasets import load_medhopqa
from benchmark.medical.evals.answer_coverage import coverage_metrics
from benchmark.medical.evals.metrics import complete_evidence_recall, evidence_recall
from benchmark.medical.runner.harness import RESULTS, GenerationRun, _reusable, evaluate_system, is_quota_failure, save_results
from benchmark.medical.stats import mean_ci, paired_bootstrap

OUT = RESULTS / "e3"


def build_gold_map(index, split: str = "validation") -> dict[str, set[str]]:
    """Map MedHopQA qid -> set of gold chunk_ids using corpus doc_ids.

    The corpus is built by iterating the parquet in row order; the loader reads
    the same parquet in row order. So row index i aligns. doc_id is
    f"medhop-{split}-{i}".
    """
    records = load_medhopqa(split)
    gold: dict[str, set[str]] = {}
    # group corpus chunks by doc_id
    by_doc: dict[str, set[str]] = {}
    for c in index.chunks:
        by_doc.setdefault(c.doc_id, set()).add(c.chunk_id)
    for i, rec in enumerate(records):
        doc_id = f"medhop-{split}-{i}"
        gold[rec.qid] = by_doc.get(doc_id, set())
    return gold


def run_e3(
    systems: dict,
    index,
    *,
    split: str = "validation",
    ks: tuple[int, ...] = (5,),
    repeats: int = 3,
    concurrency: int = 24,
    max_questions: int | None = None,
    run: GenerationRun | None = None,
) -> dict:
    records = load_medhopqa(split)
    if max_questions:
        records = records[:max_questions]
    gold_map = build_gold_map(index, split)

    return _run_e3_cells("e3", systems, records, gold_map, ks, repeats, concurrency, run=run)


def _run_e3_cells(eval_name, systems, records, gold_map, ks, repeats, concurrency, *, run=None) -> dict:
    output = run.root / "e3" if run is not None else OUT
    raw_path = output / f"{eval_name}_raw.jsonl"
    merged = {(row["system"], row["qid"], row["k"], row["repeat"]): row for row in _load_e3(raw_path)}

    def checkpoint() -> None:
        temp_path = raw_path.with_suffix(".tmp")
        save_results(list(merged.values()), temp_path)
        temp_path.replace(raw_path)

    for sys_name, system in systems.items():
        print(f"[{eval_name}] {sys_name}", flush=True)
        changed = False
        for k in ks:
            for rep in range(repeats):
                pending = [record for record in records
                           if not _reusable(merged.get((sys_name, record.qid, k, rep)))]
                if not pending:
                    continue
                rows = evaluate_system(system, pending, k=k, repeat=rep, concurrency=concurrency,
                                       stop_on_quota=True, run=run)
                for row in rows:
                    row["eval"] = eval_name
                    gold = gold_map[row["qid"]]
                    retrieved = row["context_ids"]
                    row["evidence_recall"] = evidence_recall(retrieved, gold)
                    row["complete_evidence_recall"] = complete_evidence_recall(retrieved, gold)
                    merged[row["system"], row["qid"], k, rep] = row
                changed |= bool(rows)
                print(f"[{eval_name}] {sys_name} k{k} r{rep} attempted={len(rows)}/{len(pending)}", flush=True)
                if any(map(is_quota_failure, rows)):
                    checkpoint()
                    _summarize_e3(eval_name, list(merged.values()), gold_map.keys(), repeats, output_dir=output)
                    raise RuntimeError(f"{eval_name} relay quota exhausted at {sys_name}/k{k}/r{rep}; checkpoint saved")
        if changed:
            checkpoint()
    return _summarize_e3(eval_name, list(merged.values()), gold_map.keys(), repeats, output_dir=output)


def _load_e3(path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def summarize_e3(rows: list[dict], *, question_ids: Collection[str], repeats: int = 3) -> dict:
    """Scope raw logs to the target split and bootstrap per-question repeat means."""
    return _summarize_e3("e3", rows, question_ids, repeats)


def _summarize_e3(eval_name: str, rows: list[dict], question_ids: Collection[str], repeats: int, *, output_dir=None) -> dict:
    groups: dict[tuple[str, int], dict[tuple[str, int], dict]] = {}
    excluded = 0
    for row in rows:
        qid, rep = row["qid"], row["repeat"]
        if qid not in question_ids or not 0 <= rep < repeats:
            excluded += 1
            continue
        attempts = groups.setdefault((row["system"], row["k"]), {})
        key = qid, rep
        if key in attempts:
            raise ValueError(f"Duplicate E3 attempt: {row['system']}, k{row['k']}, {key}")
        attempts[key] = row

    metrics = {"answer_accuracy": "acc", "evidence_recall": "evidence_recall",
               "complete_evidence_recall": "complete_evidence_recall"}
    expected = len(question_ids) * repeats
    summary = {}
    complete: dict[tuple[str, int], dict[str, list[float]]] = {}
    for (system, k), attempts in sorted(groups.items()):
        by_question: dict[str, list[dict]] = {}
        valid_repeats = set()
        for (qid, rep), row in attempts.items():
            if 'error' in (row.get('meta') or {}) or not (row.get('answer_text') or '').strip():
                continue
            by_question.setdefault(qid, []).append(row)
            valid_repeats.add(rep)
        valid = sum(map(len, by_question.values()))
        scores = {
            name: [sum(row[field] for row in items) / len(items) for _, items in sorted(by_question.items())]
            for name, field in metrics.items()
        }
        cell = {
            **coverage_metrics([r for items in by_question.values() for r in items]),
            "system": system, "k": k, "n_questions": len(by_question), "n_repeats": len(valid_repeats),
            "n_valid_attempts": valid, "n_failed_attempts": len(attempts) - valid,
            "n_missing_attempts": expected - len(attempts), "complete": valid == expected,
        }
        for name, values in scores.items():
            ci = mean_ci(values) if values else None
            cell[name] = {"mean": ci.mean, "ci_lo": ci.lo, "ci_hi": ci.hi} if ci else None
        summary[f"{system}|k{k}"] = cell
        if cell["complete"]:
            complete[system, k] = scores

    paired = {}
    for (system, k), baseline in complete.items():
        ours = complete.get(("ours", k))
        if system != "ours" and ours is not None:
            paired[f"{system}|k{k}"] = {name: paired_bootstrap(ours[name], baseline[name]) for name in metrics}
    out = {"eval": eval_name, "target_questions": len(question_ids), "target_repeats": repeats,
           "excluded_out_of_scope_attempts": excluded, "bootstrap_unit": "question",
           "cells": summary, "paired_ours_minus_baseline": paired}
    output = output_dir if output_dir is not None else OUT
    output.mkdir(parents=True, exist_ok=True)
    (output / f"{eval_name}_summary.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


# --- Self-built multi-hop set (自建医学多跳集) -------------------------------

def run_e3_custom(
    systems: dict,
    index,
    *,
    ks: tuple[int, ...] = (5,),
    repeats: int = 3,
    concurrency: int = 24,
    run: GenerationRun | None = None,
) -> dict:
    """Evaluate multi-hop reasoning on the self-built 2-hop dataset.

    Methodology: the two hop evidence statements for each question are injected
    into a copy of the corpus as retrievable chunks with deterministic IDs
    (``mhchop-{qid}-0/1``). Evidence Recall then measures whether a system's
    retrieval surfaces the gold hop chunks; Complete Evidence Recall requires
    BOTH hops. Answer Accuracy measures whether the system chains both facts.
    This is the correct multi-hop measurement: retrieval must find BOTH pieces
    of evidence, and generation must synthesize them.
    """
    aug_index, records, gold_map = prepare_custom_multihop(index)
    bound = {name: system.with_index(aug_index) for name, system in systems.items()}
    return _run_e3_cells("e3_custom", bound, records, gold_map, ks, repeats, concurrency, run=run)


def prepare_custom_multihop(index, *, embedder=None):
    """Return the augmented index, reference questions and two-hop gold IDs."""
    from benchmark.medical.data_ops.corpus import Chunk
    from benchmark.medical.data_ops.datasets import QARecord
    from benchmark.medical.data_ops.multihop_dataset import load_multihop_custom
    from benchmark.medical.retrievers.base import CorpusIndex
    from benchmark.medical.retrievers.shared_api import SharedAPIIndex

    items = load_multihop_custom()

    # Build a corpus copy with the hop evidence injected as retrievable chunks.
    hop_chunks = []
    gold_map: dict[str, set[str]] = {}
    for it in items:
        gold_ids = set()
        for hi, hop_text in enumerate(it["hops"]):
            cid = f"mhchop-{it['qid']}-{hi}"
            hop_chunks.append(Chunk(
                chunk_id=cid, doc_id=f"mhchop-{it['qid']}", text=hop_text,
                source="multihop_custom", version=1, timestamp="2023-01-01",
            ))
            gold_ids.add(cid)
        gold_map[it["qid"]] = gold_ids

    # Re-point every system at the augmented corpus.
    aug_chunks = list(index.chunks) + hop_chunks
    if isinstance(index, SharedAPIIndex):
        aug_index = SharedAPIIndex(aug_chunks, cache_tag="multihop-aug", embedder=embedder)
    else:
        aug_index = CorpusIndex(aug_chunks, cache_tag="multihop-aug")

    records = [
        QARecord(
            qid=it["qid"], question=it["question"], choices=it["choices"],
            answer=it["answer"], answer_text=it["answer_text"],
            dataset="multihop_custom", meta={"hops": it["hops"], "chain": it["chain"]},
        )
        for it in items
    ]

    return aug_index, records, gold_map

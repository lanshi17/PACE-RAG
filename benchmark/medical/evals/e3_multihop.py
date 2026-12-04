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

from benchmark.medical.data_ops.datasets import load_medhopqa
from benchmark.medical.evals.metrics import complete_evidence_recall, evidence_recall
from benchmark.medical.runner.harness import evaluate_system, save_results, RESULTS
from benchmark.medical.stats import aggregate_repeats, mean_ci

OUT = RESULTS / "e3"


def gold_evidence_for(record) -> set[str]:
    """Gold evidence chunk ids for a MedHopQA record.

    The corpus builder indexed validation row i under doc_id medhop-validation-{i}
    and train row i under medhop-train-{i}. record.qid is like 'MH_dev_0'; the
    row order in load_medhopqa matches corpus construction order, so we key by
    the dataset row index carried in meta when available, else parse qid suffix.
    """
    return set()  # populated via build_gold_map using the index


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
) -> dict:
    records = load_medhopqa(split)
    if max_questions:
        records = records[:max_questions]
    gold_map = build_gold_map(index, split)

    all_rows: list[dict] = []
    for sys_name, system in systems.items():
        for k in ks:
            for rep in range(repeats):
                rows = evaluate_system(system, records, k=k, repeat=rep, concurrency=concurrency)
                for r in rows:
                    r["eval"] = "e3"
                    gold = gold_map.get(r["qid"], set())
                    retrieved = set(r.get("context_ids", []))
                    r["evidence_recall"] = evidence_recall(list(retrieved), gold)
                    r["complete_evidence_recall"] = complete_evidence_recall(list(retrieved), gold)
                all_rows.extend(rows)
    save_results(all_rows, OUT / "e3_raw.jsonl")
    return summarize_e3(all_rows, ks=ks)


def summarize_e3(rows: list[dict], *, ks=(5,)) -> dict:
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["system"], r["k"], r["repeat"]), []).append(r)
    cell: dict[tuple, dict[int, list[dict]]] = {}
    for (system, k, rep), items in groups.items():
        cell.setdefault((system, k), {})[rep] = items

    summary: dict[str, dict] = {}
    for (system, k), repmap in sorted(cell.items()):
        key = f"{system}|k{k}"
        reps = sorted(repmap)
        acc = [[it["acc"] for it in repmap[r]] for r in reps]
        er = [[it["evidence_recall"] for it in repmap[r]] for r in reps]
        cer = [[it["complete_evidence_recall"] for it in repmap[r]] for r in reps]
        summary[key] = {
            "system": system, "k": k,
            "answer_accuracy": aggregate_repeats(acc),
            "evidence_recall": aggregate_repeats(er),
            "complete_evidence_recall": aggregate_repeats(cer),
            "n_questions": len(repmap.get(reps[0], [])) if reps else 0,
            "n_repeats": len(reps),
        }
    out = {"eval": "e3", "cells": summary}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "e3_summary.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out

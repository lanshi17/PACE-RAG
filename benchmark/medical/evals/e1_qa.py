"""E1 — medical QA accuracy on MIRAGE.

Evaluates systems over MedQA, MedMCQA, MMLU-Med, PubMedQA. Reports Accuracy,
EM, F1 per dataset per system, aggregated across repeats with 95% CI and
paired bootstrap vs the strongest baseline.
"""

from __future__ import annotations

import json
from pathlib import Path
from benchmark.medical.data_ops.datasets import QARecord, load_mirage
from benchmark.medical.runner.harness import evaluate_system, save_results, RESULTS
from benchmark.medical.stats import aggregate_repeats

OUT = RESULTS / "e1"


def run_e1(
    systems: dict,
    *,
    datasets: dict[str, list[QARecord]] | None = None,
    ks: tuple[int, ...] = (5,),
    repeats: int = 3,
    concurrency: int = 24,
    sample_per_dataset: int | None = None,
) -> dict:
    """Run E1 for every system × dataset × k × repeat. Returns summary dict.

    systems: name -> RAGSystem instance.
    """
    datasets = datasets or load_mirage()
    if sample_per_dataset:
        datasets = {n: recs[:sample_per_dataset] for n, recs in datasets.items()}

    all_rows: list[dict] = []
    for sys_name, system in systems.items():
        for ds_name, records in datasets.items():
            for k in ks:
                for rep in range(repeats):
                    rows = evaluate_system(system, records, k=k, repeat=rep, concurrency=concurrency)
                    for r in rows:
                        r["eval"] = "e1"
                    all_rows.extend(rows)
    save_results(all_rows, OUT / "e1_raw.jsonl")
    return summarize_e1(all_rows, ks=ks, repeats=repeats)


def summarize_e1(rows: list[dict], *, ks=(5,), repeats: int = 3) -> dict:
    """Aggregate raw rows into per-system-per-dataset means with CI."""
    # group: (system, dataset, k, repeat) -> item scores
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["system"], r["dataset"], r["k"], r["repeat"]), []).append(r)

    # per (system,dataset,k): collect per-repeat item score lists
    cell: dict[tuple, dict[int, list[dict]]] = {}
    for (system, dataset, k, rep), items in groups.items():
        cell.setdefault((system, dataset, k), {})[rep] = items

    summary: dict[str, dict] = {}
    for (system, dataset, k), repmap in sorted(cell.items()):
        key = f"{system}|{dataset}|k{k}"
        rep_acc = [[it["acc"] for it in repmap[r]] for r in sorted(repmap)]
        rep_em = [[it["em"] for it in repmap[r]] for r in sorted(repmap)]
        rep_f1 = [[it["f1"] for it in repmap[r]] for r in sorted(repmap)]
        summary[key] = {
            "system": system, "dataset": dataset, "k": k,
            "accuracy": aggregate_repeats(rep_acc),
            "em": aggregate_repeats(rep_em),
            "f1": aggregate_repeats(rep_f1),
            "n_questions": len(repmap.get(0, [])),
            "n_repeats": len(repmap),
        }
    out = {"eval": "e1", "cells": summary}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "e1_summary.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out

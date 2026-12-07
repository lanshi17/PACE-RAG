"""E7 — ablation of the Ours framework modules.

Runs Ours full and Ours-minus-each-module (M1 RRF fusion, M2 version awareness,
M3 conflict preservation, M4 citation verification) across the QA datasets and
multi-hop set, measuring Accuracy, Evidence Recall, Freshness Accuracy per the
matrix. Shows each module's contribution.
"""

from __future__ import annotations

import json

from benchmark.medical.data_ops.datasets import load_mirage
from benchmark.medical.runner.harness import evaluate_system, save_results, RESULTS
from benchmark.medical.stats import aggregate_repeats
from benchmark.medical.systems.ours import build_ablations

OUT = RESULTS / "e7"


def run_e7(
    index,
    *,
    datasets: dict | None = None,
    ks: tuple[int, ...] = (5,),
    repeats: int = 3,
    concurrency: int = 24,
    sample_per_dataset: int | None = None,
) -> dict:
    ablations = build_ablations(index)
    datasets = datasets or load_mirage()
    if sample_per_dataset:
        datasets = {k: v[:sample_per_dataset] for k, v in datasets.items()}

    # Every ablation class is named "ours". The generation cache is keyed by
    # that name, so leaving it unchanged would reuse the full system's answer
    # for a variant whose retrieval or prompt differs. ours_full keeps "ours"
    # and therefore reuses the E1 generation.
    merged = _load_e7(OUT / "e7_raw.jsonl")
    for abl_name, system in ablations.items():
        if abl_name != "ours_full":
            system.NAME = abl_name
        print(f"[e7] {abl_name}", flush=True)
        abl_rows: list[dict] = []
        for ds_name, records in datasets.items():
            for k in ks:
                for rep in range(repeats):
                    rows = evaluate_system(system, records, k=k, repeat=rep, concurrency=concurrency)
                    for r in rows:
                        r["eval"] = "e7"
                        r["ablation"] = abl_name
                    abl_rows.extend(rows)
                    print(f"[e7] {abl_name} {ds_name} k{k} r{rep} n={len(rows)}", flush=True)
        merged = _merge_e7(merged, abl_rows)
        save_results(merged, OUT / "e7_raw.jsonl")
        summarize_e7(merged, ks=ks)
    return summarize_e7(merged, ks=ks)


def _load_e7(path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _merge_e7(existing: list[dict], new_rows: list[dict]) -> list[dict]:
    key = ("ablation", "dataset", "qid", "k", "repeat")
    merged = {tuple(row.get(part) for part in key): row for row in existing}
    for row in new_rows:
        merged[tuple(row.get(part) for part in key)] = row
    return list(merged.values())


def summarize_e7(rows: list[dict], *, ks=(5,)) -> dict:
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["ablation"], r["dataset"], r["k"], r["repeat"]), []).append(r)
    cell: dict[tuple, dict[int, list[dict]]] = {}
    for (abl, ds, k, rep), items in groups.items():
        cell.setdefault((abl, ds, k), {})[rep] = items

    summary: dict[str, dict] = {}
    for (abl, ds, k), repmap in sorted(cell.items()):
        key = f"{abl}|{ds}|k{k}"
        reps = sorted(repmap)
        acc = [[it["acc"] for it in repmap[r]] for r in reps]
        summary[key] = {
            "ablation": abl, "dataset": ds, "k": k,
            "accuracy": aggregate_repeats(acc),
            "n_questions": len(repmap.get(reps[0], [])) if reps else 0,
        }
    out = {"eval": "e7", "cells": summary}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "e7_summary.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out

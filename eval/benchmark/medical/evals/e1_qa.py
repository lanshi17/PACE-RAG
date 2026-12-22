"""E1 — medical QA accuracy on MIRAGE.

Reports MIRAGE accuracy, EM, and F1 with question-level intervals and
paired Ours-versus-baseline comparisons on complete cells.
"""

from __future__ import annotations

import json
from pathlib import Path
from benchmark.medical.data_ops.datasets import QARecord, load_mirage
from benchmark.medical.runner.harness import RESULTS, GenerationRun, _reusable, evaluate_system, is_quota_failure, save_results
from benchmark.medical.evals.answer_coverage import coverage_metrics
from benchmark.medical.stats import mean_ci, paired_bootstrap
from benchmark.medical.stats.controlled import question_scores

OUT = RESULTS / "e1"


def run_e1(
    systems: dict,
    *,
    datasets: dict[str, list[QARecord]] | None = None,
    ks: tuple[int, ...] = (5,),
    repeats: int = 3,
    concurrency: int = 24,
    sample_per_dataset: int | None = None,
    run: GenerationRun | None = None,
) -> dict:
    """Run E1 for every system × dataset × k × repeat. Returns summary dict.

    Keep successful rows and retry only missing or failed attempts. Checkpoint
    after each dataset and before propagating a relay quota failure.
    """
    datasets = datasets or load_mirage()
    if sample_per_dataset:
        datasets = {n: recs[:sample_per_dataset] for n, recs in datasets.items()}

    output = run.root / "e1" if run is not None else OUT
    raw_path = output / "e1_raw.jsonl"
    merged = {tuple(row[field] for field in _ROW_KEY): row for row in _load_jsonl(raw_path)}

    def checkpoint() -> None:
        tmp = raw_path.with_suffix(".tmp")
        save_results(list(merged.values()), tmp)
        tmp.replace(raw_path)

    for sys_name, system in systems.items():
        print(f"[e1] {sys_name}", flush=True)
        for ds_name, records in datasets.items():
            changed = False
            for k in ks:
                for rep in range(repeats):
                    pending = [record for record in records
                               if not _reusable(merged.get((sys_name, ds_name, record.qid, k, rep)))]
                    if not pending:
                        continue
                    rows = evaluate_system(system, pending, k=k, repeat=rep, concurrency=concurrency,
                                           stop_on_quota=True, run=run)
                    for row in rows:
                        row["eval"] = "e1"
                        merged[tuple(row[field] for field in _ROW_KEY)] = row
                    changed |= bool(rows)
                    print(f"[e1] {sys_name} {ds_name} k{k} r{rep} attempted={len(rows)}/{len(pending)}", flush=True)
                    if any(map(is_quota_failure, rows)):
                        checkpoint()
                        summarize_e1(list(merged.values()), repeats=repeats, output_dir=output)
                        raise RuntimeError(f"E1 relay quota exhausted at {sys_name}/{ds_name}/k{k}/r{rep}; checkpoint saved")
            if changed:
                checkpoint()
    return summarize_e1(list(merged.values()), repeats=repeats, output_dir=output)


_ROW_KEY = ("system", "dataset", "qid", "k", "repeat")


def _load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _merge_rows(existing: list[dict], new_rows: list[dict]) -> list[dict]:
    merged = {tuple(row.get(key) for key in _ROW_KEY): row for row in existing}
    for row in new_rows:
        merged[tuple(row.get(key) for key in _ROW_KEY)] = row
    return list(merged.values())


def summarize_e1(rows: list[dict], *, repeats: int = 3, output_dir: Path | None = None) -> dict:
    """Score scheduled MIRAGE attempts; retain failures as coverage, not scores."""
    scope = {dataset: {record.qid for record in records} for dataset, records in load_mirage().items()}
    groups: dict[tuple, dict[tuple, dict]] = {}
    excluded = 0
    for row in rows:
        system, dataset, qid, k, repeat = (row[field] for field in _ROW_KEY)
        if qid not in scope.get(dataset, ()) or not 0 <= repeat < repeats:
            excluded += 1
            continue
        attempts = groups.setdefault((system, dataset, k), {})
        if (qid, repeat) in attempts:
            raise ValueError(f"Duplicate E1 attempt: {system}/{dataset}/{qid}/k{k}/r{repeat}")
        attempts[qid, repeat] = row

    cells = {}
    complete = {}
    for (system, dataset, k), attempts in sorted(groups.items()):
        valid = [row for row in attempts.values() if _reusable(row)]
        expected = len(scope[dataset]) * repeats
        scores = {name: question_scores(valid, field)
                  for name, field in (("accuracy", "acc"), ("em", "em"), ("f1", "f1"))}
        cell = {
            **coverage_metrics(valid),
            "system": system, "dataset": dataset, "k": k,
            "n_questions": len(scores["accuracy"]), "n_repeats": repeats,
            "n_valid_attempts": len(valid), "n_failed_attempts": len(attempts) - len(valid),
            "n_missing_attempts": expected - len(attempts),
            "complete": len(valid) == expected,
        }
        for metric, by_qid in scores.items():
            est = mean_ci(list(by_qid.values())) if by_qid else None
            cell[metric] = {"mean": est.mean, "ci_lo": est.lo, "ci_hi": est.hi, "n": est.n} if est else None
        cells[f"{system}|{dataset}|k{k}"] = cell
        if cell["complete"]:
            complete[system, dataset, k] = scores

    paired = {}
    for (system, dataset, k), baseline in complete.items():
        ours = complete.get(("ours", dataset, k))
        if system == "ours" or ours is None:
            continue
        qids = sorted(scope[dataset])
        paired[f"{system}|{dataset}|k{k}"] = {
            metric: paired_bootstrap([ours[metric][qid] for qid in qids],
                                     [baseline[metric][qid] for qid in qids])
            for metric in baseline
        }

    out = {"eval": "e1", "repeats": repeats, "excluded_rows": excluded,
           "target_questions": {dataset: len(qids) for dataset, qids in scope.items()},
           "cells": cells, "paired_ours_minus_baseline": paired}
    output = output_dir if output_dir is not None else OUT
    output.mkdir(parents=True, exist_ok=True)
    path = output / "e1_summary.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=2), encoding="utf-8")
    tmp.replace(path)
    return out

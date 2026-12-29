"""E7 — ablation of the Ours framework modules.

Compare Ours Full and one-module removals on MIRAGE and both multi-hop sets.
Freshness belongs to the E4 dynamic snapshots, not the static QA cells.
"""

from __future__ import annotations

import fcntl
import json
from pathlib import Path

from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.evals.e3_multihop import build_gold_map, prepare_custom_multihop
from benchmark.medical.evals.metrics import complete_evidence_recall, evidence_recall
from benchmark.medical.infra import TOP_KS
from benchmark.medical.runner.harness import RESULTS, GenerationRun, evaluate_system, is_quota_failure, load_results, save_results
from benchmark.medical.evals.answer_coverage import coverage_metrics
from benchmark.medical.stats import mean_ci, paired_bootstrap
from benchmark.medical.stats.controlled import question_scores
from benchmark.medical.systems.ours import build_ablations

OUT = RESULTS / "e7"


def run_e7(
    index,
    *,
    datasets: dict | None = None,
    ks: tuple[int, ...] = TOP_KS,
    repeats: int = 3,
    concurrency: int = 24,
    sample_per_dataset: int | None = None,
    run: GenerationRun | None = None,
) -> dict:
    if not ks or any(k < 1 for k in ks) or repeats < 1 or concurrency < 1:
        raise ValueError("E7 requires positive cutoffs, repeats and concurrency")
    gold_maps = {}
    augmented = None
    if datasets is None:
        augmented, custom, custom_gold = prepare_custom_multihop(index)
        datasets = {**load_mirage(), "medhopqa": load_medhopqa(), "multihop_custom": custom}
        gold_maps["multihop_custom"] = custom_gold
    elif "multihop_custom" in datasets:
        augmented, _, custom_gold = prepare_custom_multihop(index)
        gold_maps["multihop_custom"] = custom_gold
    if "medhopqa" in datasets:
        gold_maps["medhopqa"] = build_gold_map(index)
    scope = {name: {record.qid for record in records} for name, records in datasets.items()}
    if sample_per_dataset:
        datasets = {name: records[:sample_per_dataset] for name, records in datasets.items()}

    output = run.root / "e7" if run is not None else OUT
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".generation.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        return _run_e7_locked(output / "e7_raw.jsonl", index, datasets, ks, repeats, concurrency,
                              augmented=augmented, gold_maps=gold_maps, scope=scope, run=run)


def _run_e7_locked(raw_path: Path, index, datasets, ks, repeats, concurrency, *, augmented, gold_maps, scope, run):
    existing = load_results(raw_path) if raw_path.exists() else []
    key_fields = ("ablation", "dataset", "qid", "k", "repeat")
    merged = {tuple(row[field] for field in key_fields): row for row in existing}

    def checkpoint() -> dict:
        tmp = raw_path.with_suffix(".tmp")
        rows = list(merged.values())
        save_results(rows, tmp)
        tmp.replace(raw_path)
        return summarize_e7(rows, question_ids=scope, repeats=repeats, output_dir=raw_path.parent)

    summary = None
    for variant, system in build_ablations(index).items():
        # The full variant can reuse E1/E3 results. Removals have separate cache namespaces.
        if variant != "ours_full":
            system.NAME = variant
        custom_system = system.with_index(augmented) if augmented is not None else None
        for dataset, records in datasets.items():
            changed = False
            bound = custom_system if dataset == "multihop_custom" else system
            gold_by_qid = gold_maps.get(dataset)
            for k in ks:
                for repeat in range(repeats):
                    pending = []
                    for record in records:
                        prior = merged.get((variant, dataset, record.qid, k, repeat))
                        if prior is None or (not _valid_attempt(prior) and not _provider_filtered(prior)):
                            pending.append(record)
                    if not pending:
                        continue
                    rows = evaluate_system(bound, pending, k=k, repeat=repeat,
                                            concurrency=concurrency, stop_on_quota=True, run=run)
                    changed = True
                    for row in rows:
                        row.update(eval="e7", ablation=variant)
                        if gold_by_qid is not None:
                            gold = gold_by_qid[row["qid"]]
                            contexts = row["context_ids"]
                            row["evidence_recall"] = evidence_recall(contexts, gold)
                            row["complete_evidence_recall"] = complete_evidence_recall(contexts, gold)
                        merged[tuple(row[field] for field in key_fields)] = row
                    if any(map(is_quota_failure, rows)):
                        checkpoint()
                        raise RuntimeError(f"E7 relay quota exhausted at {variant}/{dataset}/k{k}/r{repeat}; checkpoint saved")
                print(f"[e7] {variant} {dataset} k{k} n={len(records)} repeats={repeats}", flush=True)
            if changed:
                summary = checkpoint()
    return summary if summary is not None else summarize_e7(
        list(merged.values()), question_ids=scope, repeats=repeats, output_dir=raw_path.parent,
    )


def run_e7_freshness(index, *, ks: tuple[int, ...] = TOP_KS, repeats: int = 3, concurrency: int = 8) -> dict:
    """Repeat E4 insert cells for Full and all module removals under the E4 protocol."""
    from benchmark.medical.evals.e4_update import eval_update

    # Full uses the same E4 system name and therefore the same generation cache.
    systems = {"ours" if name == "ours_full" else name: system for name, system in build_ablations(index).items()}
    return eval_update(systems, concurrency=concurrency, ks=ks, repeats=repeats,
                       event_types=("insert",), output_dir=OUT / "freshness")


def _valid_attempt(row: dict) -> bool:
    return "error" not in (row.get("meta") or {}) and bool((row.get("answer_text") or "").strip())


def _provider_filtered(row: dict) -> bool:
    """Recognize recorded provider refusals even if the error JSON was truncated."""
    error = str((row.get("meta") or {}).get("error") or "").casefold()
    return any(marker in error for marker in ("content management policy", "content_filter", "pc_blocked"))


def summarize_e7(
    rows: list[dict], *, question_ids: dict[str, set[str]], repeats: int = 3, output_dir: Path | None = None,
) -> dict:
    groups: dict[tuple[str, str, int], dict[tuple[str, int], dict]] = {}
    excluded = 0
    for row in rows:
        dataset, qid, repeat = row["dataset"], row["qid"], row["repeat"]
        scope = question_ids.get(dataset)
        if scope is None or qid not in scope or not 0 <= repeat < repeats:
            excluded += 1
            continue
        attempts = groups.setdefault((row["ablation"], dataset, row["k"]), {})
        if (qid, repeat) in attempts:
            raise ValueError(f"Duplicate E7 row for {row['ablation']}/{dataset}/{qid}/k{row['k']}/r{repeat}")
        attempts[qid, repeat] = row

    cells = {}
    complete = {}
    for (variant, dataset, k), attempts in sorted(groups.items()):
        valid = [row for row in attempts.values() if _valid_attempt(row)]
        expected = len(question_ids[dataset]) * repeats
        scores = {"accuracy": question_scores(valid, "acc")}
        for metric in ("evidence_recall", "complete_evidence_recall"):
            if any(metric in row for row in attempts.values()):
                scores[metric] = question_scores(valid, metric)
        cell = {
            **coverage_metrics(valid),
            "ablation": variant, "dataset": dataset, "k": k,
            "n_questions": len(scores["accuracy"]), "n_valid_attempts": len(valid),
            "n_failed_attempts": len(attempts) - len(valid), "n_missing_attempts": expected - len(attempts),
            "complete": len(valid) == expected,
        }
        for metric, values in scores.items():
            ci = mean_ci(list(values.values())) if values else None
            cell[metric] = {"mean": ci.mean, "ci_lo": ci.lo, "ci_hi": ci.hi, "n": ci.n} if ci else None
        name = f"{variant}|{dataset}|k{k}"
        cells[name] = cell
        if cell["complete"]:
            complete[variant, dataset, k] = scores

    paired = {}
    for (variant, dataset, k), ablated in complete.items():
        full = complete.get(("ours_full", dataset, k))
        if variant == "ours_full" or full is None:
            continue
        paired[f"{variant}|{dataset}|k{k}"] = {
            m: paired_bootstrap(list(full[m].values()), [values[qid] for qid in full[m]])
            for m, values in ablated.items() if m in full and values and values.keys() == full[m].keys()
        }
    out = {"eval": "e7", "target_questions": {name: len(ids) for name, ids in question_ids.items()},
           "target_repeats": repeats, "excluded_out_of_scope_attempts": excluded, "bootstrap_unit": "question",
           "cells": cells, "paired_full_minus_ablation": paired}
    output = output_dir if output_dir is not None else OUT
    output.mkdir(parents=True, exist_ok=True)
    (output / "e7_summary.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out

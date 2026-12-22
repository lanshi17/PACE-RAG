"""Execute and analyze the coupled PACE-RAG experiment program.

The plan declares comparison stages, an exploratory sensitivity screen, and
blocked/external protocol boundaries. This module:
- expands the plan into deterministic EvalKit runs (deduplicated shared configs);
- executes missing runs via the EvalKit programmatic API;
- performs paired contrasts with paired bootstrap CIs and Holm correction per
  stage x metric family;
- computes descriptive exploratory slices without significance tests;
- evaluates coupling gates and writes a JSON plus Markdown report.

Scope guard: development-reuse datasets never produce confirmatory claims.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
SRC_ROOT = Path(__file__).resolve().parents[1]
EVAL_ROOT = REPO_ROOT / "eval"
for _path in (SRC_ROOT, REPO_ROOT, EVAL_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import yaml  # noqa: E402
from evalkit.core import (  # noqa: E402
    ComponentRegistry,
    ExperimentLedger,
    eval_run,
    resolve_target,
    target_predict,
)

from benchmark.medical.stats import paired_bootstrap  # noqa: E402
from benchmark.pace_research.pace_paired_analysis import holm  # noqa: E402
from pace_rag_eval import register_components  # noqa: E402
from pace_rag_eval.prenatal_eval import (  # noqa: E402
    SUPPORTED_ARMS,
    build_target,
    evaluate,
    load_samples,
)

TARGET_CONFIG_KEYS = ("snapshot", "arm", "k", "max_per_source", "token_budget", "mmr_lambda")
EXECUTABLE = "executable"


def load_plan(path: Path) -> dict[str, Any]:
    plan = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(plan, dict):
        raise ValueError("plan must be a mapping")
    validate_plan(plan)
    return plan


def validate_plan(plan: Mapping[str, Any]) -> None:
    for key in ("plan_id", "benchmark_id", "scope", "shared", "stages"):
        if key not in plan:
            raise ValueError(f"plan missing {key!r}")
    scope = plan["scope"]
    if not isinstance(scope.get("confirmatory_claim_allowed"), bool):
        raise ValueError("scope.confirmatory_claim_allowed must be boolean")
    if scope.get("evidence_status") == "development_reuse" and scope["confirmatory_claim_allowed"]:
        raise ValueError("development_reuse scope cannot allow confirmatory claims")
    shared = plan["shared"]
    for key in ("dataset_id", "dataset_component", "target_component", "test_component",
                "evaluator_component", "primary_metric", "bootstrap", "k", "max_per_source",
                "token_budget", "mmr_lambda", "snapshot"):
        if key not in shared:
            raise ValueError(f"shared missing {key!r}")
    metrics = [shared["primary_metric"], *shared.get("secondary_metrics", [])]
    if len(set(metrics)) != len(metrics):
        raise ValueError("shared metric list contains duplicates")

    stages = plan["stages"]
    if not isinstance(stages, list) or not stages:
        raise ValueError("stages must be a non-empty list")
    stage_ids = [stage.get("id") for stage in stages]
    if len(set(stage_ids)) != len(stage_ids) or any(not isinstance(sid, str) or not sid for sid in stage_ids):
        raise ValueError("stage ids must be unique non-empty strings")
    by_id = {stage["id"]: stage for stage in stages}
    gate_ids: set[str] = set()
    for stage in stages:
        status = stage.get("status", EXECUTABLE)
        if status not in ("executable", "blocked", "external_not_in_evalkit"):
            raise ValueError(f"stage {stage['id']}: unknown status {status!r}")
        for dep in stage.get("depends_on", []):
            if dep not in by_id:
                raise ValueError(f"stage {stage['id']}: unknown dependency {dep!r}")
            if stage_ids.index(dep) >= stage_ids.index(stage["id"]):
                raise ValueError(f"stage {stage['id']}: dependency must come earlier")
        if status != EXECUTABLE:
            if not stage.get("blocked_reason") and not stage.get("note"):
                raise ValueError(f"stage {stage['id']}: blocked/external stage requires reason/note")
            continue
        experiments = stage.get("experiments")
        if not isinstance(experiments, dict) or not experiments:
            raise ValueError(f"stage {stage['id']}: experiments must be a non-empty mapping")
        for key, spec in experiments.items():
            arm = spec.get("arm")
            if arm not in SUPPORTED_ARMS:
                raise ValueError(f"stage {stage['id']} experiment {key}: unsupported arm {arm!r}")
            for override_key, value in (spec.get("overrides") or {}).items():
                if override_key not in TARGET_CONFIG_KEYS:
                    raise ValueError(
                        f"stage {stage['id']} experiment {key}: unsupported override {override_key!r}"
                    )
                if override_key == "arm":
                    raise ValueError(f"stage {stage['id']} experiment {key}: use arm field, not overrides")
                if override_key == "mmr_lambda":
                    float(value)
                elif override_key != "snapshot":
                    if isinstance(value, bool) or not isinstance(value, int):
                        raise ValueError(
                            f"stage {stage['id']} experiment {key}: override {override_key} must be int"
                        )
        contrasts = stage.get("contrasts")
        if not isinstance(contrasts, list) or not contrasts:
            raise ValueError(f"stage {stage['id']}: contrasts must be non-empty")
        contrast_ids = [item.get("id") for item in contrasts]
        if len(set(contrast_ids)) != len(contrast_ids):
            raise ValueError(f"stage {stage['id']}: duplicate contrast ids")
        for contrast in contrasts:
            coeffs = contrast.get("coefficients")
            if not isinstance(coeffs, dict) or not coeffs:
                raise ValueError(f"stage {stage['id']} contrast {contrast.get('id')}: missing coefficients")
            unknown = set(coeffs) - set(experiments)
            if unknown:
                raise ValueError(
                    f"stage {stage['id']} contrast {contrast['id']}: unknown experiments {sorted(unknown)}"
                )
            if not any(float(value) != 0.0 for value in coeffs.values()):
                raise ValueError(f"stage {stage['id']} contrast {contrast['id']}: all coefficients are zero")
        slice_contrasts = (stage.get("exploratory_slices") or {}).get("contrasts", [])
        unknown_slices = set(slice_contrasts) - set(contrast_ids)
        if unknown_slices:
            raise ValueError(
                f"stage {stage['id']}: exploratory_slices unknown contrast {sorted(unknown_slices)}"
            )
        for gate in (stage.get("coupling") or {}).get("gates", []):
            gate_id = gate.get("id")
            if not gate_id or gate_id in gate_ids:
                raise ValueError(f"stage {stage['id']}: duplicate or missing gate id")
            gate_ids.add(gate_id)
            if gate.get("contrast") not in contrast_ids:
                raise ValueError(f"gate {gate_id}: unknown contrast {gate.get('contrast')!r}")
            if gate.get("metric") not in metrics:
                raise ValueError(f"gate {gate_id}: unknown metric {gate.get('metric')!r}")
            if gate.get("condition") not in ("ci_positive", "ci_negative", "ci_excludes_zero"):
                raise ValueError(f"gate {gate_id}: unknown condition {gate.get('condition')!r}")
            if "if_pass" not in gate or "if_fail" not in gate:
                raise ValueError(f"gate {gate_id}: requires if_pass and if_fail actions")
    for coupling in plan.get("program_coupling", []):
        for endpoint in ("from", "to"):
            value = coupling.get(endpoint)
            ids = value if isinstance(value, list) else [value]
            for item in ids:
                if item not in by_id:
                    raise ValueError(f"program_coupling {coupling.get('id')}: unknown stage {item!r}")
        gate = coupling.get("gate")
        if gate is not None and gate not in gate_ids:
            raise ValueError(f"program_coupling {coupling.get('id')}: unknown gate {gate!r}")


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def effective_experiment_config(plan: Mapping[str, Any], experiment: Mapping[str, Any]) -> dict[str, Any]:
    shared = plan["shared"]
    config = {
        "snapshot": shared["snapshot"],
        "arm": experiment["arm"],
        "k": int(shared["k"]),
        "max_per_source": int(shared["max_per_source"]),
        "token_budget": int(shared["token_budget"]),
        "mmr_lambda": float(shared["mmr_lambda"]),
    }
    overrides = experiment.get("overrides") or {}
    for key, value in overrides.items():
        config[key] = value
    return config


def run_id_for_config(plan: Mapping[str, Any], target_config: Mapping[str, Any]) -> str:
    payload = {
        "dataset_id": plan["shared"]["dataset_id"],
        "component": plan["shared"]["target_component"],
        "target_config": dict(target_config),
    }
    digest = hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()[:10]
    arm = str(target_config["arm"]).lower()
    k = target_config["k"]
    max_per_source = target_config["max_per_source"]
    lam = target_config["mmr_lambda"]
    return f"exp-{arm}-k{k}-m{max_per_source}-l{lam}-{digest}"


def expand_run_specs(
    plan: Mapping[str, Any], stage_filter: Sequence[str] | None = None
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, str]]]:
    """Return (run_specs_by_run_id, stage_experiments mapping stage->key->run_id)."""
    selected = set(stage_filter) if stage_filter else None
    if selected:
        known = {stage["id"] for stage in plan["stages"]}
        unknown = selected - known
        if unknown:
            raise ValueError(f"unknown stages: {sorted(unknown)}")
    shared = plan["shared"]
    specs: dict[str, dict[str, Any]] = {}
    stage_experiments: dict[str, dict[str, str]] = {}
    for stage in plan["stages"]:
        if stage.get("status", EXECUTABLE) != EXECUTABLE:
            continue
        if selected is not None and stage["id"] not in selected:
            continue
        mapping: dict[str, str] = {}
        for key, experiment in stage["experiments"].items():
            target_config = effective_experiment_config(plan, experiment)
            run_id = run_id_for_config(plan, target_config)
            dataset_config = {"dataset_id": shared["dataset_id"]}
            if run_id in specs:
                if specs[run_id]["target_config"] != target_config:
                    raise ValueError(f"run id collision with different target config: {run_id}")
            else:
                specs[run_id] = {
                    "run_id": run_id,
                    "target_config": target_config,
                    "dataset_config": dataset_config,
                    "experiment_refs": [],
                }
            specs[run_id]["experiment_refs"].append(f"{stage['id']}.{key}")
            mapping[key] = run_id
        stage_experiments[stage["id"]] = mapping
    return specs, stage_experiments


def _make_registry() -> ComponentRegistry:
    registry = ComponentRegistry()
    register_components(registry)
    return registry


def ensure_runs(
    plan: Mapping[str, Any],
    specs: Mapping[str, Mapping[str, Any]],
    *,
    runs_dir: Path,
    execute: bool = True,
) -> tuple[ExperimentLedger, dict[str, dict[str, Any]]]:
    ledger = ExperimentLedger(root=runs_dir)
    registry = _make_registry()
    shared = plan["shared"]
    results: dict[str, dict[str, Any]] = {}
    for run_id, spec in specs.items():
        if ledger.exists(run_id):
            manifest = ledger.load_manifest(run_id)
            if dict(manifest.target_config or {}) != dict(spec["target_config"]):
                raise ValueError(f"existing run {run_id} target config differs from plan; refusing reuse")
            if dict(manifest.dataset_config or {}) != dict(spec["dataset_config"]):
                raise ValueError(f"existing run {run_id} dataset config differs from plan; refusing reuse")
            evaluations = ledger.load_evaluations(run_id, strict_lock=False)
            failed = [record.sample_id for record in evaluations if record.status != "ok"]
            if failed:
                raise ValueError(
                    f"existing run {run_id} has {len(failed)} failed samples; remove it before reuse"
                )
            results[run_id] = {"run_id": run_id, "action": "reused"}
            print(f"[reuse] {run_id}", file=sys.stderr)
            continue
        if not execute:
            raise FileNotFoundError(f"missing run {run_id}; re-run without --analyze-only")
        print(f"[run] {run_id} arm={spec['target_config']['arm']} "
              f"k={spec['target_config']['k']} m={spec['target_config']['max_per_source']}",
              file=sys.stderr)
        target_object, target_record = resolve_target(
            build_target,
            registry=registry,
            config=dict(spec["target_config"]),
        )
        eval_run(
            dataset=load_samples,
            test=target_predict,
            evaluator=evaluate,
            target=target_object,
            target_ref=target_record.ref,
            target_fingerprint=target_record.ref.digest,
            target_config=dict(spec["target_config"]),
            dataset_config=dict(spec["dataset_config"]),
            benchmark_id=plan["benchmark_id"],
            registry=registry,
            ledger=ledger,
            run_id=run_id,
            seed=int(shared.get("seed", shared["bootstrap"].get("seed", 42))),
            runtime="local",
            concurrency=1,
        )
        results[run_id] = {"run_id": run_id, "action": "created"}
    return ledger, results


def _load_run_data(
    ledger: ExperimentLedger, run_id: str, metrics: Sequence[str]
) -> tuple[dict[str, dict[str, float]], dict[str, dict[str, Any]]]:
    results = ledger.load_metric_results(run_id, strict_lock=False)
    evaluations = ledger.load_evaluations(run_id, strict_lock=False)
    scores: dict[str, dict[str, float]] = {metric: {} for metric in metrics}
    for item in results:
        metric_id = item.metric_ref.artifact_id
        if metric_id in scores and item.status == "ok" and item.score is not None:
            if math.isfinite(float(item.score)):
                scores[metric_id][item.sample_id] = float(item.score)
    inputs = {
        record.sample_id: dict(record.input)
        for record in evaluations
    }
    return scores, inputs


def _rounded(value: float | None, digits: int = 9) -> float | None:
    if value is None or not math.isfinite(float(value)):
        return None
    return round(float(value), digits)


def paired_contrast_stats(
    per_experiment_scores: Mapping[str, Mapping[str, float]],
    coefficients: Mapping[str, float],
    *,
    n_boot: int,
    seed: int,
) -> dict[str, Any]:
    keys = list(coefficients)
    common = sorted(set.intersection(*(set(per_experiment_scores[key]) for key in keys)))
    diffs = [
        sum(float(coefficients[key]) * per_experiment_scores[key][sample_id] for key in keys)
        for sample_id in common
    ]
    if not diffs:
        return {"n": 0, "mean_diff": None, "ci95": None, "p_value": None,
                "improved": 0, "worse": 0, "ties": 0}
    boot = paired_bootstrap(diffs, [0.0] * len(diffs), n_boot=n_boot, seed=seed)
    return {
        "n": len(diffs),
        "mean_diff": _rounded(boot["mean_diff"]),
        "ci95": [_rounded(boot["ci_lo"]), _rounded(boot["ci_hi"])],
        "p_value": _rounded(boot["p_value"]),
        "improved": sum(1 for value in diffs if value > 0),
        "worse": sum(1 for value in diffs if value < 0),
        "ties": sum(1 for value in diffs if value == 0),
    }


def _contrast_diffs(
    per_experiment_scores: Mapping[str, Mapping[str, float]],
    coefficients: Mapping[str, float],
) -> tuple[list[str], dict[str, float]]:
    keys = list(coefficients)
    common = sorted(set.intersection(*(set(per_experiment_scores[key]) for key in keys)))
    per_sample = {
        sample_id: sum(float(coefficients[key]) * per_experiment_scores[key][sample_id] for key in keys)
        for sample_id in common
    }
    return common, per_sample


def _slice_summary(values: Sequence[float], *, n_boot: int, seed: int) -> dict[str, Any]:
    if not values:
        return {"n": 0, "mean_diff": None, "ci95": None}
    if len(values) == 1:
        return {"n": 1, "mean_diff": _rounded(values[0]), "ci95": None}
    boot = paired_bootstrap(list(values), [0.0] * len(values), n_boot=n_boot, seed=seed)
    return {
        "n": len(values),
        "mean_diff": _rounded(boot["mean_diff"]),
        "ci95": [_rounded(boot["ci_lo"]), _rounded(boot["ci_hi"])],
    }


def _gate_passed(condition: str, stats: Mapping[str, Any]) -> bool | None:
    ci = stats.get("ci95")
    if not ci or ci[0] is None or ci[1] is None:
        return None
    if condition == "ci_positive":
        return ci[0] > 0
    if condition == "ci_negative":
        return ci[1] < 0
    if condition == "ci_excludes_zero":
        return ci[0] > 0 or ci[1] < 0
    raise ValueError(f"unknown gate condition: {condition!r}")


def analyze_stage(
    plan: Mapping[str, Any],
    stage: Mapping[str, Any],
    run_ids: Mapping[str, str],
    ledger: ExperimentLedger,
    run_meta: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    shared = plan["shared"]
    primary = shared["primary_metric"]
    metrics = [primary, *shared.get("secondary_metrics", [])]
    n_boot = int(shared["bootstrap"]["n_boot"])
    seed = int(shared["bootstrap"]["seed"])

    scores_by_experiment: dict[str, dict[str, dict[str, float]]] = {}
    inputs_by_sample: dict[str, dict[str, Any]] = {}
    for key, run_id in run_ids.items():
        scores, inputs = _load_run_data(ledger, run_id, metrics)
        scores_by_experiment[key] = scores
        if not inputs_by_sample:
            inputs_by_sample = inputs

    experiment_summary: dict[str, Any] = {}
    for key, run_id in run_ids.items():
        metric_means = {}
        for metric in metrics:
            values = list(scores_by_experiment[key][metric].values())
            metric_means[metric] = _rounded(sum(values) / len(values)) if values else None
        experiment_summary[key] = {
            "run_id": run_id,
            "target_config": run_meta[run_id]["target_config"],
            "metric_means": metric_means,
        }

    contrast_results: dict[str, dict[str, Any]] = {}
    for contrast in stage["contrasts"]:
        contrast_id = contrast["id"]
        coefficients = {key: float(value) for key, value in contrast["coefficients"].items()}
        contrast_results[contrast_id] = {}
        for metric in metrics:
            score_maps = {
                key: scores_by_experiment[key][metric]
                for key in coefficients
            }
            stats = paired_contrast_stats(score_maps, coefficients, n_boot=n_boot, seed=seed)
            stats["metric"] = metric
            contrast_results[contrast_id][metric] = stats

    # Apply Holm within each metric across all declared contrasts of this stage.
    for metric in metrics:
        raw_map = {
            contrast["id"]: contrast_results[contrast["id"]][metric]["p_value"]
            for contrast in stage["contrasts"]
        }
        adjusted = holm(raw_map)
        for contrast in stage["contrasts"]:
            entry = contrast_results[contrast["id"]][metric]
            entry["p_holm"] = adjusted[contrast["id"]]
            entry["holm_family"] = f"{stage['id']}:{metric}"
            entry["holm_family_size"] = len(stage["contrasts"])
            entry["direction"] = "maximize" if metric != "pace_rag_eval_miss_at_k" else "minimize"

    exploratory_slices: dict[str, Any] = {}
    slice_fields = list(shared.get("slice_fields", []))
    for contrast in stage["contrasts"]:
        contrast_id = contrast["id"]
        if contrast_id not in (stage.get("exploratory_slices") or {}).get("contrasts", []):
            continue
        coefficients = {key: float(value) for key, value in contrast["coefficients"].items()}
        score_maps = {key: scores_by_experiment[key][primary] for key in coefficients}
        common, per_sample = _contrast_diffs(score_maps, coefficients)
        by_field: dict[str, Any] = {}
        for field in slice_fields:
            groups: dict[str, list[float]] = defaultdict(list)
            for sample_id in common:
                value = inputs_by_sample.get(sample_id, {}).get(field)
                label = "unknown" if value is None else str(value)
                groups[label].append(per_sample[sample_id])
            by_field[field] = {
                label: {
                    **_slice_summary(values, n_boot=min(n_boot, 2000), seed=seed),
                    "label": "exploratory_descriptive_only",
                }
                for label, values in sorted(groups.items())
            }
        exploratory_slices[contrast_id] = {
            "metric": primary,
            "analysis_policy": "descriptive_only_no_significance_tests",
            "slices": by_field,
        }

    gates: list[dict[str, Any]] = []
    for gate in (stage.get("coupling") or {}).get("gates", []):
        stats = contrast_results[gate["contrast"]][gate["metric"]]
        passed = _gate_passed(gate["condition"], stats)
        gates.append({
            "gate_id": gate["id"],
            "stage_id": stage["id"],
            "contrast": gate["contrast"],
            "metric": gate["metric"],
            "condition": gate["condition"],
            "passed": passed,
            "mean_diff": stats.get("mean_diff"),
            "ci95": stats.get("ci95"),
            "p_raw": stats.get("p_value"),
            "p_holm": stats.get("p_holm"),
            "action": gate["if_pass"] if passed else gate["if_fail"],
        })

    return {
        "stage_id": stage["id"],
        "kind": stage["kind"],
        "title": stage.get("title"),
        "hypothesis": stage.get("hypothesis"),
        "status": "analyzed",
        "scope_label": "development_reuse_exploratory_only",
        "inference_policy": stage.get("inference_policy"),
        "experiments": experiment_summary,
        "contrasts": contrast_results,
        "exploratory_slices": exploratory_slices,
        "gates": gates,
    }


def _render_markdown(report: Mapping[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# Experiment program report: {report['plan_id']}")
    lines.append("")
    lines.append(f"- Generated: {report['generated_at']}")
    lines.append(f"- Dataset: `{report['scope']['dataset_id']}` "
                 f"({report['scope']['evidence_status']})")
    lines.append(f"- Confirmatory claim allowed: **{report['scope']['confirmatory_claim_allowed']}**")
    lines.append(f"- Confirmatory status: **{report['confirmatory_status']}**")
    lines.append("- Multiple comparison: Holm within stage x metric family")
    lines.append("")

    for stage_id, stage in report["stages"].items():
        if stage.get("status") != "analyzed":
            continue
        lines.append(f"## {stage_id} — {stage.get('title') or ''}")
        lines.append("")
        lines.append(f"Kind: `{stage['kind']}`; scope: `{stage['scope_label']}`; "
                     f"inference policy: `{stage.get('inference_policy')}`")
        lines.append("")
        lines.append("| Experiment | Run | Arm | k | max/source | gold_source_recall |")
        lines.append("| --- | --- | --- | ---: | ---: | ---: |")
        for key, experiment in stage["experiments"].items():
            config = experiment["target_config"]
            value = experiment["metric_means"].get(
                report["shared"]["primary_metric"], None
            )
            value_text = "—" if value is None else f"{value:.4f}"
            lines.append(
                f"| {key} | `{experiment['run_id']}` | {config['arm']} | "
                f"{config['k']} | {config['max_per_source']} | {value_text} |"
            )
        lines.append("")
        lines.append("| Contrast | Metric | n | Mean diff | 95% CI | p raw | p Holm |")
        lines.append("| --- | --- | ---: | ---: | --- | ---: | ---: |")
        for contrast_id, per_metric in stage["contrasts"].items():
            for metric, stats in per_metric.items():
                ci = stats.get("ci95")
                ci_text = "—" if not ci else f"[{ci[0]:.4f}, {ci[1]:.4f}]"
                mean_text = "—" if stats["mean_diff"] is None else f"{stats['mean_diff']:+.4f}"
                p_raw = "—" if stats.get("p_value") is None else f"{stats['p_value']:.4g}"
                p_holm = "—" if stats.get("p_holm") is None else f"{stats['p_holm']:.4g}"
                lines.append(
                    f"| {contrast_id} | {metric} | {stats['n']} | {mean_text} | "
                    f"{ci_text} | {p_raw} | {p_holm} |"
                )
        lines.append("")
        if stage.get("gates"):
            lines.append("| Gate | Passed | Action |")
            lines.append("| --- | --- | --- |")
            for gate in stage["gates"]:
                lines.append(f"| {gate['gate_id']} | {gate['passed']} | {gate['action']} |")
            lines.append("")
        lines.append("Exploratory slices: descriptive only; no significance tests.")
        lines.append("")

    lines.append("## Coupling map")
    lines.append("")
    for coupling in report.get("coupling_map", []):
        lines.append(f"- `{coupling['id']}` ({coupling.get('coupling')}): "
                     f"{coupling.get('from')} -> {coupling.get('to')} "
                     f"[{coupling.get('status')}]")
    lines.append("")
    lines.append("## Blocked / external boundaries")
    lines.append("")
    for stage_id, stage in report["stages"].items():
        if stage.get("status") in ("blocked", "external_not_in_evalkit"):
            lines.append(f"- `{stage_id}` ({stage['kind']}, {stage['status']}): "
                         f"{stage.get('blocked_reason') or stage.get('note')}")
    lines.append("")
    lines.append("Warnings: development-reuse results are diagnostic/exploratory and "
                 "cannot support confirmatory or clinical-safety claims.")
    lines.append("")
    return "\n".join(lines)


def analyze_plan(
    plan: Mapping[str, Any],
    ledger: ExperimentLedger,
    run_info: Mapping[str, Mapping[str, Any]],
    *,
    stage_filter: Sequence[str] | None = None,
) -> dict[str, Any]:
    selected = set(stage_filter) if stage_filter else None
    specs, stage_experiments = expand_run_specs(plan, stage_filter)
    run_meta = {
        run_id: {
            "target_config": spec["target_config"],
            "dataset_config": spec["dataset_config"],
            "experiment_refs": spec["experiment_refs"],
        }
        for run_id, spec in specs.items()
    }

    report_stages: dict[str, Any] = {}
    gate_results: dict[str, dict[str, Any]] = {}
    for stage in plan["stages"]:
        if selected is not None and stage["id"] not in selected:
            continue
        status = stage.get("status", EXECUTABLE)
        if status != EXECUTABLE:
            report_stages[stage["id"]] = {
                "stage_id": stage["id"],
                "kind": stage["kind"],
                "title": stage.get("title"),
                "status": status,
                "blocked_reason": stage.get("blocked_reason"),
                "note": stage.get("note"),
                "required_artifacts": stage.get("required_artifacts"),
                "exposed_by": stage.get("exposed_by"),
                "source": stage.get("source"),
            }
            continue
        result = analyze_stage(plan, stage, stage_experiments[stage["id"]], ledger, run_meta)
        report_stages[stage["id"]] = result
        for gate in result["gates"]:
            gate_results[gate["gate_id"]] = gate

    coupling_map: list[dict[str, Any]] = []
    for coupling in plan.get("program_coupling", []):
        item = dict(coupling)
        gate_id = item.get("gate")
        if gate_id is not None:
            gate = gate_results.get(gate_id)
            item["status"] = "evaluated" if gate is not None else "not_evaluated"
            if gate is not None:
                item["gate_passed"] = gate["passed"]
        elif item.get("coupling") == "shared_baseline_experiment":
            shared_key = str(item.get("shared_experiment") or "")
            origin = next(iter(item["from"]))
            target = item["to"]
            origin_runs = stage_experiments.get(origin, {})
            target_runs = stage_experiments.get(target, {})
            item["status"] = "verified_shared" if (
                shared_key in origin_runs and shared_key in target_runs
                and origin_runs[shared_key] == target_runs[shared_key]
            ) else "not_verified"
            item["shared_run_id"] = origin_runs.get(shared_key)
        elif item.get("coupling") == "blocked_confirmatory_gate":
            item["status"] = "blocked"
        elif item.get("coupling") == "separate_protocol_no_merging":
            item["status"] = "separate"
        elif item.get("coupling") == "hypothesis_handoff_blocked_until_freeze":
            item["status"] = "handoff_blocked_until_freeze"
        else:
            item["status"] = "declared"
        coupling_map.append(item)

    run_index = {
        run_id: {
            "target_config": spec["target_config"],
            "experiment_refs": spec["experiment_refs"],
            "action": run_info.get(run_id, {}).get("action"),
        }
        for run_id, spec in specs.items()
    }
    report = {
        "schema_version": "1.0.0",
        "plan_id": plan["plan_id"],
        "generated_at": datetime.now(UTC).isoformat(),
        "scope": {**dict(plan["scope"]), "dataset_id": plan["shared"]["dataset_id"]},
        "shared": {
            "primary_metric": plan["shared"]["primary_metric"],
            "secondary_metrics": plan["shared"].get("secondary_metrics", []),
        },
        "confirmatory_status": (
            "blocked_development_reuse_only"
            if not plan["scope"]["confirmatory_claim_allowed"]
            else "allowed"
        ),
        "policy": dict(plan["shared"].get("policy", {})),
        "runs": run_index,
        "stages": report_stages,
        "coupling_map": coupling_map,
        "warnings": [
            "All executed stages use development_reuse questions; results are diagnostic/exploratory only.",
            "Exploratory slices are descriptive and carry no significance claims.",
            "Confirmatory H2, H3, ablation, and external panels are recorded as blocked/separate boundaries.",
        ],
    }
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=Path("experiments/plan.yaml"))
    parser.add_argument("--runs-dir", type=Path, default=Path(".evalkit/runs"))
    parser.add_argument("--report", type=Path, default=Path("reports/experiment-program.json"))
    parser.add_argument("--stages", default=None,
                        help="Comma-separated stage ids to execute/analyze instead of all executable stages")
    parser.add_argument("--analyze-only", action="store_true",
                        help="Use existing runs; fail if any required run is missing")
    args = parser.parse_args(argv)

    plan = load_plan(args.plan)
    stage_filter = [item.strip() for item in args.stages.split(",") if item.strip()] if args.stages else None
    specs, _ = expand_run_specs(plan, stage_filter)
    try:
        ledger, run_info = ensure_runs(
            plan,
            specs,
            runs_dir=args.runs_dir,
            execute=not args.analyze_only,
        )
    except (ValueError, FileNotFoundError) as exc:
        print(f"experiment plan execution refused: {exc}", file=sys.stderr)
        return 2
    report = analyze_plan(plan, ledger, run_info, stage_filter=stage_filter)
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(rendered, encoding="utf-8")
    markdown_path = args.report.with_suffix(".md")
    markdown_path.write_text(_render_markdown(report), encoding="utf-8")
    gate_summary = {
        gate["gate_id"]: gate["passed"]
        for stage in report["stages"].values()
        if stage.get("status") == "analyzed"
        for gate in stage.get("gates", [])
    }
    print(json.dumps({
        "plan_id": report["plan_id"],
        "report": str(args.report),
        "markdown": str(markdown_path),
        "runs": len(report["runs"]),
        "stages": list(report["stages"].keys()),
        "confirmatory_status": report["confirmatory_status"],
        "gates": gate_summary,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

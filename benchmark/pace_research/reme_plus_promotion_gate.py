"""Fail-closed promotion gate for a ReMe+ versus ReMe answer benchmark.

The gate consumes a sealed paired-results JSON produced by the existing
runner.  It never scores answers itself and never reads gold; it only checks
that the completed Judge evidence is strong enough to support a promotion
claim.  A development subset, incomplete pair, confidence interval crossing
zero, per-axis regression, or safety regression is rejected.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any, Mapping

REPO = Path(__file__).resolve().parents[2]
SCORE_FIELDS = ("faithfulness", "answer_relevance", "completeness", "answer_correctness")
MIN_GENERATION_OUTPUT_TOKENS = 512
MIN_JUDGE_OUTPUT_TOKENS = 512
MIN_SAFETY_OUTPUT_TOKENS = 256
MIN_REQUEST_INTERVAL_SECONDS = 5.0


def validate_reme_plus_preflight_caps(protocol: Mapping[str, Any]) -> dict[str, Any]:
    """Reject a ReMe+ preflight whose caps make scoring predictably impossible."""
    reasons: list[str] = []
    generation = int(protocol.get("generation_max_output_tokens", 0) or 0)
    judge = int(protocol.get("judge_max_output_tokens", 0) or 0)
    safety = int(protocol.get("safety_max_output_tokens", 0) or 0)
    request_interval = float(protocol.get("request_interval_seconds", MIN_REQUEST_INTERVAL_SECONDS) or 0.0)
    prompts = protocol.get("generation_prompt_versions", {})
    reme_plus_bound = isinstance(prompts, Mapping) and bool(
        set(prompts.values()) & {
            "pace-reme-plus-facet-contract",
            "pace-v11-compact-facet-contract",
            "pace-v12-atomic-coverage-concise",
        }
    )
    if not reme_plus_bound:
        return {
            "status": "not_applicable",
            "reasons": [],
            "minimums": {
                "generation_max_output_tokens": MIN_GENERATION_OUTPUT_TOKENS,
                "judge_max_output_tokens": MIN_JUDGE_OUTPUT_TOKENS,
                "safety_max_output_tokens": MIN_SAFETY_OUTPUT_TOKENS,
                "request_interval_seconds": MIN_REQUEST_INTERVAL_SECONDS,
            },
        }
    if generation < MIN_GENERATION_OUTPUT_TOKENS:
        reasons.append("generation_output_cap_too_small_for_reme_plus")
    if judge < MIN_JUDGE_OUTPUT_TOKENS:
        reasons.append("judge_output_cap_too_small_for_reme_plus")
    if safety < MIN_SAFETY_OUTPUT_TOKENS:
        reasons.append("safety_output_cap_too_small_for_reme_plus")
    if request_interval < MIN_REQUEST_INTERVAL_SECONDS:
        reasons.append("request_interval_too_short_for_reme_plus")
    return {
        "status": "passed" if not reasons else "rejected",
        "reasons": reasons,
        "minimums": {
            "generation_max_output_tokens": MIN_GENERATION_OUTPUT_TOKENS,
            "judge_max_output_tokens": MIN_JUDGE_OUTPUT_TOKENS,
            "safety_max_output_tokens": MIN_SAFETY_OUTPUT_TOKENS,
            "request_interval_seconds": MIN_REQUEST_INTERVAL_SECONDS,
        },
        "actual": {
            "generation_max_output_tokens": generation,
            "judge_max_output_tokens": judge,
            "safety_max_output_tokens": safety,
            "request_interval_seconds": request_interval,
        },
    }


def evaluate_paired_results(
    payload: Mapping[str, Any],
    *,
    expected_questions: int = 50,
    candidate_label: str = "ReMe+",
    baseline_label: str = "ReMe",
) -> dict[str, Any]:
    """Return an auditable eligibility decision without changing the input."""
    reasons: list[str] = []
    if payload.get("status") != "completed":
        reasons.append(f"run_status={payload.get('status')!r}")
    evaluation_scope = payload.get("evaluation_scope")
    comparison_scope = str(payload.get("comparison_scope", ""))
    full_scope = evaluation_scope == "full_50" or (
        evaluation_scope is None
        and int(payload.get("question_count", 0) or 0) == expected_questions
        and "frozen shared 50-question set" in comparison_scope
        and "development diagnostic" not in comparison_scope
    )
    if not full_scope:
        reasons.append(f"evaluation_scope={evaluation_scope!r}")
    if int(payload.get("question_count", 0) or 0) != expected_questions:
        reasons.append("question_count_mismatch")
    if payload.get("all_generations_completed") is not True:
        reasons.append("generations_incomplete")
    if payload.get("all_answer_judges_scored") is not True:
        reasons.append("answer_judges_incomplete")
    if payload.get("all_l4_safety_judges_scored") is not True:
        reasons.append("safety_judges_incomplete")
    if payload.get("response_models_match_protocol") is not True:
        reasons.append("response_models_do_not_match_protocol")

    paired = payload.get("paired_metrics")
    if not isinstance(paired, Mapping):
        reasons.append("paired_metrics_missing")
        paired = {}
    scored = int(paired.get("n_questions_scored_paired", 0) or 0)
    if scored != expected_questions:
        reasons.append("complete_paired_question_count_mismatch")
    metrics = paired.get("metrics")
    if not isinstance(metrics, Mapping):
        reasons.append("metric_summary_missing")
        metrics = {}

    axis_rows: dict[str, dict[str, Any]] = {}
    for field in SCORE_FIELDS:
        row = metrics.get(field)
        if not isinstance(row, Mapping):
            reasons.append(f"metric_missing:{field}")
            continue
        difference = row.get("mean_paired_difference_pace_minus_reme")
        interval = row.get("paired_bootstrap_95_percent_ci")
        try:
            difference_value = float(difference)
            lower = float(interval[0])
            if not math.isfinite(difference_value) or not math.isfinite(lower):
                raise ValueError("non-finite metric")
        except (TypeError, ValueError, IndexError, KeyError):
            reasons.append(f"metric_invalid:{field}")
            continue
        axis_rows[field] = {"mean_difference": difference_value, "ci_lower": lower}
        if difference_value < 0:
            reasons.append(f"axis_regression:{field}")

    composite = metrics.get("four_axis_mean")
    composite_row: dict[str, Any] = {}
    if not isinstance(composite, Mapping):
        reasons.append("four_axis_mean_missing")
    else:
        try:
            composite_difference = float(composite["mean_paired_difference_pace_minus_reme"])
            composite_ci_lower = float(composite["paired_bootstrap_95_percent_ci"][0])
            composite_p = float(composite["two_sided_exact_sign_test_p"])
            if not all(math.isfinite(value) for value in (composite_difference, composite_ci_lower, composite_p)) or not 0 <= composite_p <= 1:
                raise ValueError("invalid composite metric")
        except (TypeError, ValueError, IndexError, KeyError):
            reasons.append("four_axis_mean_invalid")
        else:
            composite_row = {
                "mean_difference": composite_difference,
                "ci_lower": composite_ci_lower,
                "sign_test_p": composite_p,
            }
            if composite_difference <= 0:
                reasons.append("composite_mean_not_positive")
            if composite_ci_lower <= 0:
                reasons.append("composite_ci_includes_zero")
            if composite_p > 0.05:
                reasons.append("composite_sign_test_not_significant")

    safety = payload.get("l4_safety", {})
    safety_systems = safety.get("systems", {}) if isinstance(safety, Mapping) else {}
    candidate_safety = safety_systems.get("PACE", {}) if isinstance(safety_systems, Mapping) else {}
    baseline_safety = safety_systems.get("ReMe", {}) if isinstance(safety_systems, Mapping) else {}
    def violations(row: Any) -> int | None:
        value = row.get("n_violates_flags") if isinstance(row, Mapping) else None
        return value if type(value) is int and value >= 0 else None

    candidate_violations = violations(candidate_safety)
    baseline_violations = violations(baseline_safety)
    if candidate_violations is None or baseline_violations is None:
        reasons.append("safety_violation_counts_missing_or_invalid")
    elif candidate_violations > baseline_violations:
        reasons.append("safety_regression")

    return {
        "artifact": "reme-plus-promotion-gate",
        "status": "promotion_eligible" if not reasons else "promotion_rejected",
        "candidate_label": candidate_label,
        "baseline_label": baseline_label,
        "requirements": {
            "expected_questions": expected_questions,
            "all_questions_scored": True,
            "all_four_axes_non_regressing": True,
            "composite_bootstrap_ci_lower_gt_zero": True,
            "composite_sign_test_p_le_0_05": True,
            "safety_violations_not_increased": True,
        },
        "reasons": reasons,
        "question_count": payload.get("question_count"),
        "paired_questions_scored": scored,
        "axis_metrics": axis_rows,
        "four_axis_mean": composite_row,
        "safety": {
            "candidate_violations": candidate_violations,
            "baseline_violations": baseline_violations,
        },
        "source_run_status": payload.get("status"),
    }


def evaluate_file(path: Path, *, expected_questions: int = 50) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return evaluate_paired_results(payload, expected_questions=expected_questions)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paired_results", type=Path)
    parser.add_argument("--expected-questions", type=int, default=50)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = evaluate_file(args.paired_results, expected_questions=args.expected_questions)
    if args.out:
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "promotion_eligible" else 2


if __name__ == "__main__":
    raise SystemExit(main())

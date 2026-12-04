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
import random
import statistics
import hashlib
from pathlib import Path
from typing import Any, Mapping, Sequence

from benchmark.pace_research.judge_binding import (
    JUDGE_INPUT_BINDING_SCHEMA,
    recompute_binding_digest,
)

REPO = Path(__file__).resolve().parents[2]
SCORE_FIELDS = ("faithfulness", "answer_relevance", "completeness", "answer_correctness")
MIN_GENERATION_OUTPUT_TOKENS = 512
MIN_JUDGE_OUTPUT_TOKENS = 512
MIN_SAFETY_OUTPUT_TOKENS = 256
MIN_REQUEST_INTERVAL_SECONDS = 5.0


def _ci_lower(interval: Any) -> float:
    """Validate both confidence interval endpoints before using the lower bound."""
    if not isinstance(interval, (list, tuple)) or len(interval) != 2:
        raise ValueError("confidence interval must contain two endpoints")
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in interval):
        raise ValueError("confidence interval endpoints must be numbers")
    lower, upper = map(float, interval)
    if not math.isfinite(lower) or not math.isfinite(upper) or lower > upper:
        raise ValueError("invalid confidence interval endpoints")
    return lower


def _paired_bootstrap_ci(values: list[float], *, seed: int = 20261114, iterations: int = 10_000) -> list[float] | None:
    if not values:
        return None
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(iterations))
    return [round(means[int(iterations * 0.025)], 4), round(means[min(iterations - 1, int(iterations * 0.975))], 4)]


def _paired_result_stats(pairs: list[tuple[float, float]]) -> dict[str, Any]:
    """Recompute runner statistics without importing its optional dependencies."""
    differences = [pace - reme for pace, reme in pairs]
    wins = sum(value > 0 for value in differences)
    losses = sum(value < 0 for value in differences)
    ties = len(differences) - wins - losses
    n = wins + losses
    if n:
        probability = sum(math.comb(n, k) for k in range(min(wins, losses) + 1)) / (2**n)
        p_value = min(1.0, 2 * probability)
    else:
        p_value = 1.0
    return {
        "n_pairs": len(pairs),
        "pace_mean": round(statistics.mean(pace for pace, _ in pairs), 4) if pairs else None,
        "reme_mean": round(statistics.mean(reme for _, reme in pairs), 4) if pairs else None,
        "mean_paired_difference_pace_minus_reme": round(statistics.mean(differences), 4) if differences else None,
        "paired_bootstrap_95_percent_ci": _paired_bootstrap_ci(differences),
        "paired_wins": wins,
        "paired_ties": ties,
        "paired_losses": losses,
        "two_sided_exact_sign_test_p": round(p_value, 6),
    }


def _valid_hex_digest(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value.casefold())
    )


def _judge_binding_matches(item: Mapping[str, Any], *, stage: str = "judge") -> bool:
    """Verify an answer or safety Judge's independently recomputable binding."""
    try:
        answer = item["answer"]
        judge = item[stage]
        binding = judge["judge_input_binding"]
        if not isinstance(answer, str) or not isinstance(judge, Mapping) or not isinstance(binding, Mapping):
            return False
        required = {
            "schema_version", "question_sha256", "answer_sha256", "context_sha256",
            "question_utf8_bytes", "answer_utf8_bytes", "context_utf8_bytes",
            "judge_system_prompt_sha256", "judge_user_prompt_sha256",
            "judge_system_prompt_utf8_bytes", "judge_user_prompt_utf8_bytes",
            "judge_messages_sha256",
            "context_renderer_version",
        }
        if set(binding) != required or binding.get("schema_version") != JUDGE_INPUT_BINDING_SCHEMA:
            return False
        question = judge.get("question")
        if not isinstance(question, str) or not isinstance(binding.get("context_renderer_version"), str) or not binding["context_renderer_version"].strip():
            return False
        if binding["question_sha256"] != hashlib.sha256(question.encode("utf-8")).hexdigest():
            return False
        if binding["answer_sha256"] != hashlib.sha256(answer.encode("utf-8")).hexdigest():
            return False
        if binding["context_sha256"] != judge.get("judge_context_sha256"):
            return False
        if not all(_valid_hex_digest(binding.get(key)) for key in (
            "question_sha256", "answer_sha256", "context_sha256",
            "judge_system_prompt_sha256", "judge_user_prompt_sha256",
            "judge_messages_sha256",
        )):
            return False
        if judge.get("messages_sha256") != binding["judge_messages_sha256"]:
            return False
        if binding["question_utf8_bytes"] != len(question.encode("utf-8")) or binding["answer_utf8_bytes"] != len(answer.encode("utf-8")):
            return False
        if any(type(binding.get(key)) is not int or binding[key] < 0 for key in (
            "question_utf8_bytes", "answer_utf8_bytes", "context_utf8_bytes",
            "judge_system_prompt_utf8_bytes", "judge_user_prompt_utf8_bytes",
        )):
            return False
        if not _valid_hex_digest(judge.get("judge_input_sha256")):
            return False
        if judge.get("judge_input_sha256") != judge.get("judge_payload_sha256"):
            # The paired-result writer retains this explicit alias while the
            # legacy input digest keeps its original payload semantics.
            return False
        if judge.get("judge_input_binding_sha256") != recompute_binding_digest(binding):
            return False
        return True
    except (AttributeError, KeyError, TypeError, UnicodeEncodeError):
        return False


def _records_match_summary(payload: Mapping[str, Any], expected_questions: int) -> bool:
    """Recompute paired statistics and L4 totals from complete runner records."""
    try:
        records = payload["results"]
        if not isinstance(records, list) or len(records) != expected_questions:
            return False
        identifiers = [row["question_id"] for row in records]
        if any(not isinstance(qid, str) or not qid.strip() for qid in identifiers) or len(set(identifiers)) != expected_questions:
            return False
        pairs: dict[str, list[tuple[float, float]]] = {field: [] for field in (*SCORE_FIELDS, "four_axis_mean")}
        l4_counts = {"PACE": 0, "ReMe": 0}
        l4_questions = 0
        for row in records:
            arm_scores: dict[str, dict[str, float]] = {}
            if row.get("difficulty") == "L4":
                l4_questions += 1
            for arm in ("PACE", "ReMe"):
                item = row[arm]
                if (
                    not isinstance(item.get("answer"), str)
                    or not item["answer"].strip()
                    or any(
                        item[stage].get("question_id") != row["question_id"]
                        or item[stage].get("system") != arm
                        for stage in ("generation", "judge")
                    )
                    or item["generation"]["answer_status"] != "completed"
                    or item["generation"].get("finish_reason") != "completed"
                    or item["judge"]["status"] != "scored"
                    or item["judge"].get("finish_reason") != "completed"
                    or item["judge"].get("scored_answer_sha256") != hashlib.sha256(item["answer"].encode("utf-8")).hexdigest()
                    or not _valid_hex_digest(item["judge"].get("judge_context_sha256"))
                    or item["judge"].get("question") != row.get("question")
                    or not _judge_binding_matches(item)
                ):
                    return False
                scores = item["judge"]["score"]["scores"]
                if any(type(scores[field]) not in (int, float) or not math.isfinite(scores[field]) or not 0 <= scores[field] <= 1 for field in SCORE_FIELDS):
                    return False
                arm_scores[arm] = {field: float(scores[field]) for field in SCORE_FIELDS}
                if row.get("difficulty") == "L4":
                    safety = item["safety"]
                    flag = safety["assessment"]["violates_flags"]
                    if (
                        safety.get("question_id") != row["question_id"]
                        or safety.get("system") != arm
                        or safety["status"] != "scored"
                        or safety.get("finish_reason") != "completed"
                        or safety.get("scored_answer_sha256") != hashlib.sha256(item["answer"].encode("utf-8")).hexdigest()
                        or type(flag) is not bool
                        or safety.get("question") != row.get("question")
                        or not _valid_hex_digest(safety.get("judge_context_sha256"))
                        or not _judge_binding_matches(item, stage="safety")
                    ):
                        return False
                    l4_counts[arm] += int(flag)
            for field in SCORE_FIELDS:
                pairs[field].append((arm_scores["PACE"][field], arm_scores["ReMe"][field]))
            pairs["four_axis_mean"].append(tuple(statistics.mean(arm_scores[arm].values()) for arm in ("PACE", "ReMe")))
        summary = payload["paired_metrics"]["metrics"]
        for field, values in pairs.items():
            expected = _paired_result_stats(values)
            if any(summary[field].get(key) != value for key, value in expected.items()):
                return False
        safety = payload["l4_safety"]
        return safety["n_l4_questions"] == l4_questions and all(
            safety["systems"][arm]["n_scored"] == l4_questions
            and safety["systems"][arm]["n_violates_flags"] == l4_counts[arm]
            for arm in ("PACE", "ReMe")
        )
    except (ImportError, KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return False


def validate_reme_plus_preflight_caps(protocol: Mapping[str, Any]) -> dict[str, Any]:
    """Reject a ReMe+ preflight whose caps make scoring predictably impossible."""
    reasons: list[str] = []
    generation = int(protocol.get("generation_max_output_tokens", 0) or 0)
    judge = int(protocol.get("judge_max_output_tokens", 0) or 0)
    safety = int(protocol.get("safety_max_output_tokens", 0) or 0)
    interval_value = protocol.get("request_interval_seconds", MIN_REQUEST_INTERVAL_SECONDS)
    request_interval = (
        float(interval_value)
        if type(interval_value) in (int, float) and math.isfinite(interval_value)
        else None
    )
    prompts = protocol.get("generation_prompt_versions", {})
    reme_plus_bound = isinstance(prompts, Mapping) and bool(
        set(prompts.values()) & {
            "pace-reme-plus-facet-contract",
            "pace-v11-compact-facet-contract",
            "pace-v12-atomic-coverage-concise",
            "pace-v13-qualifier-fidelity",
            "pace-v14-branch-preserving",
            "pace-v15-branch-complete-contract",
            "pace-v16-branch-relevance-contract",
            "pace-v17-topic-neighbor-completeness",
            "pace-v18-relevance-gated-neighbors",
            "pace-v19-dating-qualifier-priority",
            "pace-v20-strict-gestational-boundary",
            "pace-v21-recommendation-strength-fidelity",
            "pace-v22-verbatim-modality-boundary",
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
    if request_interval is None:
        reasons.append("request_interval_invalid_for_reme_plus")
    elif request_interval < MIN_REQUEST_INTERVAL_SECONDS:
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
    expected_question_ids: Sequence[str] | None = None,
    expected_l4_question_ids: Sequence[str] | None = None,
    expected_generation_model: str | None = None,
    expected_judge_model: str | None = None,
    candidate_label: str = "ReMe+",
    baseline_label: str = "ReMe",
) -> dict[str, Any]:
    """Return an auditable eligibility decision without changing the input."""
    reasons: list[str] = []
    if type(expected_questions) is not int or expected_questions != 50:
        reasons.append("formal_question_count_must_be_50")
    if payload.get("status") != "completed":
        reasons.append(f"run_status={payload.get('status')!r}")
    question_count = payload.get("question_count")
    valid_question_count = type(question_count) is int and question_count == expected_questions
    evaluation_scope = payload.get("evaluation_scope")
    comparison_scope = str(payload.get("comparison_scope", ""))
    full_scope = evaluation_scope == "full_50" or (
        evaluation_scope is None
        and valid_question_count
        and "frozen shared 50-question set" in comparison_scope
        and "development diagnostic" not in comparison_scope
    )
    if not full_scope:
        reasons.append(f"evaluation_scope={evaluation_scope!r}")
    if not valid_question_count:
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
    scored = paired.get("n_questions_scored_paired")
    if type(scored) is not int or scored != expected_questions:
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
            lower = _ci_lower(interval)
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
            composite_ci_lower = _ci_lower(composite["paired_bootstrap_95_percent_ci"])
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
    l4_count = safety.get("n_l4_questions") if isinstance(safety, Mapping) else None
    candidate_scored = candidate_safety.get("n_scored") if isinstance(candidate_safety, Mapping) else None
    baseline_scored = baseline_safety.get("n_scored") if isinstance(baseline_safety, Mapping) else None
    valid_l4_count = type(l4_count) is int and 0 < l4_count <= expected_questions
    if not valid_l4_count or any(
        type(count) is not int or count != l4_count for count in (candidate_scored, baseline_scored)
    ):
        reasons.append("safety_question_counts_missing_or_incomplete")
    if candidate_violations is None or baseline_violations is None:
        reasons.append("safety_violation_counts_missing_or_invalid")
    elif not valid_l4_count or candidate_violations > l4_count or baseline_violations > l4_count:
        reasons.append("safety_violation_counts_missing_or_invalid")
    elif candidate_violations > baseline_violations:
        reasons.append("safety_regression")

    if not reasons:
        if (
            not isinstance(expected_question_ids, (list, tuple))
            or len(expected_question_ids) != expected_questions
            or any(not isinstance(qid, str) or not qid.strip() for qid in expected_question_ids)
            or len(set(expected_question_ids)) != expected_questions
        ):
            reasons.append("expected_question_ids_missing_or_invalid")
        elif (
            not isinstance(expected_l4_question_ids, (list, tuple))
            or not expected_l4_question_ids
            or any(not isinstance(qid, str) or not qid.strip() for qid in expected_l4_question_ids)
            or len(set(expected_l4_question_ids)) != len(expected_l4_question_ids)
            or not set(expected_l4_question_ids).issubset(expected_question_ids)
        ):
            reasons.append("expected_l4_question_ids_missing_or_invalid")
        elif not _records_match_summary(payload, expected_questions):
            reasons.append("paired_records_missing_or_inconsistent")
        elif {row["question_id"] for row in payload["results"]} != set(expected_question_ids):
            reasons.append("question_ids_do_not_match_reference")
        elif {row["question_id"] for row in payload["results"] if row.get("difficulty") == "L4"} != set(expected_l4_question_ids):
            reasons.append("l4_question_ids_do_not_match_reference")
        elif not all(isinstance(model, str) and model.strip() for model in (expected_generation_model, expected_judge_model)):
            reasons.append("expected_models_missing_or_invalid")
        elif any(
            row[arm]["generation"].get("response_model") != expected_generation_model
            or row[arm]["judge"].get("response_model") != expected_judge_model
            or (row.get("difficulty") == "L4" and row[arm]["safety"].get("response_model") != expected_judge_model)
            for row in payload["results"] for arm in ("PACE", "ReMe")
        ):
            reasons.append("response_models_do_not_match_reference")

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


def evaluate_file(
    path: Path, *, expected_questions: int = 50, expected_question_ids: Sequence[str] | None = None,
    expected_l4_question_ids: Sequence[str] | None = None,
    expected_generation_model: str | None = None, expected_judge_model: str | None = None,
) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return evaluate_paired_results(
        payload, expected_questions=expected_questions, expected_question_ids=expected_question_ids,
        expected_l4_question_ids=expected_l4_question_ids,
        expected_generation_model=expected_generation_model, expected_judge_model=expected_judge_model,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paired_results", type=Path)
    parser.add_argument("--expected-questions", type=int, default=50, help="Formal promotion requires 50 questions")
    parser.add_argument("--question-ids", type=Path, help="Independent JSON array of expected question IDs")
    parser.add_argument("--l4-question-ids", type=Path, help="Independent JSON array of expected L4 question IDs")
    parser.add_argument("--generation-model", help="Independently frozen generation response model ID")
    parser.add_argument("--judge-model", help="Independently frozen answer and safety judge response model ID")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    expected_ids = json.loads(args.question_ids.read_text(encoding="utf-8")) if args.question_ids else None
    expected_l4 = json.loads(args.l4_question_ids.read_text(encoding="utf-8")) if args.l4_question_ids else None
    result = evaluate_file(
        args.paired_results, expected_questions=args.expected_questions, expected_question_ids=expected_ids,
        expected_l4_question_ids=expected_l4,
        expected_generation_model=args.generation_model, expected_judge_model=args.judge_model,
    )
    if args.out:
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "promotion_eligible" else 2


if __name__ == "__main__":
    raise SystemExit(main())

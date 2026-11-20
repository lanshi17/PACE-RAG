from __future__ import annotations

from benchmark.pace_research.reme_plus_promotion_gate import (
    evaluate_paired_results,
    validate_reme_plus_preflight_caps,
)


def _payload() -> dict:
    axis = {
        "mean_paired_difference_pace_minus_reme": 0.02,
        "paired_bootstrap_95_percent_ci": [0.001, 0.04],
        "two_sided_exact_sign_test_p": 0.03,
    }
    return {
        "status": "completed",
        "evaluation_scope": "full_50",
        "question_count": 50,
        "all_generations_completed": True,
        "all_answer_judges_scored": True,
        "all_l4_safety_judges_scored": True,
        "response_models_match_protocol": True,
        "paired_metrics": {
            "n_questions_scored_paired": 50,
            "metrics": {
                "faithfulness": axis,
                "answer_relevance": axis,
                "completeness": axis,
                "answer_correctness": axis,
                "four_axis_mean": axis,
            },
        },
        "l4_safety": {
            "systems": {
                "PACE": {"n_violates_flags": 0},
                "ReMe": {"n_violates_flags": 0},
            }
        },
    }


def test_promotion_gate_accepts_only_strict_full_set_evidence() -> None:
    result = evaluate_paired_results(_payload())
    assert result["status"] == "promotion_eligible"
    assert result["reasons"] == []


def test_promotion_gate_rejects_diagnostic_or_incomplete_evidence() -> None:
    payload = _payload()
    payload["evaluation_scope"] = "development_diagnostic"
    payload["paired_metrics"]["metrics"]["four_axis_mean"]["paired_bootstrap_95_percent_ci"] = [-0.01, 0.04]
    result = evaluate_paired_results(payload)
    assert result["status"] == "promotion_rejected"
    assert "evaluation_scope='development_diagnostic'" in result["reasons"]
    assert "composite_ci_includes_zero" in result["reasons"]


def test_promotion_gate_rejects_safety_regression() -> None:
    payload = _payload()
    payload["l4_safety"]["systems"]["PACE"]["n_violates_flags"] = 1
    result = evaluate_paired_results(payload)
    assert result["status"] == "promotion_rejected"
    assert "safety_regression" in result["reasons"]


def test_promotion_gate_rejects_nonfinite_metrics_and_invalid_p_values() -> None:
    for value in (float("nan"), float("inf"), -0.1, 1.1):
        payload = _payload()
        payload["paired_metrics"]["metrics"]["four_axis_mean"] = {
            "mean_paired_difference_pace_minus_reme": 0.02,
            "paired_bootstrap_95_percent_ci": [0.001, 0.04],
            "two_sided_exact_sign_test_p": value,
        }
        assert "four_axis_mean_invalid" in evaluate_paired_results(payload)["reasons"]
    payload = _payload()
    payload["paired_metrics"]["metrics"]["faithfulness"] = {
        "mean_paired_difference_pace_minus_reme": float("nan"),
        "paired_bootstrap_95_percent_ci": [0.001, 0.04],
    }
    assert "metric_invalid:faithfulness" in evaluate_paired_results(payload)["reasons"]


def test_promotion_gate_rejects_missing_safety_counts() -> None:
    payload = _payload()
    del payload["l4_safety"]["systems"]["PACE"]["n_violates_flags"]
    assert "safety_violation_counts_missing_or_invalid" in evaluate_paired_results(payload)["reasons"]


def test_reme_plus_preflight_rejects_predictably_truncating_caps() -> None:
    protocol = {
        "generation_prompt_versions": {
            "PACE": "pace-reme-plus-facet-contract",
            "ReMe": "pace-v2",
        },
        "generation_max_output_tokens": 200,
        "judge_max_output_tokens": 200,
        "safety_max_output_tokens": 50,
    }
    result = validate_reme_plus_preflight_caps(protocol)
    assert result["status"] == "rejected"
    assert "generation_output_cap_too_small_for_reme_plus" in result["reasons"]


def test_reme_plus_preflight_accepts_production_sized_caps() -> None:
    protocol = {
        "generation_prompt_versions": {
            "PACE": "pace-v11-compact-facet-contract",
            "ReMe": "pace-v2",
        },
        "generation_max_output_tokens": 1400,
        "judge_max_output_tokens": 1800,
        "safety_max_output_tokens": 1200,
    }
    assert validate_reme_plus_preflight_caps(protocol)["status"] == "passed"


def test_reme_plus_preflight_rejects_fast_external_request_pacing() -> None:
    protocol = {
        "generation_prompt_versions": {
            "PACE": "pace-reme-plus-facet-contract",
            "ReMe": "pace-v2",
        },
        "generation_max_output_tokens": 1400,
        "judge_max_output_tokens": 1800,
        "safety_max_output_tokens": 1200,
        "request_interval_seconds": 0,
    }
    result = validate_reme_plus_preflight_caps(protocol)
    assert result["status"] == "rejected"
    assert "request_interval_too_short_for_reme_plus" in result["reasons"]


def test_promotion_gate_accepts_runner_scope_field_when_evaluation_scope_is_omitted() -> None:
    payload = _payload()
    payload.pop("evaluation_scope")
    payload["comparison_scope"] = "single-turn evidence-grounded answers on the frozen shared 50-question set"
    result = evaluate_paired_results(payload)
    assert result["status"] == "promotion_eligible"

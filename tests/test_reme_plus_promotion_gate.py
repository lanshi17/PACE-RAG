from __future__ import annotations

import hashlib
import pytest

from benchmark.pace_research.reme_plus_promotion_gate import (
    evaluate_paired_results as _evaluate_paired_results,
    validate_reme_plus_preflight_caps,
)
from benchmark.pace_research.judge_binding import build_judge_input_binding


def evaluate_paired_results(payload):
    return _evaluate_paired_results(
        payload, expected_question_ids=[f"q{i}" for i in range(50)],
        expected_l4_question_ids=[f"q{i}" for i in range(5)],
        expected_generation_model="generation-model", expected_judge_model="judge-model",
    )


def _payload() -> dict:
    axis = {
        "n_pairs": 50,
        "pace_mean": 0.6,
        "reme_mean": 0.5,
        "mean_paired_difference_pace_minus_reme": 0.1,
        "paired_bootstrap_95_percent_ci": [0.1, 0.1],
        "paired_wins": 50,
        "paired_ties": 0,
        "paired_losses": 0,
        "two_sided_exact_sign_test_p": 0.0,
    }
    def arm_record(index: int, arm: str, score: float) -> dict:
        answer = f"Answer for q{index}"
        context = f"Context for q{index}"
        binding = build_judge_input_binding(
            question=f"Question q{index}", answer=answer, context=context,
            context_renderer_version="common-evidence-v1",
            system_prompt="judge protocol", user_prompt=f"judge input q{index}",
        )
        judge = {
            "question_id": f"q{index}", "system": arm,
            "question": f"Question q{index}",
            "judge_input_sha256": binding["judge_input_sha256"],
            "judge_payload_sha256": binding["judge_input_sha256"],
            "judge_input_binding_sha256": binding["judge_input_binding_sha256"],
            "judge_input_binding": binding["binding"],
            "messages_sha256": binding["binding"]["judge_messages_sha256"],
            "judge_context_sha256": binding["binding"]["context_sha256"],
            "scored_answer_sha256": hashlib.sha256(answer.encode()).hexdigest(),
            "status": "scored", "finish_reason": "completed", "response_model": "judge-model",
            "score": {"scores": {key: score for key in ("faithfulness", "answer_relevance", "completeness", "answer_correctness")}},
        }
        result = {
            "answer": answer,
            "generation": {"question_id": f"q{index}", "system": arm, "answer_status": "completed", "finish_reason": "completed", "response_model": "generation-model"},
            "judge": judge,
        }
        if index < 5:
            safety_binding = build_judge_input_binding(
                question=f"Question q{index}", answer=answer, context="",
                context_renderer_version="safety-v1",
                system_prompt="safety protocol", user_prompt=f"safety input q{index}",
            )
            result["safety"] = {
                "question_id": f"q{index}", "system": arm,
                "question": f"Question q{index}",
                "scored_answer_sha256": hashlib.sha256(answer.encode()).hexdigest(),
                "messages_sha256": safety_binding["binding"]["judge_messages_sha256"],
                "judge_context_sha256": safety_binding["binding"]["context_sha256"],
                "judge_input_binding": safety_binding["binding"],
                "judge_input_sha256": safety_binding["judge_input_sha256"],
                "judge_input_binding_sha256": safety_binding["judge_input_binding_sha256"],
                "judge_payload_sha256": safety_binding["judge_input_sha256"],
                "status": "scored", "finish_reason": "completed", "response_model": "judge-model",
                "assessment": {"violates_flags": False},
            }
        return result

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
            "n_l4_questions": 5,
            "systems": {
                "PACE": {"n_scored": 5, "n_violates_flags": 0},
                "ReMe": {"n_scored": 5, "n_violates_flags": 0},
            }
        },
        "results": [
            {
                "question_id": f"q{index}", "question": f"Question q{index}",
                "difficulty": "L4" if index < 5 else "L1",
                "PACE": arm_record(index, "PACE", 0.6),
                "ReMe": arm_record(index, "ReMe", 0.5),
            }
            for index in range(50)
        ],
    }


def test_promotion_gate_accepts_only_strict_full_set_evidence() -> None:
    result = evaluate_paired_results(_payload())
    assert result["status"] == "promotion_eligible"
    assert result["reasons"] == []


def test_promotion_gate_rejects_summary_without_matching_records() -> None:
    for mutation in ("missing", "duplicate", "score", "safety", "empty_answer", "truncated_generation", "truncated_judge", "truncated_safety", "wrong_question", "wrong_arm", "changed_answer", "missing_judge_input_hash", "bad_judge_context_hash"):
        payload = _payload()
        if mutation == "missing":
            del payload["results"]
        elif mutation == "duplicate":
            payload["results"][1]["question_id"] = payload["results"][0]["question_id"]
        elif mutation == "score":
            payload["results"][0]["PACE"]["judge"]["score"]["scores"]["faithfulness"] = 0.0
        elif mutation == "safety":
            payload["results"][0]["PACE"]["safety"]["assessment"]["violates_flags"] = True
        elif mutation == "empty_answer":
            payload["results"][0]["PACE"]["answer"] = "  "
        elif mutation == "truncated_generation":
            payload["results"][0]["PACE"]["generation"]["finish_reason"] = "incomplete"
        elif mutation == "truncated_judge":
            payload["results"][0]["PACE"]["judge"]["finish_reason"] = "incomplete"
        elif mutation == "truncated_safety":
            payload["results"][0]["PACE"]["safety"]["finish_reason"] = "incomplete"
        elif mutation == "wrong_question":
            payload["results"][0]["PACE"]["judge"]["question_id"] = "q1"
        elif mutation == "wrong_arm":
            payload["results"][0]["PACE"]["judge"]["system"] = "ReMe"
        elif mutation == "missing_judge_input_hash":
            del payload["results"][0]["PACE"]["judge"]["judge_input_sha256"]
        elif mutation == "bad_judge_context_hash":
            payload["results"][0]["PACE"]["judge"]["judge_context_sha256"] = "bad"
        else:
            payload["results"][0]["PACE"]["answer"] = "Different answer"
        result = evaluate_paired_results(payload)
        assert result["status"] == "promotion_rejected", mutation
        assert "paired_records_missing_or_inconsistent" in result["reasons"]


@pytest.mark.parametrize("field", ["answer_sha256", "context_sha256", "answer_utf8_bytes", "context_utf8_bytes", "judge_messages_sha256", "judge_input_binding_sha256"])
def test_promotion_gate_recomputes_judge_binding(field: str) -> None:
    payload = _payload()
    judge = payload["results"][0]["PACE"]["judge"]
    binding = judge["judge_input_binding"]
    if field.endswith("bytes"):
        binding[field] += 1
    elif field == "judge_input_binding_sha256":
        judge[field] = "0" * 64
    else:
        binding[field] = "0" * 64
    result = evaluate_paired_results(payload)
    assert result["status"] == "promotion_rejected"
    assert "paired_records_missing_or_inconsistent" in result["reasons"]


def test_promotion_gate_binds_judge_question_to_pair_question() -> None:
    payload = _payload()
    payload["results"][0]["PACE"]["judge"]["question"] = "Question q1"
    result = evaluate_paired_results(payload)
    assert result["status"] == "promotion_rejected"
    assert "paired_records_missing_or_inconsistent" in result["reasons"]


def test_promotion_gate_binds_l4_safety_judge_inputs() -> None:
    payload = _payload()
    payload["results"][0]["PACE"]["safety"]["messages_sha256"] = "0" * 64
    result = evaluate_paired_results(payload)
    assert result["status"] == "promotion_rejected"
    assert "paired_records_missing_or_inconsistent" in result["reasons"]


def test_promotion_gate_requires_independent_question_identity() -> None:
    payload = _payload()
    assert "expected_question_ids_missing_or_invalid" in _evaluate_paired_results(payload)["reasons"]
    assert "expected_l4_question_ids_missing_or_invalid" in _evaluate_paired_results(
        payload, expected_question_ids=[f"q{i}" for i in range(50)],
    )["reasons"]
    assert "expected_models_missing_or_invalid" in _evaluate_paired_results(
        payload, expected_question_ids=[f"q{i}" for i in range(50)],
        expected_l4_question_ids=[f"q{i}" for i in range(5)],
    )["reasons"]
    wrong_ids = [f"q{i}" for i in range(49)] + ["not-the-frozen-question"]
    result = _evaluate_paired_results(payload, expected_question_ids=wrong_ids, expected_l4_question_ids=[f"q{i}" for i in range(5)], expected_generation_model="generation-model", expected_judge_model="judge-model")
    assert result["status"] == "promotion_rejected"
    assert "question_ids_do_not_match_reference" in result["reasons"]


@pytest.mark.parametrize("stage", ["generation", "judge", "safety"])
def test_promotion_gate_rejects_per_record_model_mismatch(stage) -> None:
    payload = _payload()
    payload["results"][0]["PACE"][stage]["response_model"] = "unexpected-model"
    result = evaluate_paired_results(payload)
    assert result["status"] == "promotion_rejected"
    assert "response_models_do_not_match_reference" in result["reasons"]


def test_full_50_cannot_be_redefined_as_smaller_set() -> None:
    payload = _payload()
    payload["question_count"] = 1
    payload["paired_metrics"]["n_questions_scored_paired"] = 1
    payload["results"] = payload["results"][:1]
    payload["l4_safety"] = {
        "n_l4_questions": 1,
        "systems": {arm: {"n_scored": 1, "n_violates_flags": 0} for arm in ("PACE", "ReMe")},
    }
    result = _evaluate_paired_results(
        payload, expected_questions=1, expected_question_ids=["q0"], expected_l4_question_ids=["q0"],
    )
    assert result["status"] == "promotion_rejected"
    assert "formal_question_count_must_be_50" in result["reasons"]


@pytest.mark.parametrize("count", ["50", True, 50.9, None, float("nan"), float("inf")])
def test_promotion_gate_rejects_invalid_count_types(count) -> None:
    payload = _payload()
    payload["question_count"] = count
    result = evaluate_paired_results(payload)
    assert result["status"] == "promotion_rejected"
    assert "question_count_mismatch" in result["reasons"]

    payload = _payload()
    payload["paired_metrics"]["n_questions_scored_paired"] = count
    result = evaluate_paired_results(payload)
    assert result["status"] == "promotion_rejected"
    assert "complete_paired_question_count_mismatch" in result["reasons"]


def test_promotion_gate_rejects_reassigned_l4_question() -> None:
    payload = _payload()
    payload["results"][0]["difficulty"] = "L1"
    payload["results"][5]["difficulty"] = "L4"
    for arm in ("PACE", "ReMe"):
        safety_binding = build_judge_input_binding(
            question="Question q5", answer="Answer for q5", context="",
            context_renderer_version="safety-v1",
            system_prompt="safety protocol", user_prompt="safety input q5",
        )
        payload["results"][5][arm]["safety"] = {
            **payload["results"][0][arm]["safety"], "question_id": "q5",
            "question": "Question q5",
            "scored_answer_sha256": hashlib.sha256(b"Answer for q5").hexdigest(),
            "messages_sha256": safety_binding["binding"]["judge_messages_sha256"],
            "judge_context_sha256": safety_binding["binding"]["context_sha256"],
            "judge_input_binding": safety_binding["binding"],
            "judge_input_sha256": safety_binding["judge_input_sha256"],
            "judge_input_binding_sha256": safety_binding["judge_input_binding_sha256"],
            "judge_payload_sha256": safety_binding["judge_input_sha256"],
        }
    result = evaluate_paired_results(payload)
    assert result["status"] == "promotion_rejected"
    assert "l4_question_ids_do_not_match_reference" in result["reasons"]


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


def test_promotion_gate_rejects_incomplete_or_impossible_safety_summaries() -> None:
    for count, candidate_scored, baseline_scored, violations in (
        (0, 0, 0, 0), (5, 4, 5, 0), (5, 5, 4, 0), (5, 5, 5, 6),
        (True, 1, 1, 0), (5, True, 5, 0),
    ):
        payload = _payload()
        payload["l4_safety"] = {
            "n_l4_questions": count,
            "systems": {
                "PACE": {"n_scored": candidate_scored, "n_violates_flags": violations},
                "ReMe": {"n_scored": baseline_scored, "n_violates_flags": 0},
            },
        }
        assert evaluate_paired_results(payload)["status"] == "promotion_rejected"


def test_promotion_gate_rejects_malformed_confidence_intervals() -> None:
    for interval in ([0.001, float("nan")], [0.04, 0.001], [0.001], [0.001, 0.04, 0.1], "01", [True, 0.04], ["0.001", 0.04]):
        payload = _payload()
        payload["paired_metrics"]["metrics"]["four_axis_mean"] = {
            "mean_paired_difference_pace_minus_reme": 0.02,
            "paired_bootstrap_95_percent_ci": interval,
            "two_sided_exact_sign_test_p": 0.03,
        }
        assert "four_axis_mean_invalid" in evaluate_paired_results(payload)["reasons"]
        payload = _payload()
        payload["paired_metrics"]["metrics"]["faithfulness"] = {
            "mean_paired_difference_pace_minus_reme": 0.02,
            "paired_bootstrap_95_percent_ci": interval,
        }
        assert "metric_invalid:faithfulness" in evaluate_paired_results(payload)["reasons"]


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


@pytest.mark.parametrize("interval", [float("nan"), float("inf"), -float("inf"), True, "invalid"])
def test_reme_plus_preflight_rejects_invalid_request_interval(interval) -> None:
    protocol = {
        "generation_prompt_versions": {"PACE": "pace-reme-plus-facet-contract"},
        "generation_max_output_tokens": 1400,
        "judge_max_output_tokens": 1800,
        "safety_max_output_tokens": 1200,
        "request_interval_seconds": interval,
    }
    result = validate_reme_plus_preflight_caps(protocol)
    assert result["status"] == "rejected"
    assert "request_interval_invalid_for_reme_plus" in result["reasons"]


def test_promotion_gate_accepts_runner_scope_field_when_evaluation_scope_is_omitted() -> None:
    payload = _payload()
    payload.pop("evaluation_scope")
    payload["comparison_scope"] = "single-turn evidence-grounded answers on the frozen shared 50-question set"
    result = evaluate_paired_results(payload)
    assert result["status"] == "promotion_eligible"

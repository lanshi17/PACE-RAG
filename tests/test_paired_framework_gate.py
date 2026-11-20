from __future__ import annotations

import pytest

from benchmark.pace_research.paired_framework_gate import PairingGateError, validate_paired_protocol


def _spec() -> dict[str, object]:
    return {
        "dataset_sha256": "dataset",
        "question_ids_sha256": "questions",
        "generation_model": "gpt-6-luna:stable",
        "judge_model": "gpt-6-luna:stable",
        "generation_prompt_version": "pace-v2",
        "generation_prompt_versions": {"PACE": "pace-v2", "ReMe": "pace-v2"},
        "generation_prompt_versions": {"PACE": "pace-v2", "ReMe": "pace-v2"},
        "generation_prompt_versions": {"PACE": "pace-v2", "ReMe": "pace-v2"},
        "judge_mode": "required",
        "judge_reasoning_effort": "low",
        "token_budget": 8192,
        "tokenizer": "o200k_base",
        "provider": "openai",
        "route": "https://example.invalid/v1",
        "pricing_sha256": "prices",
        "context_renderer_version": "common-evidence-v1",
        "generation_max_output_tokens": 1400,
        "judge_max_output_tokens": 1200,
        "safety_max_output_tokens": 600,
        "request_timeout_seconds": 180,
        "generation_system_prompt_sha256": "gen-system",
        "generation_system_prompt_sha256_by_system": {"PACE": "gen-system", "ReMe": "gen-system"},
        "generation_system_prompt_sha256_by_system": {"PACE": "gen-system", "ReMe": "gen-system"},
        "generation_system_prompt_sha256_by_system": {"PACE": "gen-system", "ReMe": "gen-system"},
        "judge_system_prompt_sha256": "judge-system",
        "safety_system_prompt_sha256": "safety-system",
    }


def test_matching_protocol_is_accepted() -> None:
    result = validate_paired_protocol(_spec(), _spec())
    assert result["status"] == "paired_protocol_valid"


def test_missing_reme_binding_is_rejected_before_generation() -> None:
    reme = _spec()
    reme["route"] = None

    with pytest.raises(PairingGateError, match="missing"):
        validate_paired_protocol(_spec(), reme)


def test_condition_mismatch_is_rejected() -> None:
    reme = _spec()
    reme["token_budget"] = 4096

    with pytest.raises(PairingGateError, match="mismatches"):
        validate_paired_protocol(_spec(), reme)


def test_context_renderer_mismatch_is_rejected() -> None:
    reme = _spec()
    reme["context_renderer_version"] = "reme-native"

    with pytest.raises(PairingGateError, match="mismatches"):
        validate_paired_protocol(_spec(), reme)


def test_arm_specific_prompt_profile_is_explicit_and_must_match_in_pair_protocol() -> None:
    pace = _spec()
    reme = _spec()
    pace["generation_prompt_version"] = "arm-specific"
    reme["generation_prompt_version"] = "arm-specific"
    pace["generation_prompt_versions"] = {"PACE": "pace-v4-evidence-linked-completeness", "ReMe": "pace-v2"}
    reme["generation_prompt_versions"] = dict(pace["generation_prompt_versions"])
    pace["generation_system_prompt_sha256_by_system"] = {"PACE": "v4-hash", "ReMe": "v2-hash"}
    reme["generation_system_prompt_sha256_by_system"] = dict(pace["generation_system_prompt_sha256_by_system"])
    pace["generation_system_prompt_sha256"] = "arm-map-hash"
    reme["generation_system_prompt_sha256"] = "arm-map-hash"

    assert validate_paired_protocol(pace, reme)["status"] == "paired_protocol_valid"

    reme["generation_prompt_versions"] = {"PACE": "pace-v2", "ReMe": "pace-v2"}
    with pytest.raises(PairingGateError, match="generation_prompt_versions"):
        validate_paired_protocol(pace, reme)

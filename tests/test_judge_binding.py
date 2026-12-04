from __future__ import annotations

from benchmark.pace_research.judge_binding import (
    JUDGE_INPUT_BINDING_SCHEMA,
    build_judge_input_binding,
    recompute_binding_digest,
)


def test_binding_digest_is_recomputable_from_descriptor_only() -> None:
    result = build_judge_input_binding(
        question="问题：NT 的适用范围？",
        answer="证据给出 CRL 45–84 mm。",
        context="[E1] CRL 45–84 mm。",
        context_renderer_version="common-evidence-v1",
    )
    binding = result["binding"]
    assert binding["schema_version"] == JUDGE_INPUT_BINDING_SCHEMA
    assert result["judge_input_binding_sha256"] == recompute_binding_digest(binding)
    assert len(result["judge_input_sha256"]) == 64
    assert binding["question_utf8_bytes"] > len("问题：NT 的适用范围？")
    assert binding["context_utf8_bytes"] > 0
    assert binding["judge_system_prompt_utf8_bytes"] >= 0
    assert binding["judge_user_prompt_utf8_bytes"] > 0
    assert len(binding["judge_messages_sha256"]) == 64


def test_binding_separates_payload_digest_from_recomputable_descriptor() -> None:
    first = build_judge_input_binding(
        question="同一问题", answer="答案 A", context="证据 A", context_renderer_version="common-evidence-v1"
    )
    second = build_judge_input_binding(
        question="同一问题", answer="答案 A", context="证据 B", context_renderer_version="common-evidence-v1"
    )
    assert first["judge_input_sha256"] != second["judge_input_sha256"]
    assert first["judge_input_binding_sha256"] != second["judge_input_binding_sha256"]
    assert first["binding"]["context_sha256"] != second["binding"]["context_sha256"]


def test_descriptor_tampering_changes_recomputed_digest() -> None:
    result = build_judge_input_binding(
        question="Q", answer="A", context="C", context_renderer_version="common-evidence-v1"
    )
    tampered = dict(result["binding"])
    tampered["answer_utf8_bytes"] += 1
    assert recompute_binding_digest(tampered) != result["judge_input_binding_sha256"]


def test_actual_prompt_hashes_are_part_of_binding() -> None:
    first = build_judge_input_binding(
        question="Q", answer="A", context="C", context_renderer_version="common-evidence-v1",
        system_prompt="judge protocol v1", user_prompt='{"question":"Q"}',
    )
    second = build_judge_input_binding(
        question="Q", answer="A", context="C", context_renderer_version="common-evidence-v1",
        system_prompt="judge protocol v2", user_prompt='{"question":"Q"}',
    )
    assert first["binding"]["judge_system_prompt_sha256"] != second["binding"]["judge_system_prompt_sha256"]
    assert first["judge_input_binding_sha256"] != second["judge_input_binding_sha256"]


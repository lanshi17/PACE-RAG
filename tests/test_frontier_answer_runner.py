import pytest

from benchmark.pace_research.frontier_answer_runner import (
    _canonical_sha,
    _reuse_result,
    _successful_response,
    validate_preflight,
)


def test_preflight_rejects_mutated_message() -> None:
    contexts = [{"text": "source"}]
    row = {"question_id": "q", "system_prompt": "system", "user_prompt": "user", "contexts": contexts, "context_sha256": _canonical_sha(contexts), "messages_sha256": _canonical_sha({"system": "system", "user": "user"}), "selection_budget": {"within_budget": True}}
    payload = {"status": "ready_no_requests", "external_requests": 0, "question_count": 1, "rows": [row]}
    validate_preflight(payload)
    row["user_prompt"] = "mutated"
    with pytest.raises(ValueError, match="message hash mismatch"):
        validate_preflight(payload)


def test_exact_message_match_reuses_answer_without_claiming_a_new_request() -> None:
    source = {
        "question_id": "q::baseline",
        "messages_sha256": "message-hash",
        "context_sha256": "context-hash",
        "text": "answer",
        "finish_reason": "completed",
        "response_model": "gpt-6-luna",
        "status": "response_received",
    }
    target = {
        "question_id": "q::head_only",
        "case_id": "q",
        "arm": "head_only",
        "messages_sha256": "message-hash",
        "context_sha256": "target-context-hash",
    }

    reused = _reuse_result(target, source, attempt=1)

    assert _successful_response(reused)
    assert reused["status"] == "reused_identical_messages"
    assert reused["text"] == source["text"]
    assert reused["reused_from_question_id"] == source["question_id"]
    assert reused["context_sha256"] == target["context_sha256"]
    assert reused["reused_from_context_sha256"] == source["context_sha256"]
    assert "request_id" not in reused


def test_reuse_rejects_different_frozen_message_hash() -> None:
    with pytest.raises(ValueError, match="different frozen messages"):
        _reuse_result(
            {"question_id": "q2", "messages_sha256": "other", "context_sha256": "context"},
            {"question_id": "q1", "messages_sha256": "message", "context_sha256": "context", "text": "answer"},
            attempt=1,
        )

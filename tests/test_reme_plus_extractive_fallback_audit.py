from __future__ import annotations

from benchmark.pace_research.reme_plus_extractive_fallback_audit import audit


def test_extractive_fallback_audit_is_zero_request_and_strictly_publishable() -> None:
    result = audit()

    assert result["external_requests"] == 0
    assert result["question_count"] == 50
    assert result["accepted_count"] == 50
    assert result["failed_count"] == 0
    assert result["config"]["sentences_per_facet"] == 16
    assert result["max_answer_chars"] <= 12000

from __future__ import annotations

from benchmark.pace_research.reme_plus_fallback_paired_audit import audit


def test_reme_plus_fallback_matches_native_reme_without_requests() -> None:
    result = audit()
    summary = result["summary"]

    assert summary["question_count"] == 50
    assert summary["external_requests"] == 0
    assert summary["plus_strict_accepted"] == 50
    assert summary["reme_strict_accepted"] == 50
    assert summary["aggregate_claim_delta_plus_minus_reme"] == 0.0
    assert summary["negative_questions"] == 0

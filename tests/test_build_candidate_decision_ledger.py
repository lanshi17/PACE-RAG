from __future__ import annotations

from benchmark.pace_research.build_candidate_decision_ledger import build


def test_candidate_decision_ledger_does_not_claim_superiority():
    result = build()

    assert result["status"] == "completed_offline"
    assert result["external_requests"] == 0
    assert result["superiority_claim"] is False
    assert result["current_default"] == "pace-v4-evidence-linked-completeness"
    assert len(result["candidates"]) == 6
    assert all("promotion_decision" in candidate for candidate in result["candidates"])

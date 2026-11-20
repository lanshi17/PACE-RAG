from __future__ import annotations

from benchmark.pace_research.dataset_source_inventory_audit import audit


def test_dataset_source_inventory_audit_reports_missing_unverified_guidelines():
    result = audit()

    assert result["status"] == "completed_offline_source_inventory_only"
    assert result["external_requests"] == 0
    assert result["dataset_question_count"] == 62
    assert result["frozen_inventory_source_count"] == 29
    assert result["gold_source_missing_question_count"] == 5
    assert {row["question_id"] for row in result["gold_source_missing_rows"]} == {
        "PU-L3-PRE007", "PU-L3-PRE008", "PU-L3-PRE009", "PU-L3-PRE010", "PU-L3-PRE012"
    }

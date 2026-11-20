from __future__ import annotations

from benchmark.pace_research.build_evaluation_eligibility import build


def test_evaluation_eligibility_excludes_missing_primary_sources():
    result = build()

    assert result["status"] == "completed_offline_provenance_gate"
    assert result["external_requests"] == 0
    assert result["dataset_question_count"] == 62
    assert result["eligible_question_count"] == 57
    assert result["excluded_question_count"] == 5
    assert set(result["excluded_question_ids"]) == {
        "PU-L3-PRE007", "PU-L3-PRE008", "PU-L3-PRE009", "PU-L3-PRE010", "PU-L3-PRE012"
    }

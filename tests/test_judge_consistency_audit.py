import pytest

from benchmark.pace_research.judge_consistency_audit import audit_rows


def row(qid, system, verdict, completeness, status="scored"):
    return {"question_id": qid, "system": system, "status": status,
            "score": {"scores": {"completeness": completeness}, "rationale": "reason",
                      "claim_assessments": [{"must_have_index": 1, "verdict": verdict}]}}


def test_flags_only_complete_pairs_with_matching_verdicts_and_large_score_gap():
    rows = [row("Q1", "PACE", "not_expressed", .5), row("Q1", "ReMe", "not_expressed", 1),
            row("Q2", "PACE", "not_expressed", .5), row("Q2", "ReMe", "expressed_supported", 1),
            row("Q3", "PACE", "not_expressed", .5, "judge_contract_error"), row("Q3", "ReMe", "not_expressed", 1)]
    result = audit_rows(rows)
    assert result["n_complete_pairs"] == 2
    assert [flag["question_id"] for flag in result["flags"]] == ["Q1"]
    assert result["flags"][0]["difference"] == -.5


def test_rejects_duplicate_rows_and_invalid_threshold():
    x = row("Q1", "PACE", "not_expressed", .5)
    with pytest.raises(ValueError, match="duplicate"):
        audit_rows([x, x])
    with pytest.raises(ValueError, match="min_gap"):
        audit_rows([], min_gap=-.1)

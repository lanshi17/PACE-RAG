from prenatal_rag.postcheck.claim_guard import (
    audit_answer_claim_binding,
    audit_indexed_answer_claim_binding,
    extract_citations,
    split_claims,
)
from benchmark.pace_research.claim_guard_audit import audit
from benchmark.pace_research.claim_guard_polarity_challenge import run_challenge


def test_numeric_binding_requires_whole_values_and_compatible_units() -> None:
    cases = [
        ("阈值为 5 mm [E1]。", "threshold 15 mm", False),
        ("阈值为 1 mm [E1]。", "threshold 11 mm", False),
        ("阈值为 10 mm [E1]。", "threshold 10 cm", False),
        ("阈值为 <10 mm [E1]。", "threshold >10 mm", False),
        ("阈值为 15 毫米 [E1]。", "threshold 15 mm", True),
        ("The value is 9. [E1]", "The value is 2.", False),
        ("The value is 9.5. [E1]", "The value is 2.", False),
        ("The value is -5 mm [E1].", "The value is 5 mm.", False),
        ("The value is -5 mm [E1].", "The value is -5 mm.", True),
        ("1. The value is 5 mm [E1].", "The value is 5 mm.", True),
        ("距离≤15 mm [E1]。", "the distance is≤ 15 mm on scan", True),
        ("距离<15 mm [E1]。", "the distance is≤ 15 mm on scan", False),
    ]
    for answer, source, expected in cases:
        report = audit_answer_claim_binding(answer, [{"text": source}])
        assert report["safe_to_publish"] is expected, (answer, source, report)


def test_claim_guard_binds_citations_and_numbers_to_context() -> None:
    assert extract_citations("范围为 45 mm [E1][E2]") == (1, 2)
    assert split_claims("结论：\n范围为 45 mm [E1]。") == ("范围为 45 mm [E1]。",)
    report = audit_answer_claim_binding(
        "范围为 45 mm [E1]。另一个阈值是 84 mm [E2]。",
        [{"text": "The range is 45 mm."}, {"text": "The range is 84 mm."}],
    )
    assert report["status"] == "pass"
    assert report["summary"]["n_numeric_or_boundary_gaps"] == 0


def test_indexed_claim_guard_uses_pace_indices_and_legacy_guard_uses_render_order() -> None:
    package = [{"index": 7, "text": "The threshold is 6 mm."}]

    indexed = audit_indexed_answer_claim_binding("The threshold is 6 mm [E7].", package)
    rendered = audit_answer_claim_binding("The threshold is 6 mm [E1].", package)
    wrong_index = audit_indexed_answer_claim_binding(
        "The threshold is 6 mm [E1].", package
    )

    assert indexed["safe_to_publish"] is True
    assert rendered["safe_to_publish"] is True
    assert wrong_index["claims"][0]["unavailable_citations"] == [1]


def test_claim_guard_accepts_compound_and_full_width_citations() -> None:
    assert extract_citations("事实 [E1,E2]，补充【E3】。") == (1, 2, 3)
    assert extract_citations("事实 [E1,999]，补充【E2，3】。") == (1, 999, 2, 3)
    report = audit_answer_claim_binding("事实 [E1,999]。", [{"text": "事实"}])
    assert not report["safe_to_publish"]
    assert report["claims"][0]["unavailable_citations"] == [999]


def test_claim_guard_flags_uncited_and_wrong_numeric_claims() -> None:
    report = audit_answer_claim_binding(
        "范围为 45 mm。\n\n错误阈值为 90 mm [E1]。",
        [{"text": "The range is 45 mm."}],
    )
    assert report["safe_to_publish"] is False
    assert report["summary"]["n_uncited_claims"] == 1
    assert report["summary"]["n_numeric_or_boundary_gaps"] == 1


def test_framing_prefix_does_not_hide_substantive_numeric_claim() -> None:
    report = audit_answer_claim_binding(
        "问题：阈值为 90 mm [E1]。", [{"text": "The threshold is 5 mm."}]
    )
    assert not report["safe_to_publish"]
    assert report["claims"][0]["missing_numbers"] == ["90mm"]


def test_claim_guard_audit_is_posthoc_only(tmp_path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    (run / "cases.jsonl").write_text(
        '{"question_id":"Q1","systems":{"PACE":[{"source_id":"s","text":"45 mm"}],"ReMe":[{"source_id":"s","text":"45 mm"}]}}\n'
    )
    (run / "paired-results.json").write_text(
        '{"results":[{"question_id":"Q1","PACE":{"answer":"45 mm [E1]"},"ReMe":{"answer":"45 mm [E1]"}}]}\n'
    )
    result = audit(run)
    assert result["status"] == "completed_no_model_requests"
    assert result["summary"]["PACE"]["numeric_or_boundary_gaps"] == 0


def test_claim_guard_normalizes_units_and_gestational_day_spelling() -> None:
    report = audit_answer_claim_binding(
        "CRL为45毫米至84毫米，适用于11周加零天至14周加零天 [E1]。",
        [{"text": "CRL between 45 and 84 mm at 11 + 0 to 14 + 0 weeks."}],
    )
    assert report["summary"]["n_numeric_or_boundary_gaps"] == 0


def test_explicit_polarity_reversal_with_same_action_and_value_fails_closed() -> None:
    result = run_challenge()
    assert result["status"] == "passed_local_offline"
    assert result["summary"] == {
        "n_cases": 31,
        "n_polarity_challenges": 16,
        "n_polarity_challenges_flagged": 16,
        "n_control_cases": 15,
        "n_control_false_positives": 0,
        "all_expected_outcomes": True,
    }

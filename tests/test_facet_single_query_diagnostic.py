from benchmark.pace_research.facet_single_query_diagnostic import build_report


def test_paired_diagnostic_keeps_tradeoffs_and_promotion_closed():
    report = build_report()
    assert report["questions"] == 50
    assert report["source_recall_wins_ties_losses"] == [2, 47, 1]
    assert {row["question_id"] for row in report["changed_source_recall"]} == {
        "PU-L1-002", "PU-L2-017", "PU-L1-011"
    }
    assert report["promotion_allowed"] is False

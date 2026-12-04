from benchmark.pace_research.corrected_frontier import build_report


def test_correction_withdraws_cross_framework_claim():
    report = build_report()
    assert report["default_depth_source_recall"] == 0.94
    assert report["cross_framework_superiority_supported"] is False
    assert report["production_ready"] is False
    assert report["retained_policy"] == {"rrf_k": 60, "candidate_limit": 8, "mandatory_reme": True}

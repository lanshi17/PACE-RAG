from benchmark.pace_research.experiment_frontier_registry_v3 import build_registry


def test_registry_v3_records_limited_rrf_channel_advantage():
    registry = build_registry()
    assert registry["artifact"] == "pace-experiment-frontier-registry-v3"
    comparison = registry["retrieval_channel_comparison"]
    assert comparison["question_count"] == 50
    assert comparison["selected_claim_overlap"]["rrf"] > comparison["selected_claim_overlap"]["vector"]
    assert comparison["rrf_vs_vector_claim_overlap_ci"][0] > 0
    assert comparison["rrf_vs_bm25_claim_overlap_ci"][0] < 0 < comparison["rrf_vs_bm25_claim_overlap_ci"][1]
    assert comparison["rrf_vs_best_single_claim_overlap_ci"][1] < 0
    assert registry["current"]["production_ready"] is False

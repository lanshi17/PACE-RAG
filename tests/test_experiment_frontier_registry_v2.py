from benchmark.pace_research.experiment_frontier_registry_v2 import build_registry


def test_current_registry_retains_policy_and_rejects_variants():
    result = build_registry()
    assert result["status"] == "completed_local_offline_registry"
    assert result["retained_policy"] == {
        "rrf_k": 60,
        "candidate_limit": 8,
        "mandatory_reme": True,
        "reason": "depth 8 is retained; no candidate variant passed stable proxy gates",
    }
    assert result["current"]["production_ready"] is False
    assert all(not v["promotion_allowed"] for v in result["rejected_variants"]["facet_endpoint_reserve"].values())
    assert result["holdout"]["independent_candidate_available"] is False
    assert result["retrieval_implementation"]["status"] == "verified_local_offline"
    assert set(result["retrieval_implementation"]["files"]) == {
        "bm25", "bridge", "search", "pipeline", "rrf", "regression_tests", "bridge_tests", "service_facet_replay_runner", "reme_inprocess_client", "http_service"
    }

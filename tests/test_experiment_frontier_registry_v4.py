from benchmark.pace_research.experiment_frontier_registry_v4 import build_registry


def test_registry_v4_binds_latest_ledger():
    result = build_registry()
    assert result["artifact"] == "pace-experiment-frontier-registry-v4"
    assert result["current"]["index"]["path"].endswith("pace-current-experiment-index-v145.json")
    assert result["current"]["audit"]["path"].endswith("pace-current-experiment-audit-v135.json")
    assert result["current"]["production_ready"] is False
    assert result["retrieval_channel_comparison"]["question_count"] == 50

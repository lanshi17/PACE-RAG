from benchmark.pace_research.experiment_frontier_registry_v5 import build_registry


def test_registry_v5_removes_current_ledger_lag():
    result = build_registry()
    assert result["artifact"] == "pace-experiment-frontier-registry-v5"
    assert result["current"]["index"]["path"].endswith("pace-current-experiment-index-v146.json")
    assert result["current"]["audit"]["path"].endswith("pace-current-experiment-audit-v136.json")
    assert result["current"]["production_ready"] is False
    assert result["retrieval_channel_comparison"]["question_count"] == 50

from benchmark.pace_research.experiment_frontier_registry_v6 import build_registry


def test_registry_v6_binds_v147_without_cycle():
    result = build_registry()
    assert result["artifact"] == "pace-experiment-frontier-registry-v6"
    assert result["current"]["index"]["path"].endswith("pace-current-experiment-index-v147.json")
    assert result["current"]["audit"]["path"].endswith("pace-current-experiment-audit-v137.json")
    assert result["current"]["production_ready"] is False

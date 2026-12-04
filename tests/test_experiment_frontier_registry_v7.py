from benchmark.pace_research.experiment_frontier_registry_v7 import build_registry


def test_registry_v7_binds_v148_without_cycle():
    result = build_registry()
    assert result["artifact"] == "pace-experiment-frontier-registry-v7"
    assert result["current"]["index"]["path"].endswith("pace-current-experiment-index-v148.json")
    assert result["current"]["audit"]["path"].endswith("pace-current-experiment-audit-v138.json")
    assert result["current"]["production_ready"] is False

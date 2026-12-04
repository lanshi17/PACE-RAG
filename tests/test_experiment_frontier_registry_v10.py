from benchmark.pace_research.experiment_frontier_registry_v10 import build_registry


def test_registry_v10_binds_v151_after_bridge_fail_fast_change():
    result = build_registry()
    assert result["artifact"] == "pace-experiment-frontier-registry-v10"
    assert result["current"]["index"]["path"].endswith("pace-current-experiment-index-v151.json")
    assert result["current"]["audit"]["path"].endswith("pace-current-experiment-audit-v141.json")
    assert result["current"]["production_ready"] is False

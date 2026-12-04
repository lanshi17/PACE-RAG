from benchmark.pace_research.experiment_frontier_registry_v8 import build_registry


def test_registry_v8_binds_v149_and_readiness_v4():
    result = build_registry()
    assert result["artifact"] == "pace-experiment-frontier-registry-v8"
    assert result["current"]["index"]["path"].endswith("pace-current-experiment-index-v149.json")
    assert result["current"]["audit"]["path"].endswith("pace-current-experiment-audit-v137.json")
    assert result["provenance"]["readiness"]["path"].endswith("pace-experiment-readiness-summary-v4.json")
    assert result["current"]["production_ready"] is False

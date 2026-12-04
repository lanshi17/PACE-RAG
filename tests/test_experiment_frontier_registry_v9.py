from benchmark.pace_research.experiment_frontier_registry_v9 import build_registry


def test_registry_v9_binds_v150_and_latest_readiness():
    result = build_registry()
    assert result["artifact"] == "pace-experiment-frontier-registry-v9"
    assert result["current"]["index"]["path"].endswith("pace-current-experiment-index-v150.json")
    assert result["current"]["audit"]["path"].endswith("pace-current-experiment-audit-v140.json")
    assert result["provenance"]["readiness"]["path"].endswith("pace-experiment-readiness-summary-v4.json")
    assert result["current"]["production_ready"] is False

from benchmark.pace_research.frontier_holdout import THRESHOLD


def test_holdout_threshold_is_fixed_from_development_sweep() -> None:
    assert THRESHOLD == 0.15

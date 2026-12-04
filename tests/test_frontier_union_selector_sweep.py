from benchmark.pace_research.frontier_union_selector_sweep import LIMITS


def test_union_sweep_has_fixed_candidate_limits() -> None:
    assert LIMITS == (8, 12, 16)

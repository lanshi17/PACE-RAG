from __future__ import annotations

import pytest

from benchmark.pace_research.rrf_depth_sweep import run_sweep


@pytest.mark.parametrize("depths", [(), (0,), (-1, 8)])
def test_run_sweep_rejects_empty_or_nonpositive_depths(
    depths: tuple[int, ...],
) -> None:
    with pytest.raises(ValueError, match="non-empty sequence of positive integers"):
        run_sweep(depths=depths, out_path=None)

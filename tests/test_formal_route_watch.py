from __future__ import annotations

import pytest

from benchmark.pace_research.formal_route_watch import (
    MIN_WATCH_INTERVAL_SECONDS,
    _next_backoff_interval,
)


def test_route_watch_backoff_is_slow_and_bounded() -> None:
    assert _next_backoff_interval(MIN_WATCH_INTERVAL_SECONDS, 7200) == 3600
    assert _next_backoff_interval(6000, 7200) == 7200


def test_route_watch_backoff_rejects_invalid_intervals() -> None:
    with pytest.raises(ValueError):
        _next_backoff_interval(0, 7200)

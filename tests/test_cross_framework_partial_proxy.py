from __future__ import annotations

import pytest

from benchmark.pace_research.cross_framework_partial_proxy import build_report


def test_incomparable_cross_framework_report_cannot_be_regenerated() -> None:
    with pytest.raises(ValueError, match="candidate_limit=16"):
        build_report()

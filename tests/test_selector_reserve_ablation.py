from __future__ import annotations

import pytest

from benchmark.pace_research.selector_reserve_ablation import (
    _promote_reserve,
    _reserve_candidate_ids,
)


def test_promote_reserve_moves_existing_anchor_to_budget_protected_slot() -> None:
    assert _promote_reserve([1, 2, 3, 4, 5, 6, 7], 7, 5) == [1, 2, 3, 4, 5, 7, 6]


def test_promote_reserve_rejects_anchor_outside_frozen_pool() -> None:
    with pytest.raises(ValueError, match="absent from the frozen candidate pool"):
        _promote_reserve([1, 2, 3], 9, 1)


def test_candidate_pool_matches_query_fusion_and_gold_blind_reserves() -> None:
    candidate_ids, reserve_ids = _reserve_candidate_ids(
        [[1, 2, 3, 4], [2, 3, 5, 6]], limit=3
    )

    assert candidate_ids[:3] == [2, 3, 1]
    assert len(candidate_ids) == len(set(candidate_ids))
    assert set(reserve_ids).issubset(candidate_ids)

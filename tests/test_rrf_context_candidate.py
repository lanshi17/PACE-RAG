from __future__ import annotations

import pytest

from benchmark.pace_research.rrf_context_candidate import (
    build_candidate,
    fuse_anchor_rankings,
)


def test_fuse_anchor_rankings_uses_both_channels_and_is_deterministic() -> None:
    expected = [2, 1, 3]

    assert fuse_anchor_rankings([1, 2], [2, 3], k=3) == expected
    assert fuse_anchor_rankings([1, 2], [2, 3], k=3) == expected


@pytest.mark.parametrize(
    ("bm25_ranking", "vector_ranking"),
    [([1, 2], None), (None, [2, 3])],
)
def test_fuse_anchor_rankings_rejects_an_unavailable_channel(
    bm25_ranking: list[int] | None,
    vector_ranking: list[int] | None,
) -> None:
    with pytest.raises(ValueError, match="both BM25 and vector"):
        fuse_anchor_rankings(bm25_ranking, vector_ranking)


@pytest.mark.parametrize("invalid_k", [0, -1])
def test_fuse_anchor_rankings_rejects_invalid_limits(invalid_k: int) -> None:
    with pytest.raises(ValueError, match="must be positive"):
        fuse_anchor_rankings([1], [2], k=invalid_k)


def test_fuse_anchor_rankings_rejects_invalid_rrf_constant() -> None:
    with pytest.raises(ValueError, match="RRF constant must be positive"):
        fuse_anchor_rankings([1], [2], rrf_k=0)


def test_build_candidate_rejects_nonpositive_retrieval_depth() -> None:
    with pytest.raises(ValueError, match="retrieval_k must be positive"):
        build_candidate(retrieval_k=0, out_path=None)

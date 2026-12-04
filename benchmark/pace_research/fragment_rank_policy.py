"""Explicit offline policies for ordering already-fused fragment candidates.

The caller provides candidates in the service's fused order. This module does
not run retrieval, alter RRF, or change the production selector. Policies are
experimental and match the previously frozen rank-ablation calculations.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Literal

from prenatal_rag.evidence.joint_selection import JointCandidate

FragmentPolicy = Literal['baseline', 'rank_only', 'rank_plus_relevance']


def apply_fragment_policy(
    candidates: Sequence[JointCandidate], *, policy: FragmentPolicy,
) -> list[JointCandidate]:
    """Return candidates for a selector without modifying caller-owned objects."""
    if policy not in ('baseline', 'rank_only', 'rank_plus_relevance'):
        raise ValueError(f'unknown fragment policy: {policy!r}')
    if len({candidate.id for candidate in candidates}) != len(candidates):
        raise ValueError('fragment candidate IDs must be unique')
    if policy == 'baseline':
        return list(candidates)
    count = len(candidates)
    return [
        replace(
            candidate,
            retrieval_rank=index + 1,
            relevance=(round((count - index) / count, 9)
                       if policy == 'rank_plus_relevance' else candidate.relevance),
        )
        for index, candidate in enumerate(candidates)
    ]

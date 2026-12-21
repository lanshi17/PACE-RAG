"""Frozen strong simple baseline S for the prenatal confirmatory protocol.

S is deliberately simpler than PACE Full's joint role/comparison/version
selection.  It gets the same fused candidate pool, the same token accounting,
and the same metadata access, then applies only:

1. three-valued applicability filtering (drop explicit ``Inapplicable``);
2. verified direct-support version/retraction exclusion;
3. per-source deduplication (default cap = 2);
4. deterministic top-k packing in retrieval-rank order under the token budget.

It never uses role coverage, comparison coverage, or PACE's objective bonuses.
Missing metadata (``Unknown`` / relation not known) is kept, matching the
fail-safe metadata policy.  This module is gold-blind and performs no model or
network calls.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.joint_selection import JointCandidate, candidate_token_cost

__all__ = ["S_CONFIG", "SSelection", "select_strong_simple"]

S_CONFIG = {
    "version": "pace-strong-s-v1",
    "k": 16,
    "token_budget": 8192,
    "max_per_source": 2,
    "ranking": "retrieval_rank",
    "exclude_inapplicable": True,
    "exclude_version_blocked": True,
    "use_roles": False,
    "use_comparison": False,
    "mmr": False,
    "mandatory_reme": False,
}


@dataclass(frozen=True)
class SSelection:
    kept: tuple[JointCandidate, ...]
    dropped: tuple[dict[str, object], ...]
    used_tokens: int
    config: dict[str, object]


def select_strong_simple(
    candidates: Sequence[JointCandidate],
    *,
    k: int = 16,
    token_budget: int = 8192,
    max_per_source: int = 2,
    cost_of: Callable[[JointCandidate], int] | None = None,
) -> SSelection:
    """Select S context deterministically from already fused candidates.

    Candidate order is ``(retrieval_rank, input_position)``.  A candidate whose
    complete rendered cost does not fit is skipped and later candidates are
    still considered, matching the shared packing budget.  ``max_per_source=0``
    disables source deduplication.
    """
    if k <= 0:
        raise ValueError(f"k must be positive, got {k}")
    if token_budget <= 0:
        raise ValueError(f"token_budget must be positive, got {token_budget}")
    if max_per_source < 0:
        raise ValueError(f"max_per_source must be non-negative, got {max_per_source}")
    cost = cost_of or candidate_token_cost
    ordered = sorted(enumerate(candidates), key=lambda pair: (pair[1].retrieval_rank, pair[0]))

    kept: list[JointCandidate] = []
    dropped: list[dict[str, object]] = []
    source_counts: dict[str, int] = {}
    used = 0
    for _, candidate in ordered:
        reason: str | None = None
        if candidate.verdict is Applicability.INAPPLICABLE:
            reason = "inapplicable"
        elif candidate.version.direct_support_blocked:
            reason = "version_superseded_or_retracted"
        elif len(kept) >= k:
            reason = "over_k"
        elif max_per_source and source_counts.get(candidate.source_id, 0) >= max_per_source:
            reason = "source_cap"
        else:
            item_cost = cost(candidate)
            if item_cost < 0:
                raise ValueError(f"Token cost must be non-negative for candidate {candidate.id}")
            if used + item_cost > token_budget:
                reason = "token_budget"
            else:
                kept.append(candidate)
                source_counts[candidate.source_id] = source_counts.get(candidate.source_id, 0) + 1
                used += item_cost
        if reason is not None:
            dropped.append({
                "id": candidate.id,
                "source_id": candidate.source_id,
                "retrieval_rank": candidate.retrieval_rank,
                "reason": reason,
            })
    return SSelection(
        kept=tuple(kept),
        dropped=tuple(dropped),
        used_tokens=used,
        config={
            **S_CONFIG,
            "k": k,
            "token_budget": token_budget,
            "max_per_source": max_per_source,
        },
    )

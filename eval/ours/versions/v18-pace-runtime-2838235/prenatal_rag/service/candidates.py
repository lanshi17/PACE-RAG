"""Build ``JointCandidate`` records from truth-store chunks.

This module is the PACE-side equivalent of the benchmark's candidate builder:
it consumes only truth-store chunks, query conditions, and optional reviewed
metadata.  It never imports ``benchmark.*`` and never reads gold.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from prenatal_rag.conditions.filter import QueryConditions, classify
from prenatal_rag.conditions.schema import ChunkCondition
from prenatal_rag.evidence.anchor_quality import (
    REFERENCE_ONLY_POLICY_VERSION,
    is_reference_only_anchor,
)
from prenatal_rag.evidence.fragmentation import fragment_anchor
from prenatal_rag.evidence.joint_selection import (
    EvidenceVersion,
    JointCandidate,
    candidate_token_cost,
)
from prenatal_rag.evidence.metadata import MetadataIndex
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store.store import Chunk

RoleResolver = Callable[[str], frozenset[EvidenceRole]]


def _version_from_relation(relation: Mapping[str, Any] | None) -> EvidenceVersion:
    if not relation:
        return EvidenceVersion()
    scope = str(relation.get("scope") or "")
    target = str(relation.get("target_source_id") or "") or None
    return EvidenceVersion(
        source_superseded_by=target if scope == "whole_source" else None,
        clause_superseded_by=target if scope == "clause" else None,
        target_anchor_id=str(relation.get("target_anchor_id") or "") or None,
        relation_known=True,
        basis=str(relation.get("basis_text") or relation.get("relation_id") or ""),
    )


def build_joint_candidates(
    *,
    chunks: Sequence[Chunk],
    ranking: Sequence[int],
    conditions: QueryConditions,
    conditions_by_anchor: Mapping[int, Sequence[ChunkCondition]],
    metadata: MetadataIndex | None = None,
    source_roles: RoleResolver | None = None,
    facet_reserve_ids: frozenset[int] = frozenset(),
) -> list[JointCandidate]:
    """Convert ranked anchor IDs into joint-selection candidates.

    ``ranking`` is a sequence of ``anchor_id`` values.  Unknown IDs are
    ignored.  Roles come from reviewed metadata first; a caller may supply a
    deterministic development resolver as a fallback.  Missing role/version
    information stays ``unreviewed``/``unknown`` instead of being guessed.
    """
    by_id = {chunk.anchor_id: chunk for chunk in chunks}
    total = max(len(ranking), 1)
    out: list[JointCandidate] = []
    for rank, anchor_id in enumerate(ranking, start=1):
        chunk = by_id.get(int(anchor_id))
        if chunk is None or not chunk.text.strip():
            continue
        verdict = classify(
            list(conditions_by_anchor.get(chunk.anchor_id, ())), conditions
        )
        roles: frozenset[EvidenceRole] = frozenset()
        role_status = "unreviewed"
        version = EvidenceVersion()
        comparison_key: tuple[str, str] | None = None
        if metadata is not None:
            tagged, status = metadata.role_for(chunk.source_id, chunk.anchor_id)
            role_status = status
            if status == "reviewed_verified":
                try:
                    roles = frozenset(EvidenceRole(role) for role in tagged)
                except ValueError:
                    roles = frozenset()
            version = _version_from_relation(
                metadata.version_for(chunk.source_id, chunk.anchor_id)
            )
            comparison_key = metadata.comparison_for(chunk.source_id, chunk.anchor_id)
        if not roles and source_roles is not None:
            roles = frozenset(source_roles(chunk.source_id))
            role_status = "unreviewed_dev_rule"
        reference_only = is_reference_only_anchor(chunk.text)
        out.append(
            JointCandidate(
                id=str(chunk.anchor_id),
                text=chunk.text,
                source_id=chunk.source_id,
                retrieval_rank=rank,
                relevance=round((total - rank + 1) / total, 9),
                roles=roles,
                verdict=verdict,
                anchor_valid=True,
                version=version,
                comparison_group=comparison_key[0] if comparison_key else None,
                comparison_side=comparison_key[1] if comparison_key else None,
                metadata={
                    "role_status": role_status,
                    "anchor_id": int(chunk.anchor_id),
                    "reference_only": reference_only,
                    "reference_only_policy": REFERENCE_ONLY_POLICY_VERSION,
                    "facet_reserve": chunk.anchor_id in facet_reserve_ids,
                },
            )
        )
    return out


def fragment_long_candidates(
    candidates: Sequence[JointCandidate],
    *,
    chunks_by_id: Mapping[int, Chunk],
    threshold_tokens: int,
    max_fragment_tokens: int,
) -> list[JointCandidate]:
    """Split only oversized retrieved anchors into exact-offset candidates."""

    if threshold_tokens <= 0 or max_fragment_tokens <= 0:
        raise ValueError("fragment token limits must be positive")
    output: list[JointCandidate] = []
    for candidate in candidates:
        anchor_id = int(candidate.metadata.get("anchor_id", candidate.id))
        chunk = chunks_by_id.get(anchor_id)
        if chunk is None or candidate_token_cost(candidate) <= threshold_tokens:
            output.append(candidate)
            continue
        for fragment in fragment_anchor(chunk, max_tokens=max_fragment_tokens):
            metadata = dict(candidate.metadata)
            metadata.update(
                {
                    "anchor_id": anchor_id,
                    "fragment_id": fragment["fragment_id"],
                    "fragment_index": int(fragment["fragment_index"]),
                    "fragment_char_start": int(fragment["char_start"]),
                    "fragment_char_end": int(fragment["char_end"]),
                    # One anchor-level reserve must not be multiplied by the
                    # number of fragments produced from that anchor.
                    "facet_reserve": False,
                }
            )
            output.append(
                JointCandidate(
                    id=str(fragment["fragment_id"]),
                    text=str(fragment["text"]),
                    source_id=candidate.source_id,
                    retrieval_rank=candidate.retrieval_rank,
                    relevance=candidate.relevance,
                    roles=candidate.roles,
                    verdict=candidate.verdict,
                    anchor_valid=candidate.anchor_valid,
                    version=candidate.version,
                    comparison_group=candidate.comparison_group,
                    comparison_side=candidate.comparison_side,
                    metadata=metadata,
                )
            )
    return output


__all__ = ["RoleResolver", "build_joint_candidates", "fragment_long_candidates"]

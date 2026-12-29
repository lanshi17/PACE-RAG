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
from prenatal_rag.evidence.joint_selection import EvidenceVersion, JointCandidate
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
        verdict = classify(list(conditions_by_anchor.get(chunk.anchor_id, ())), conditions)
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
                    "reference_only": False,
                    "facet_reserve": chunk.anchor_id in facet_reserve_ids,
                },
            )
        )
    return out


__all__ = ["RoleResolver", "build_joint_candidates"]

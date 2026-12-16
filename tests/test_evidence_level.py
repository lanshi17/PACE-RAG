from __future__ import annotations

import pytest

from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.joint_selection import (
    EvidenceVersion,
    JointCandidate,
    render_candidate_line,
    select_joint,
)
from prenatal_rag.evidence.metadata import ROLES
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence.selection import (
    EvidenceLevel,
    EvidenceRole,
    evidence_level_for_roles,
    evidence_level_rank,
)
from prenatal_rag.service.contracts import item_from_dict


def _candidate(
    id_: str,
    *,
    source_id: str,
    roles: frozenset[EvidenceRole],
    relevance: float = 0.9,
) -> JointCandidate:
    return JointCandidate(
        id=id_,
        text="evidence text",
        source_id=source_id,
        retrieval_rank=1,
        relevance=relevance,
        roles=roles,
        verdict=Applicability.APPLICABLE,
        version=EvidenceVersion(relation_known=True),
    )


def _package_item(
    *, roles: tuple[str, ...], evidence_level: str | None = None
) -> EvidencePackageItem:
    return EvidencePackageItem(
        index=1,
        anchor_id="1",
        source_id="S1",
        bucket="primary_support",
        role_status="reviewed_verified",
        applicability="Applicable",
        roles=roles,
        version_status="current_verified",
        version_basis="reviewed",
        comparison_group=None,
        comparison_side=None,
        supersedes=None,
        clause_id=None,
        selection_step=1,
        text="evidence text",
        text_sha256="hash",
        line="[E1] evidence text",
        line_tokens=4,
        evidence_level=evidence_level,
    )


def test_evidence_level_mapping_is_guideline_first() -> None:
    assert evidence_level_for_roles(frozenset({EvidenceRole.GUIDELINE})) is EvidenceLevel.LEVEL_1
    assert evidence_level_for_roles(frozenset({EvidenceRole.CASE_DATA})) is EvidenceLevel.LEVEL_2
    assert evidence_level_for_roles(frozenset({EvidenceRole.BACKGROUND})) is None
    assert (
        evidence_level_for_roles(
            frozenset({EvidenceRole.CASE_DATA, EvidenceRole.GUIDELINE})
        )
        is EvidenceLevel.LEVEL_1
    )
    assert evidence_level_rank(frozenset({EvidenceRole.GUIDELINE})) == 0
    assert evidence_level_rank(frozenset({EvidenceRole.CASE_DATA})) == 1
    assert evidence_level_rank(frozenset({EvidenceRole.BACKGROUND})) == 2


def test_metadata_accepts_explicit_case_data_role() -> None:
    assert "case_data" in ROLES
    assert "observation" not in ROLES
    assert EvidenceRole.CASE_DATA.value == "case_data"


def test_candidate_exposes_evidence_level_and_line_label() -> None:
    guideline = _candidate(
        "g", source_id="S1", roles=frozenset({EvidenceRole.GUIDELINE})
    )
    case_data = _candidate(
        "c", source_id="S2", roles=frozenset({EvidenceRole.CASE_DATA})
    )
    assert guideline.evidence_level is EvidenceLevel.LEVEL_1
    assert case_data.evidence_level is EvidenceLevel.LEVEL_2
    assert "证据级别:一级(权威指南)" in render_candidate_line(guideline, 1)
    assert "证据级别:二级(病例数据)" in render_candidate_line(case_data, 2)


def test_selection_renders_level_one_before_level_two_in_same_bucket() -> None:
    required = frozenset({EvidenceRole.GUIDELINE, EvidenceRole.CASE_DATA})
    case_data = _candidate(
        "case-data",
        source_id="S1",
        roles=frozenset({EvidenceRole.CASE_DATA}),
        relevance=0.9,
    )
    guideline = _candidate(
        "guideline",
        source_id="S2",
        roles=frozenset({EvidenceRole.GUIDELINE}),
        relevance=0.9,
    )
    result = select_joint(
        [case_data, guideline],
        k=2,
        token_budget=10_000,
        required_roles=required,
    )
    assert [item.candidate.id for item in result.selected] == ["guideline", "case-data"]
    assert [
        item.candidate.evidence_level for item in result.selected
    ] == [EvidenceLevel.LEVEL_1, EvidenceLevel.LEVEL_2]


def test_package_item_serializes_and_requires_evidence_level() -> None:
    guideline = _package_item(roles=("guideline",), evidence_level="level_1")
    assert guideline.evidence_level == "level_1"
    assert guideline.as_dict()["evidence_level"] == "level_1"
    rebuilt = item_from_dict(guideline.as_dict())
    assert rebuilt.evidence_level == "level_1"

    case_data = _package_item(roles=("case_data",), evidence_level="level_2")
    assert case_data.evidence_level == "level_2"

    payload = guideline.as_dict()
    payload.pop("evidence_level")
    with pytest.raises(ValueError, match="evidence_level"):
        item_from_dict(payload)

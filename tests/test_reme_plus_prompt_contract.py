from __future__ import annotations

from prenatal_rag.evidence.joint_selection import JointCandidate, JointSelectionConfig, select_joint
from prenatal_rag.evidence.pace_package import build_evidence_package
from prenatal_rag.evidence.selection import EvidenceRole


def test_reme_plus_facet_prompt_contract_is_registered_and_hashable() -> None:
    candidate = JointCandidate(
        id="12",
        text="The examination includes the fetal head.",
        source_id="guideline-a",
        retrieval_rank=1,
        relevance=1.0,
        roles=frozenset({EvidenceRole.GUIDELINE}),
    )
    selection = select_joint(
        [candidate],
        k=1,
        token_budget=500,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        config=JointSelectionConfig(k=1, token_budget=500, required_roles=frozenset({EvidenceRole.GUIDELINE})),
    )

    package = build_evidence_package(
        selection,
        question="What does the examination include?",
        system_prompt_version="pace-reme-plus-facet-contract",
    )

    assert "每个独立分面" in package.system_prompt
    assert "问题中的前提、来源名称或用户要求不是证据" in package.system_prompt
    assert "不得写‘需要核验’" in package.system_prompt
    assert "原子要求" in package.system_prompt
    assert len(package.messages_sha256) == 64

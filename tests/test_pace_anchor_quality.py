from __future__ import annotations

from benchmark.pace_research.anchor_quality import is_reference_only_anchor
from benchmark.pace_research.pace_eval import build_candidates
from prenatal_rag.evidence.joint_selection import select_joint
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole


def _references() -> str:
    rows = [f"{i}. Author A, Author B. A useful paper title. Journal 202{i % 10}; 1: 1–2."
            for i in range(1, 25)]
    return "# Evidence 301\n358 ISUOG Guidelines\n" + "\n".join(rows)


def test_reference_only_policy_requires_bibliography_shape() -> None:
    assert is_reference_only_anchor(_references()) is True
    assert is_reference_only_anchor(
        "# Evidence 404\nISUOG Guidelines 135\nDuctus venosus flow should be assessed in a right paramedian plane.\n"
        "Reversal of the A-wave is associated with aneuploidy."
    ) is False
    assert is_reference_only_anchor(
        "# Evidence 16\nThe study found a higher detection rate.\nReferences\n"
        "1. Author A. Title. Journal 2020; 1: 1."
    ) is False


def test_reference_only_policy_does_not_demote_body_followed_by_references() -> None:
    text = (
        "# Evidence 999\n"
        "Guideline body: assess the fetal brain in the standard plane.\n"
        "This recommendation directly describes the examination.\n"
        + _references()
    )

    assert is_reference_only_anchor(text) is False


def test_reference_only_policy_is_opt_in_and_keeps_candidate_auditable() -> None:
    question = {"question": "What should be assessed?", "question_type": "workflow_decision"}
    text = _references()
    pool = [{"anchor_id": 1, "source_id": "ISUOG-guideline", "retrieval_rank": 1}]
    candidates = build_candidates(
        question,
        pool=pool,
        anchor_text={1: text},
        anchor_quality_policy="background_reference_only",
    )
    candidate = candidates[0]
    assert candidate.metadata["reference_only"] is True
    selection = select_joint(
        candidates,
        k=1,
        token_budget=20_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
    )
    assert selection.selected[0].bucket is EvidenceBucket.BACKGROUND


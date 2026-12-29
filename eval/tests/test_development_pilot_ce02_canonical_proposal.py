"""Tests for the non-mutating CE-02 canonical freeze proposal."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pace_rag_eval.development_pilot_ce02_canonical_proposal import build_proposal

IDS = ["R2-DEV-CE-02-01", "R2-DEV-CE-02-02", "R2-DEV-CE-02-03"]


def _fixture(tmp_path: Path, *, signoff_status: str = "approved_pending_canonical_dev_family_and_gold_freeze", approved: list[str] | None = None) -> tuple[Path, Path, Path]:
    candidates = {"records": [{"scenario_family_id": "R2-DEV-CE-02", "change_axis": "chart_instruction_concordance"}]}
    draft = {
        "family_id": "R2-DEV-CE-02",
        "task_id": "CE",
        "status": "draft_gold_rubric_compiled_pending_second_review_and_signoff",
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "questions": [
            {"draft_question_id": qid, "variant_type": v, "required_obligations": ["O1", "O2"], "candidate_evidence_ids": ["E-CALIPER"]}
            for qid, v in zip(IDS, ("base", "condition_change", "invariant_control"))
        ],
    }
    signoff = {
        "status": signoff_status,
        "signoff_decision": "approve_as_development_rewrite_gold",
        "approved_draft_question_ids": approved if approved is not None else IDS,
        "clinical_signoff_attested": signoff_status != "blocked",
        "uncertainty_reason": ["无"],
    }
    paths = []
    for name, payload in (("c.json", candidates), ("d.json", draft), ("s.json", signoff)):
        path = tmp_path / name
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        paths.append(path)
    return paths[0], paths[1], paths[2]


def test_proposal_ready_without_canonical_mutation(tmp_path: Path) -> None:
    c, d, s = _fixture(tmp_path)
    proposal = build_proposal(c, d, s)
    assert proposal["status"] == "ready_for_canonical_freeze_decision"
    assert proposal["approved_draft_question_ids"] == IDS
    assert proposal["canonical_mutation"]["applied"] is False
    assert proposal["gold_frozen"] is False
    assert proposal["hidden_execution_allowed"] is False


def test_proposal_rejects_unapproved_signoff(tmp_path: Path) -> None:
    c, d, s = _fixture(tmp_path, signoff_status="needs_revision")
    with pytest.raises(ValueError, match="not approved pending canonical freeze"):
        build_proposal(c, d, s)


def test_proposal_rejects_mismatched_approved_ids(tmp_path: Path) -> None:
    c, d, s = _fixture(tmp_path, approved=["R2-DEV-CE-02-01"])
    with pytest.raises(ValueError, match="approved question ids do not match draft gold"):
        build_proposal(c, d, s)


def test_proposal_rejects_string_attested_and_non_list_ids(tmp_path: Path) -> None:
    c, d, s = _fixture(tmp_path)
    s_payload = json.loads(s.read_text(encoding="utf-8"))
    s_payload["clinical_signoff_attested"] = "false"
    s.write_text(json.dumps(s_payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="boolean clinical_signoff_attested=true"):
        build_proposal(c, d, s)
    c, d, s = _fixture(tmp_path)
    s_payload = json.loads(s.read_text(encoding="utf-8"))
    s_payload["approved_draft_question_ids"] = "R2-DEV-CE-02-01"
    s.write_text(json.dumps(s_payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="approved_draft_question_ids must be a list"):
        build_proposal(c, d, s)


def test_proposal_rejects_duplicate_candidates(tmp_path: Path) -> None:
    c, d, s = _fixture(tmp_path)
    c_payload = json.loads(c.read_text(encoding="utf-8"))
    c_payload["records"].append({"scenario_family_id": "R2-DEV-CE-02", "change_axis": "duplicate"})
    c.write_text(json.dumps(c_payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="exactly one CE-02 candidate family"):
        build_proposal(c, d, s)

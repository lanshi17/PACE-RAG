"""Tests for project-126 CE-02 rewrite gold signoff validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pace_rag_eval.development_pilot_ce02_gold_signoff_finalize import finalize_signoff

EXPECTED_IDS = ["R2-DEV-CE-02-01", "R2-DEV-CE-02-02", "R2-DEV-CE-02-03"]


def _fixture(tmp_path: Path, *, decision: str = "approve_as_development_rewrite_gold", approved: list[str] | None = None) -> tuple[Path, Path, Path]:
    receipt = {"schema_version": "pace-dev-pilot-ce02-gold-signoff-upload-v1", "project_id": 126, "tasks": 1, "task_id_by_worksheet_code": {"ce02-gold-signoff-01": 14403}}
    draft = {"family_id": "R2-DEV-CE-02", "questions": [{"draft_question_id": x} for x in EXPECTED_IDS]}
    if approved is None:
        approved = EXPECTED_IDS if decision == "approve_as_development_rewrite_gold" else ["无"]
    result = [
        {"from_name": "signoff_decision", "value": {"choices": [decision]}},
        {"from_name": "approved_draft_question_ids", "value": {"text": ["\n".join(approved)]}},
        {"from_name": "required_changes", "value": {"text": ["无"]}},
        {"from_name": "attestation_basis", "value": {"text": ["evidence checked"]}},
        {"from_name": "uncertainty_reason", "value": {"text": ["无"]}},
        {"from_name": "minutes", "value": {"text": ["未知"]}},
    ]
    export = [{"id": 14403, "data": {"worksheet_code": "ce02-gold-signoff-01"}, "annotations": [{"id": 1, "was_cancelled": False, "result": result}]}]
    ep, rp, dp = tmp_path / "export.json", tmp_path / "receipt.json", tmp_path / "draft.json"
    ep.write_text(json.dumps(export), encoding="utf-8")
    rp.write_text(json.dumps(receipt), encoding="utf-8")
    dp.write_text(json.dumps(draft), encoding="utf-8")
    return ep, rp, dp


def test_signoff_approve(tmp_path: Path) -> None:
    ep, rp, dp = _fixture(tmp_path)
    result = finalize_signoff(ep, rp, dp)
    assert result["status"] == "approved_pending_canonical_dev_family_and_gold_freeze"
    assert result["clinical_signoff_attested"] is True
    assert result["clinical_signoff_frozen"] is False
    assert result["gold_frozen"] is False


def test_signoff_needs_revision_no_ids(tmp_path: Path) -> None:
    ep, rp, dp = _fixture(tmp_path, decision="needs_revision")
    result = finalize_signoff(ep, rp, dp)
    assert result["status"] == "needs_revision"
    assert result["clinical_signoff_attested"] is False


def test_signoff_approve_requires_all_ids(tmp_path: Path) -> None:
    ep, rp, dp = _fixture(tmp_path, decision="approve_as_development_rewrite_gold", approved=["R2-DEV-CE-02-01"])
    with pytest.raises(ValueError, match="approve decision must list all three draft_question_ids"):
        finalize_signoff(ep, rp, dp)

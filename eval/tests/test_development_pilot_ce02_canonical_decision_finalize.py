"""Tests for project-127 CE-02 canonical decision validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pace_rag_eval.development_pilot_ce02_canonical_decision_finalize import finalize_decision


def _fixture(tmp_path: Path, *, decision: str, updates: list[str] | None = None, selected: list[str] | None = None) -> tuple[Path, Path]:
    receipt = {"schema_version": "pace-dev-pilot-ce02-canonical-decision-upload-v1", "project_id": 127, "tasks": 1, "task_id_by_worksheet_code": {"ce02-canonical-decision-01": 14404}}
    result = [
        {"from_name": "canonical_decision", "value": {"choices": [decision]}},
        {"from_name": "selected_protocol_version", "value": {"text": selected if selected is not None else ["v7"]}},
        {"from_name": "rationale", "value": {"text": ["rationale"]}},
        {"from_name": "required_updates", "value": {"text": updates if updates is not None else ["无"]}},
        {"from_name": "uncertainty_reason", "value": {"text": ["无"]}},
        {"from_name": "minutes", "value": {"text": ["未知"]}},
    ]
    export = [{"id": 14404, "data": {"worksheet_code": "ce02-canonical-decision-01"}, "annotations": [{"id": 1, "was_cancelled": False, "result": result}]}]
    ep, rp = tmp_path / "export.json", tmp_path / "receipt.json"
    ep.write_text(json.dumps(export), encoding="utf-8")
    rp.write_text(json.dumps(receipt), encoding="utf-8")
    return ep, rp


def test_decision_keep_v7(tmp_path: Path) -> None:
    ep, rp = _fixture(tmp_path, decision="keep_v7_7_families_defer_ce02")
    result = finalize_decision(ep, rp)
    assert result["status"] == "decision_keep_v7_defer_ce02"
    assert result["canonical_applied"] is False
    assert result["gold_frozen"] is False


def test_decision_new_protocol_requires_updates(tmp_path: Path) -> None:
    ep, rp = _fixture(tmp_path, decision="new_protocol_v8_8_families", updates=["无"], selected=["v8"])
    with pytest.raises(ValueError, match="new protocol decision must list required canonical/gate updates"):
        finalize_decision(ep, rp)
    ep, rp = _fixture(tmp_path, decision="new_protocol_v8_8_families", updates=["update expected family checks"], selected=["v8"])
    result = finalize_decision(ep, rp)
    assert result["status"] == "decision_new_protocol_requires_canonical_update_and_gates"


def test_decision_blocked_ok(tmp_path: Path) -> None:
    ep, rp = _fixture(tmp_path, decision="blocked", updates=["wait for independent review"], selected=["v8-decision-pending"])
    result = finalize_decision(ep, rp)
    assert result["status"] == "decision_blocked"
    assert result["gold_frozen"] is False

"""Tests for project-133 corpus/time-view formal freeze validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pace_rag_eval.development_pilot_corpus_freeze_finalize import finalize_freeze

MANIFEST_SHA = "m" * 64
TIME_SHA = "t" * 64


def _fixture(tmp_path: Path, *, decision: str = "approve_new_protocol_corpus_time_view_freeze", manifest: str = MANIFEST_SHA, time: str = TIME_SHA) -> tuple[Path, Path, Path]:
    freeze = {"staged_corpus_manifest_sha256": MANIFEST_SHA, "staged_time_view_sha256": TIME_SHA}
    receipt = {"schema_version": "pace-dev-pilot-corpus-freeze-review-upload-v1", "project_id": 133, "tasks": 1, "task_id_by_worksheet_code": {"corpus-freeze-review-01": 15874}}
    result = [
        {"from_name": "freeze_decision", "value": {"choices": [decision]}},
        {"from_name": "selected_protocol_version", "value": {"text": ["v8"]}},
        {"from_name": "approved_corpus_manifest_sha256", "value": {"text": [manifest]}},
        {"from_name": "approved_time_view_sha256", "value": {"text": [time]}},
        {"from_name": "required_changes", "value": {"text": ["无"]}},
        {"from_name": "attestation_basis", "value": {"text": ["capacity+year resolution checked"]}},
        {"from_name": "uncertainty_reason", "value": {"text": ["范围限制记录"]}},
        {"from_name": "minutes", "value": {"text": ["未知"]}},
    ]
    export = [{"id": 15874, "data": {"worksheet_code": "corpus-freeze-review-01"}, "annotations": [{"id": 1, "was_cancelled": False, "result": result}]}]
    ep, rp, fp = tmp_path / "export.json", tmp_path / "receipt.json", tmp_path / "freeze.json"
    ep.write_text(json.dumps(export), encoding="utf-8")
    rp.write_text(json.dumps(receipt), encoding="utf-8")
    fp.write_text(json.dumps(freeze), encoding="utf-8")
    return ep, rp, fp


def test_freeze_approve(tmp_path: Path) -> None:
    ep, rp, fp = _fixture(tmp_path)
    result = finalize_freeze(ep, rp, fp)
    assert result["status"] == "approved_pending_formal_corpus_snapshot_freeze"
    assert result["corpus_frozen_pending_apply"] is True
    assert result["hidden_execution_allowed"] is False


def test_freeze_rejects_hash_mismatch(tmp_path: Path) -> None:
    ep, rp, fp = _fixture(tmp_path, time="x" * 64)
    with pytest.raises(ValueError, match="approved time view hash does not match candidate"):
        finalize_freeze(ep, rp, fp)


def test_freeze_rejects_needs_revision_with_approve_hashes(tmp_path: Path) -> None:
    ep, rp, fp = _fixture(tmp_path, decision="needs_revision")
    result = finalize_freeze(ep, rp, fp)
    assert result["status"] == "needs_revision"
    assert result["corpus_frozen_pending_apply"] is False

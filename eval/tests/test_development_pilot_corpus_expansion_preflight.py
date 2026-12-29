"""Tests for corpus expansion staging preflight."""

from __future__ import annotations

import json
from pathlib import Path

from pace_rag_eval.development_pilot_corpus_expansion_preflight import build_status


def test_missing_candidate_dir_fails_closed(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"documents": [{"status": "ok", "source_id": f"doc-{i}", "pdf_sha256": f"sha-{i}"} for i in range(26)]}),
        encoding="utf-8",
    )
    result = build_status(manifest, tmp_path / "missing", tmp_path / "no-pool.json")
    assert result["status"] == "blocked_missing_candidate_pdf_directory"
    assert result["canonical_available_ok_pdfs"] == 26
    assert result["total_distinct_pdfs_if_accepted"] == 26
    assert result["deficit_missing_source_exempt"] == 32
    assert result["deficit_with_bilateral_conflicts"] == 36
    assert result["canonical_modified"] is False
    assert result["corpus_frozen"] is False
    assert result["hidden_execution_allowed"] is False


def test_empty_candidate_dir_fails_closed(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"documents": [{"status": "ok", "source_id": f"doc-{i}", "pdf_sha256": f"sha-{i}"} for i in range(26)]}), encoding="utf-8")
    candidate = tmp_path / "candidates"
    candidate.mkdir()
    result = build_status(manifest, candidate, tmp_path / "no-pool.json")
    assert result["status"] == "blocked_candidate_directory_empty"
    assert result["candidate_new_distinct_pdfs"] == 0
    assert result["total_distinct_pdfs_if_accepted"] == 26

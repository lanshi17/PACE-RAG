from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "docs/archive/2026-12-02/pace-reme-runtime-label-probe-v1.json"


def test_runtime_label_probe_preserves_package_indices_after_reorder() -> None:
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert payload["status"] == "passed_local_offline"
    assert payload["external_requests"] == 0
    assert payload["optimized_indices"] == [2, 1]
    assert payload["evidence_block_citations"] == [2, 1]
    assert payload["prompt_contains_evidence_block"] is True
    assert payload["trace_policy"] == "preserve_package_indices"
    assert payload["trace_evidence_block_indices"] == [2, 1]
    assert payload["errors"] == []


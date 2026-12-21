from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "docs/archive/2026-12-02/pace-reme-qa-runtime-contract-probe-v1.json"


def test_qa_runtime_probe_passes_reordered_items_to_generation_and_verify() -> None:
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert payload["status"] == "passed_local_offline"
    assert payload["external_requests"] == 0
    assert payload["optimized_item_indices"] == [2, 1]
    assert payload["verified_item_indices"] == [2, 1]
    assert payload["published"] is True
    assert payload["generation_events"] == ["generation"]
    assert payload["errors"] == []


from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "docs/archive/2026-12-02/pace-reme-http-roundtrip-probe-v5.json"


def test_loopback_http_roundtrip_preserves_reme_identity_and_gate() -> None:
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert payload["status"] == "passed_local_offline"
    assert payload["external_requests"] == 0
    assert payload["transport"] == "loopback-only"
    assert payload["schema_version"] == "pace-kb-v2"
    assert len(payload["response_item_indices"]) >= 2
    assert len(payload["optimized_item_indices"]) == 1
    assert payload["optimized_item_indices"][0] != 1
    assert payload["dropped_item_indices"]
    assert payload["evidence_block_contains_lines"] is True
    assert payload["valid_decision"]["published"] is False
    assert payload["valid_decision"]["citation_status"] == "mapped"
    assert payload["valid_decision"]["claim_binding_safe"] is True
    assert payload["dropped_citation_decision"]["published"] is False
    assert payload["dropped_citation_decision"]["citation_status"] == "out_of_range"
    assert payload["errors"] == []


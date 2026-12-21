from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "docs/archive/2026-12-02/pace-reme-http-comparison-gate-probe-v2.json"


def test_http_comparison_metadata_survives_reme_and_remains_blocked() -> None:
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert payload["status"] == "passed_local_offline"
    assert payload["external_requests"] == 0
    assert payload["transport"] == "loopback-only"
    assert payload["roundtripped_indices"] == [1, 2]
    assert payload["optimized_indices"] == [1, 2]
    assert "comparison_relations_unverified" in payload["optimized_incomplete_reasons"]
    assert payload["citation_status"] == "mapped"
    assert payload["published"] is False
    assert payload["reason"] == "coverage:comparison_incomplete"
    assert payload["errors"] == []


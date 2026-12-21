from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "docs/archive/2026-12-02/pace-reme-fail-closed-probe-v2.json"


def test_reme_failure_stops_sync_and_async_qa_before_verify() -> None:
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert payload["status"] == "passed_local_offline"
    assert payload["external_requests"] == 0
    assert payload["sync"]["status"] == "raised_expected"
    assert payload["async"]["status"] == "raised_expected"
    assert payload["async"]["error"] == "synthetic ReMe context failure"
    assert payload["sync_verify_calls"] == 0
    assert payload["async_verify_calls"] == 0
    assert payload["errors"] == []


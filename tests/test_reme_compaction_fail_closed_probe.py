from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "docs/archive/2026-12-02/pace-reme-compaction-fail-closed-probe-v1.json"


def test_compaction_failure_stops_both_async_entrypoints_before_verify() -> None:
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert payload["status"] == "passed_local_offline"
    assert payload["external_requests"] == 0
    assert set(payload["outcomes"]) == {"run_qa", "run_qa_with_reme"}
    assert all(item["status"] == "raised_expected" for item in payload["outcomes"].values())
    assert payload["verify_calls"] == {"run_qa": 0, "run_qa_with_reme": 0}
    assert payload["events"] == {"run_qa": ["compaction"], "run_qa_with_reme": ["compaction"]}
    assert payload["errors"] == []


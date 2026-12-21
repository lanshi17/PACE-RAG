from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "docs/archive/2026-12-02/pace-reme-head-reserve-posthoc-audit-v1.json"


def test_head_reserve_posthoc_audit_is_gold_after_freeze_and_nonpromoting() -> None:
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert payload["status"] == "completed_local_offline"
    assert payload["external_requests"] == 0
    assert payload["gold_isolation"].startswith("All frozen context arms")
    assert payload["decision"]["promote_head_only"] is False
    assert payload["decision"]["retain_candidate_limit"] == 8
    assert payload["decision"]["retain_rrf_k"] == 60
    assert payload["decision"]["mandatory_reme"] is True
    assert payload["summary"]["baseline"]["cases"] == 12
    assert payload["summary"]["head_only"]["cases"] == 12
    assert len(payload["rows"]) == 24


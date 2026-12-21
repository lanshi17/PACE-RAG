from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "docs/archive/2026-12-02/pace-reme-endpoint-reserve-posthoc-audit-v3.json"


def test_endpoint_posthoc_audit_is_nonpromoting_and_four_arm() -> None:
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert payload["status"] == "completed_local_offline"
    assert payload["external_requests"] == 0
    assert set(payload["summary"]) == {"baseline", "head_only", "tail_only", "head_and_tail"}
    assert all(payload["summary"][arm]["cases"] == 12 for arm in payload["summary"])
    assert payload["decision"]["promote_head_only"] is False
    assert payload["decision"]["promote_tail_only"] is False
    assert payload["decision"]["promote_head_and_tail"] is False
    assert payload["decision"]["retain_candidate_limit"] == 8
    assert payload["decision"]["retain_rrf_k"] == 60
    assert payload["decision"]["mandatory_reme"] is True


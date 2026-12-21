from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "docs/archive/2026-12-02/pace-reme-head-reserve-preflight-current-v1.json"


def test_current_reme_head_reserve_preflight_is_local_and_paired() -> None:
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))

    assert payload["status"] == "ready_no_requests"
    assert payload["external_requests"] == 0
    assert payload["route"] == (
        "PACE BM25+vector RRF -> joint selector -> mandatory ReMeContextOptimizer -> generator"
    )
    assert payload["case_count"] == 12
    assert payload["arm_count"] == 24

    rows = payload["rows"]
    assert {row["arm"] for row in rows} == {"baseline", "head_only"}
    assert all(row["context_optimizer"] == "ReMeContextOptimizer" for row in rows)
    assert all(row["reme_context_tokens"] <= 8192 for row in rows)
    assert all(row["selection_budget"]["within_budget"] is True for row in rows)

    by_case: dict[str, set[str]] = {}
    for row in rows:
        by_case.setdefault(row["case_id"], set()).add(row["arm"])
    assert len(by_case) == 12
    assert all(arms == {"baseline", "head_only"} for arms in by_case.values())


from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "docs/archive/2026-12-02/pace-reme-endpoint-reserve-current-preflight-v2.json"


def test_endpoint_factorial_preflight_is_four_arm_and_no_request() -> None:
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert payload["status"] == "ready_no_requests"
    assert payload["external_requests"] == 0
    assert payload["question_count"] == 12
    assert payload["arm_count"] == 48
    assert payload["design"]["candidate_pool_and_order_fixed"] is True
    assert set(payload["design"]["arms"]) == {"baseline", "head_only", "tail_only", "head_and_tail"}
    assert all(row["context_optimizer"] == "ReMeContextOptimizer" for row in payload["rows"])
    assert all(row["reme_context_tokens"] <= 8192 for row in payload["rows"])
    assert all(row["selection_budget"]["within_budget"] is True for row in payload["rows"])
    by_case: dict[str, list[dict[str, object]]] = {}
    for row in payload["rows"]:
        by_case.setdefault(str(row["case_id"]), []).append(row)
    assert all(len(rows) == 4 for rows in by_case.values())
    for rows in by_case.values():
        assert {row["arm"] for row in rows} == {
            "baseline", "head_only", "tail_only", "head_and_tail"
        }
        assert len({tuple(row["candidate_ids"]) for row in rows}) == 1
        assert len({tuple(row["baseline_reserve_ids"]) for row in rows}) == 1
    assert any(row["newly_protected_ids"] for row in payload["rows"] if row["arm"] != "baseline")


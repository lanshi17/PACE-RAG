"""PACE-REAL-PREP-FAULTS-01：固定期望的故障矩阵报告验证器。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

EXPECTED_NAMES = (
    "generate429", "generate_disconnect", "judge_invalid", "safety_invalid",
    "safety_usage_missing", "judge_usage_missing", "unknown_usage",
    "over_reservation", "global_cap_reject", "block_cap_reject",
    "global_reserve_fail", "global_reserve_checkpoint_fail", "global_settle_fail",
    "local_reserve_fail", "local_settle_fail", "scoring_fail", "partial_fail",
    "report_fail", "two_block_429",
)
EXPECTED_HTTP = {
    "generate429": 1, "generate_disconnect": 1, "judge_invalid": 2,
    "safety_invalid": 3, "safety_usage_missing": 3, "judge_usage_missing": 2,
    "unknown_usage": 1, "over_reservation": 1, "global_cap_reject": 0,
    "block_cap_reject": 0, "global_reserve_fail": 0,
    "global_reserve_checkpoint_fail": 0, "global_settle_fail": 1,
    "local_reserve_fail": 0, "local_settle_fail": 1, "scoring_fail": 2,
    "partial_fail": 1, "report_fail": 6, "two_block_429": 1,
}


def verify_case(name: str, result: Mapping[str, Any], root: Path) -> list[str]:
    errs: list[str] = []
    if name not in EXPECTED_NAMES:
        return [f"unexpected scenario {name}"]
    snap = result.get("snapshot") or {}
    blocks = result.get("blocks") or []
    if snap.get("status") != "closed" or not snap.get("halt_reason"):
        errs.append(f"{name}: 未正常异常封存")
    if int(result.get("http_requests", -1)) != EXPECTED_HTTP[name]:
        errs.append(f"{name}: HTTP 数不符")
    d = root / "fault-matrix" / name
    b1 = d / "coordination" / "blocks" / "B1"
    b2 = d / "coordination" / "blocks" / "B2"
    if b2.exists():
        errs.append(f"{name}: B2 目录存在")
    if not b1.exists() or not (b1 / "http-capture.json").exists():
        errs.append(f"{name}: B1 HTTP capture 缺失")
    if not (d / "coordination" / "coord-closed.json").exists():
        errs.append(f"{name}: closed 缺失")
    try:
        from decimal import Decimal
        for key in ("pending", "known", "unknown"):
            if Decimal(str(snap.get(key))) < 0:
                errs.append(f"{name}: {key} 为负")
    except Exception:
        errs.append(f"{name}: 金额不可解析")
    if name in {"global_settle_fail", "local_settle_fail"} and Decimal(str(snap.get("pending"))) <= 0:
        errs.append(f"{name}: pending 未保留")
    if blocks:
        first = blocks[0]
        if first.get("next_reserve_accepted") is not False:
            errs.append(f"{name}: next reserve 未拒绝")
    if name in {"safety_invalid", "safety_usage_missing"}:
        spec = json.loads((d / "acceptances" / "B1.json").read_text())["spec"]
        if "PU-L4-001" not in spec["question_ids"]:
            errs.append(f"{name}: B1 非 L4")
    if name == "global_settle_fail":
        lp = b1 / "ledger.jsonl"
        if lp.exists():
            local = [json.loads(x) for x in lp.read_text().splitlines() if x.strip()]
            if sum(e.get("event") == "response" for e in local) != 1:
                errs.append(f"{name}: 本地 response 未在 global settle 前写入")
        probe = result.get("global_settle_probe") or result.get("global_probe") or {}
        if not probe.get("failed") or int(probe.get("settle_hits", 0)) != 1:
            errs.append(f"{name}: settle hook 未命中")
        if not probe.get("fd_path") or not probe.get("phase") or probe.get("event") != "settle":
            errs.append(f"{name}: settle 文件/fd/阶段/event 证据缺失")
    if name == "report_fail" and not (b1 / "report-failure.json").exists():
        errs.append(f"{name}: report-failure 缺失")
    return errs


def verify_matrix(matrix: Mapping[str, Any], root: Path) -> dict[str, Any]:
    errs: list[str] = []
    names = set(matrix)
    expected = set(EXPECTED_NAMES)
    if names != expected:
        errs.append(f"场景集合不符: missing={sorted(expected-names)} extra={sorted(names-expected)}")
    per_case = {}
    for name in EXPECTED_NAMES:
        if name not in matrix:
            per_case[name] = ["missing"]
            continue
        res = matrix[name]
        if res.get("summary", {}).get("http") != EXPECTED_HTTP[name]:
            pass
        case_errs = verify_case(name, res, root)
        per_case[name] = case_errs
        errs.extend(case_errs)
    return {"ok": not errs, "errors": errs[:50], "per_case": per_case,
            "n": len(matrix), "expected_n": len(EXPECTED_NAMES)}


def checks_exit(report: Mapping[str, Any]) -> int:
    return 0 if report.get("ok") is True and not report.get("errors") else 1

"""DIAG 系列只读辅助：从账本读取结算元数据（不含发送路径）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

__all__ = [
    "ledger_entries",
    "ledger_error_evidence",
    "ledger_settlements",
    "ledger_seal",
]

_SETTLEMENT_EVENTS = ("response", "error", "timeout")


def ledger_entries(directory: Path) -> list[dict[str, Any]]:
    path = Path(directory) / "ledger.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def ledger_error_evidence(directory: Path) -> bool:
    """账本中是否至少有一笔结算保存了非空 error_evidence。"""
    return any(item.get("error_evidence") for item in ledger_settlements(directory))


def ledger_settlements(directory: Path) -> list[dict[str, Any]]:
    """结算条目（response/error/timeout）的来源字段，供跨文件一致性断言。"""
    result: list[dict[str, Any]] = []
    for entry in ledger_entries(directory):
        if entry.get("event") not in _SETTLEMENT_EVENTS:
            continue
        result.append(
            {
                "event": entry.get("event"),
                "seq": entry.get("seq"),
                "reserve_seq": entry.get("reserve_seq"),
                "kind": entry.get("kind"),
                "sent": entry.get("sent"),
                "error_kind": entry.get("error_kind"),
                "http_status": entry.get("http_status"),
                "synthesized_status_code": entry.get("synthesized_status_code"),
                "candidate_status_code": entry.get("candidate_status_code"),
                "candidate_request_id": entry.get("candidate_request_id"),
                "actual_cost_usd": entry.get("actual_cost_usd"),
                "cost_label": entry.get("cost_label"),
                "usage": entry.get("usage"),
                "request_id": entry.get("request_id"),
                "error_evidence": entry.get("error_evidence"),
            }
        )
    return result


def ledger_seal(directory: Path) -> dict[str, Any] | None:
    """已封存标记（*.closed.json）及其内容；未封存返回 None。"""
    sealed = sorted(Path(directory).glob("*.closed.json"))
    if not sealed:
        return None
    path = sealed[0]
    return {
        "path": str(path),
        "payload": json.loads(path.read_text(encoding="utf-8")),
    }

"""跨运行持久预算账本(零 API)。

- 首次建立批次时写入**不可变清单**(max_requests / cost_cap_usd);后续初始化参数不一致即拒绝。
- 已封存(closed)的批次不能再使用;不得靠新进程/新目录取得新额度。
- 发送前以文件锁原子扣占;扣占后无论结果都占用额度。
- 按 ``reserve_seq`` 结算:已知实际费用替换该预留;未知费用继续占用预留(不重复累加)。
- 金额、费率、预留必须为有限非负数;启用费用上限时缺失预留不得按 0 放行。
"""

from __future__ import annotations

import fcntl
import json
import math
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class BudgetExceeded(RuntimeError):
    """批次额度或费用上限用尽,禁止继续发送。"""


class BatchManifestMismatch(RuntimeError):
    """批次清单与请求参数不一致(限额不得在重启用时放大)。"""


class BatchClosed(RuntimeError):
    """批次已封存,不得继续使用。"""


def _finite_nonneg(value: float | None, name: str) -> float | None:
    if value is None:
        return None
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{name} 必须为数值,得到 {value!r}")
    v = float(value)
    if math.isnan(v) or math.isinf(v) or v < 0:
        raise ValueError(f"{name} 必须为有限非负数,得到 {value!r}")
    return v


@dataclass(frozen=True)
class LedgerState:
    n_reserved: int
    n_responses: int
    n_errors: int
    known_actual_cost_usd: float
    unknown_cost_entries: int
    reserved_upper_bound_usd: float
    n_exact_cost_entries: int = 0
    n_upper_bound_entries: int = 0
    known_cost_is_upper_bound: bool = False
    prompt_tokens: int = 0
    cached_input_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    n_usage_known: int = 0
    n_usage_unknown: int = 0
    token_totals_complete: bool = False


class BudgetLedger:
    def __init__(
        self,
        path: Path,
        *,
        batch_id: str,
        max_requests: int,
        cost_cap_usd: float | None,
    ) -> None:
        if max_requests <= 0:
            raise ValueError(f"max_requests 必须为正整数,得到 {max_requests}")
        self.path = Path(path)
        self.batch_id = batch_id
        self.max_requests = max_requests
        self.cost_cap_usd = _finite_nonneg(cost_cap_usd, "cost_cap_usd")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.path.parent / f"{batch_id}.manifest.json"
        self.closed_path = self.path.parent / f"{batch_id}.closed.json"
        # 封存优先于清单:仅存在 closed 文件时也必须初始化即拒绝,且不创建 manifest/账本。
        if self.closed_path.exists():
            raise BatchClosed(f"批次 {self.batch_id} 已封存: {self.closed_path}")
        self._ensure_manifest()

    # ── 批次清单 ────────────────────────────────────────────────────────────
    def _ensure_manifest(self) -> None:
        manifest = {
            "batch_id": self.batch_id,
            "max_requests": self.max_requests,
            "cost_cap_usd": self.cost_cap_usd,
            "created_at": time.time(),
        }
        try:
            fd = os.open(self.manifest_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            if self.closed_path.exists():
                raise BatchClosed(f"批次 {self.batch_id} 已封存: {self.closed_path}") from None
            existing = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            if existing.get("max_requests") != self.max_requests or existing.get("cost_cap_usd") != self.cost_cap_usd:
                raise BatchManifestMismatch(
                    f"批次 {self.batch_id} 清单不可变: 已登记 max_requests={existing.get('max_requests')}, "
                    f"cost_cap_usd={existing.get('cost_cap_usd')};请求 max_requests={self.max_requests}, "
                    f"cost_cap_usd={self.cost_cap_usd}"
                ) from None
            return
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())

    @staticmethod
    def seal(path: Path, *, batch_id: str, reason: str, historical: dict[str, Any] | None = None) -> Path:
        """封存批次(不可逆):写 closed 标记,之后任何初始化都会被拒绝。"""
        closed = path.parent / f"{batch_id}.closed.json"
        payload = {
            "batch_id": batch_id,
            "closed_at": time.time(),
            "reason": reason,
            "historical": historical or {},
        }
        closed.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return closed

    # ── 读取 ────────────────────────────────────────────────────────────────
    def _entries(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def state(self) -> LedgerState:
        entries = [e for e in self._entries() if e.get("batch") == self.batch_id]
        reserves = {e["seq"]: e for e in entries if e["event"] == "reserve"}
        settlements: dict[int, dict[str, Any]] = {}
        for e in entries:
            if e["event"] in ("response", "error", "timeout") and e.get("reserve_seq") is not None:
                settlements[e["reserve_seq"]] = e
        known = 0.0
        unknown = 0
        upper = 0.0
        exact_cost_entries = 0
        upper_bound_entries = 0
        for seq, r in reserves.items():
            est = _finite_nonneg(r.get("est_cost_usd"), "est_cost_usd") or 0.0
            s = settlements.get(seq)
            actual = s.get("actual_cost_usd") if s is not None else None
            if actual is not None:
                known += _finite_nonneg(actual, "actual_cost_usd") or 0.0
                if s is not None and s.get("upper_bound") is True:
                    upper_bound_entries += 1
                else:
                    exact_cost_entries += 1
            else:
                if s is not None:
                    unknown += 1
                upper += est  # 未结算或未知费用:预留继续占用
        responses = sum(1 for e in entries if e["event"] == "response")
        errors = sum(1 for e in entries if e["event"] in ("error", "timeout"))
        prompt_tokens = 0
        cached_input_tokens = 0
        completion_tokens = 0
        reasoning_tokens = 0
        total_tokens = 0
        usage_known = 0
        usage_unknown = 0
        for seq, settlement in settlements.items():
            reserve = reserves.get(seq)
            if reserve is not None and reserve.get("kind") == "model_directory":
                continue
            usage = settlement.get("usage")
            if not isinstance(usage, dict):
                usage = None
            prompt = usage.get("prompt_tokens") if usage else None
            completion = usage.get("completion_tokens") if usage else None
            if not isinstance(prompt, (int, float)) or not isinstance(completion, (int, float)):
                usage_unknown += 1
                continue
            usage_known += 1
            prompt_tokens += int(prompt)
            completion_tokens += int(completion)
            cached_input_tokens += int(usage.get("cached_input_tokens") or 0)
            reasoning_tokens += int(usage.get("reasoning_tokens") or 0)
            total = usage.get("total_tokens")
            total_tokens += int(total) if isinstance(total, (int, float)) else int(prompt + completion)
        return LedgerState(
            n_reserved=len(reserves),
            n_responses=responses,
            n_errors=errors,
            known_actual_cost_usd=round(known, 8),
            unknown_cost_entries=unknown,
            reserved_upper_bound_usd=round(upper, 8),
            n_exact_cost_entries=exact_cost_entries,
            n_upper_bound_entries=upper_bound_entries,
            known_cost_is_upper_bound=upper_bound_entries > 0,
            prompt_tokens=prompt_tokens,
            cached_input_tokens=cached_input_tokens,
            completion_tokens=completion_tokens,
            reasoning_tokens=reasoning_tokens,
            total_tokens=total_tokens,
            n_usage_known=usage_known,
            n_usage_unknown=usage_unknown,
            token_totals_complete=usage_unknown == 0,
        )

    # ── 写入 ────────────────────────────────────────────────────────────────
    def _append_locked(self, entry: dict[str, Any], *, check: Any = None) -> int:
        with self.path.open("a+", encoding="utf-8") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            try:
                if check is not None:
                    check()
                fh.seek(0)
                seq = sum(1 for line in fh if line.strip())
                entry = {"seq": seq, "batch": self.batch_id, "ts": time.time(), **entry}
                fh.seek(0, os.SEEK_END)
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
                return seq
            finally:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)

    def reserve(self, *, kind: str, est_cost_usd: float, meta: dict[str, Any] | None = None) -> int:
        """发送前原子扣占;额度不足、费用超限或预留缺失抛异常。"""
        est = _finite_nonneg(est_cost_usd, "est_cost_usd")
        if est is None:
            raise ValueError("est_cost_usd 不得为 None:扣占必须有可核算的费用上界")

        def _check() -> None:
            if self.closed_path.exists():
                raise BatchClosed(f"批次 {self.batch_id} 已封存")
            st = self.state()
            if st.n_reserved >= self.max_requests:
                raise BudgetExceeded(
                    f"批次 {self.batch_id} 请求额度用尽({st.n_reserved}/{self.max_requests}),禁止发送"
                )
            if self.cost_cap_usd is not None:
                projected = st.known_actual_cost_usd + st.reserved_upper_bound_usd + est
                if projected > self.cost_cap_usd:
                    raise BudgetExceeded(
                        f"批次 {self.batch_id} 费用上限触顶(projected={projected:.6f} > cap={self.cost_cap_usd}),禁止发送"
                    )

        return self._append_locked(
            {"event": "reserve", "kind": kind, "est_cost_usd": est, "meta": meta or {}},
            check=_check,
        )

    def response(self, seq: int, *, actual_cost_usd: float | None, usage: dict[str, Any] | None, **extra: Any) -> None:
        self._append_locked(
            {
                "event": "response",
                "reserve_seq": seq,
                "actual_cost_usd": _finite_nonneg(actual_cost_usd, "actual_cost_usd"),
                "usage": usage,
                **extra,
            }
        )

    def error(
        self,
        seq: int,
        *,
        kind: str,
        detail: str,
        sent: bool | None,
        usage: dict[str, Any] | None = None,
        request_id: str | None = None,
        error_kind: str | None = None,
        actual_cost_usd: float | None = None,
        **extra: Any,
    ) -> None:
        """失败结算。``sent`` 三态:True=确认已发送,False=确认未发送,None=发送状态未知。

        ``actual_cost_usd`` 已知时替换该预占(解析失败等已取得用量的情形);未知时
        预留继续占用,并计入 ``unknown_cost_entries``。usage / request_id / error_kind
        一并入账,避免失败单元丢失已取得的计量证据。``extra`` 用于 endpoint /
        request_model / response_model 等逐请求字段。
        """
        entry = {
            "event": "error",
            "reserve_seq": seq,
            "kind": kind,
            "detail": detail,
            "sent": sent,
            "usage": usage,
            "request_id": request_id,
            "error_kind": error_kind,
            "actual_cost_usd": _finite_nonneg(actual_cost_usd, "actual_cost_usd"),
        }
        entry.update(extra)
        self._append_locked(entry)

"""PACE-COORD-01-R1：持久、线程安全、不可恢复的全局预算协调账本。"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import threading
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Mapping

D = Decimal
REPO = Path(__file__).resolve().parents[4]
# 源码绑定固定共享 registry 根；公共入口不得自行选择
REGISTRY_ROOT = REPO / "eval/src/benchmark/results/pace_research/runtime/coord-registry"


class CoordError(RuntimeError): ...
class IdentityError(CoordError): ...
class GlobalBudgetExceeded(CoordError): ...
class LedgerCorrupt(CoordError): ...
class RunClosed(CoordError): ...


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha(path: Path) -> str:
    return _sha_bytes(Path(path).read_bytes())


def _canon(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def _dec(value: Any, name: str) -> D:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, D)):
        raise CoordError(f"{name} 必须是精确数字")
    try:
        out = D(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise CoordError(f"{name} 非法") from exc
    if not out.is_finite():
        raise CoordError(f"{name} 必须有限")
    return out


def _int(value: Any, name: str) -> int:
    if type(value) is not int or value <= 0:
        raise CoordError(f"{name} 必须是正整数")
    return value


def validate_manifest(m: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(m, Mapping):
        raise CoordError("manifest 必须是对象")
    required = {"run_id", "blocks", "block_batches", "block_caps_usd", "block_max_requests",
                "global_cost_cap_usd", "global_max_requests", "request_order", "arms", "repeats"}
    missing = required - set(m)
    if missing:
        raise CoordError(f"manifest 缺字段: {sorted(missing)}")
    if not isinstance(m["run_id"], str) or not m["run_id"].strip():
        raise CoordError("run_id 非法")
    blocks = m["blocks"]
    if not isinstance(blocks, list) or not blocks or len(set(blocks)) != len(blocks):
        raise CoordError("blocks 必须非空且唯一")
    batches = m["block_batches"]
    if set(batches) != set(blocks) or len(set(batches.values())) != len(batches):
        raise CoordError("block_batches 不完整或重复")
    caps = m["block_caps_usd"]
    reqs = m["block_max_requests"]
    if set(caps) != set(blocks) or set(reqs) != set(blocks):
        raise CoordError("块 cap/请求表不完整")
    block_caps = {b: _dec(caps[b], f"cap[{b}]") for b in blocks}
    if any(v <= 0 for v in block_caps.values()):
        raise CoordError("块 cap 必须为正")
    block_reqs = {b: _int(reqs[b], f"req[{b}]") for b in blocks}
    global_cap = _dec(m["global_cost_cap_usd"], "global_cap")
    if global_cap <= 0:
        raise CoordError("全局 cap 必须为正")
    global_req = _int(m["global_max_requests"], "global_max_requests")
    if m["arms"] != ["P", "A11", "S_mmr"] or type(m.get("repeats")) is not int or m["repeats"] != 1:
        raise CoordError("arms/repeats 非法")
    order = m["request_order"]
    if set(order) != set(blocks):
        raise CoordError("request_order 块不完整")
    seen: set[str] = set()
    flat: list[tuple[str, str]] = []
    for b in blocks:
        keys = order[b]
        if not isinstance(keys, list) or len(keys) != block_reqs[b]:
            raise CoordError(f"{b} 请求数与计划不一致")
        for key in keys:
            if not isinstance(key, str) or key in seen:
                raise CoordError("请求键重复/非法")
            parts = key.split("|")
            if len(parts) != 4 or parts[1] not in m["arms"] or parts[2] != "0" or parts[3] not in {"generate", "judge_answer", "judge_safety"}:
                raise CoordError(f"请求键非法: {key}")
            seen.add(key)
            flat.append((b, key))
    if sum(block_reqs.values()) != global_req:
        raise CoordError("全局请求数与块计划不一致")
    if global_req <= 0 or not flat:
        raise CoordError("空计划不允许正常执行/封存")
    if sum(block_caps.values()) > global_cap + D("0.000001"):
        raise CoordError("块 cap 合计超过全局 cap")
    return {"blocks": blocks, "block_caps": block_caps, "block_reqs": block_reqs,
            "global_cap": global_cap, "global_req": global_req, "flat": flat}


class CoordRun:
    """单实例单进程协调器；同 run_id 由 registry 绑定唯一目录。"""

    def __init__(self, run_dir: Path, *, manifest: Mapping[str, Any],
                 registry_dir: Path | None = None) -> None:
        import copy
        self.manifest = copy.deepcopy(dict(manifest))
        v = validate_manifest(self.manifest)
        self.v = v
        self.run_dir = Path(run_dir)
        self.registry_dir = Path(registry_dir) if registry_dir is not None else REGISTRY_ROOT
        if self.registry_dir.resolve() != REGISTRY_ROOT.resolve():
            raise IdentityError("registry 根固定，不能自行选择命名空间")
        import re
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", str(self.manifest["run_id"])):
            raise IdentityError("run_id 名称非法")
        if ".." in str(self.run_dir) or str(self.run_dir).find("..") >= 0:
            raise IdentityError("run_dir 不得含路径穿越")
        self.manifest_path = self.run_dir / "coord-manifest.json"
        self.ledger_path = self.run_dir / "global-ledger.jsonl"
        self.closed_path = self.run_dir / "coord-closed.json"
        self.lock_path = self.run_dir / "coord.lock"
        self.checkpoint_path = self.run_dir / "coord-checkpoint.json"
        self._mutex = threading.RLock()
        self._flock = None
        self._events: list[dict[str, Any]] = []
        self._state = self._empty()
        self._next_index = 0
        self._disk_offset = 0
        self._registered: dict[str, str] = {}
        if self.closed_path.exists():
            raise RunClosed("协调运行已封存")
        # registry claim（原子 O_EXCL），任何目录创建前
        self.registry_dir.mkdir(parents=True, exist_ok=True)
        claim = self.registry_dir / f"{self.manifest['run_id']}.json"
        body = {"run_id": self.manifest["run_id"], "manifest_sha256": _sha_bytes(_canon(self.manifest)),
                "run_dir": str(self.run_dir.resolve())}
        try:
            fd = os.open(claim, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise IdentityError("run_id 已被登记，禁止换目录/改 caps 重开") from None
        with os.fdopen(fd, "w") as fh:
            json.dump(body, fh, ensure_ascii=False)
            fh.flush(); os.fsync(fh.fileno())
        self._fsync_dir(self.registry_dir)
        self.run_dir.mkdir(parents=True, exist_ok=False)
        self.manifest_path.write_text(json.dumps(self.manifest, ensure_ascii=False, indent=2) + "\n")
        self._lock = open(self.lock_path, "a+")
        fcntl.flock(self._lock, fcntl.LOCK_EX)
        self.ledger_path.write_text("", encoding="utf-8")
        self._write_checkpoint()

    @staticmethod
    def _fsync_dir(path: Path) -> None:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    @staticmethod
    def _empty() -> dict[str, Any]:
        return {"status": "open", "halt": None, "pending": D("0"), "known": D("0"), "unknown": D("0"),
                "upper": D("0"), "exact": D("0"), "n_exact": 0, "n_upper": 0, "n_unknown": 0,
                "requests": 0, "handles": {},
                "block_pending": {}, "block_known": {}, "block_unknown": {}, "block_reqs": {},
                "sealed": []}

    @property
    def pending(self) -> D: return self._state["pending"]
    @property
    def known(self) -> D: return self._state["known"]
    @property
    def unknown(self) -> D: return self._state["unknown"]
    @property
    def occupied(self) -> D: return self.pending + self.known + self.unknown
    @property
    def request_order(self) -> list[str]: return [k for _b, k in self.v["flat"]]
    @property
    def next_index(self) -> int: return self._next_index

    def register_block(self, block: str, spec: Mapping[str, Any]) -> None:
        if block not in self.v["blocks"]:
            raise IdentityError("未注册块")
        digest = _sha_bytes(_canon(dict(spec)))
        if block in self._registered and self._registered[block] != digest:
            raise IdentityError("块 spec 漂移")
        self._registered[block] = digest

    def preflight(self, block: str, spec: Mapping[str, Any]) -> None:
        if block not in self._registered or self._registered[block] != _sha_bytes(_canon(dict(spec))):
            raise IdentityError("run_gated 未经公共协调器预验证/块 spec 漂移")

    def _block_occ(self, block: str) -> D:
        st = self._state
        return (st["block_pending"].get(block, D("0")) + st["block_known"].get(block, D("0"))
                + st["block_unknown"].get(block, D("0")))

    def _append(self, event: dict[str, Any]) -> dict[str, Any]:
        with self._mutex:
            if self.closed_path.exists() and event.get("event") != "closed":
                raise RunClosed("已封存")
            payload = dict(event)
            payload["seq"] = len(self._events) + 1
            payload["prev"] = self._events[-1]["hash"] if self._events else "0" * 64
            payload["hash"] = _sha_bytes(_canon({k: v for k, v in payload.items() if k != "hash"}))
            line = (json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n").encode()
            before = self._disk_offset
            try:
                with open(self.ledger_path, "ab") as fh:
                    fh.write(line); fh.flush(); os.fsync(fh.fileno())
                self._disk_offset += len(line)
            except OSError:
                try:
                    with open(self.ledger_path, "r+b") as fh:
                        fh.truncate(before)
                        fh.flush(); os.fsync(fh.fileno())
                except OSError:
                    pass
                self._halt_memory("persistence_failure")
                raise
            self._apply(payload)
            self._events.append(payload)
            try:
                self._write_checkpoint()
            except OSError:
                self._halt_memory("checkpoint_failure")
                raise
            return payload

    def _halt_memory(self, reason: str) -> None:
        self._state["status"] = "halted"
        self._state["halt"] = self._state["halt"] or reason

    def _write_checkpoint(self) -> None:
        payload = {"run_id": self.manifest["run_id"],
                   "manifest_sha256": _sha_bytes(_canon(self.manifest)),
                   "seq": len(self._events), "last_hash": self._events[-1]["hash"] if self._events else "0" * 64,
                   "snapshot": self._snapshot()}
        tmp = self.checkpoint_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, sort_keys=True)
            fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp, self.checkpoint_path)
        self._fsync_dir(self.run_dir)

    def _apply(self, e: Mapping[str, Any]) -> None:
        st = self._state
        kind = e["event"]
        if st["status"] in ("halted", "closed") and kind != "closed":
            raise LedgerCorrupt("halt/closed 后出现后续事件")
        if st["status"] == "closed":
            raise LedgerCorrupt("closed 后仍有事件")
        if kind == "reserve":
            b = e["block"]; amount = _dec(e["amount"], "amount")
            if amount <= 0: raise LedgerCorrupt("负/零预留")
            st["pending"] += amount; st["block_pending"][b] = st["block_pending"].get(b, D("0")) + amount
            st["requests"] += 1; st["block_reqs"][b] = st["block_reqs"].get(b, 0) + 1
            st["handles"][e["handle"]] = {"block": b, "amount": amount, "status": "pending",
                                          "request_id": e["request_id"], "kind": e["kind"],
                                          "messages_sha256": e.get("messages_sha256"), "bound": False}
        elif kind == "bind_local":
            rec = st["handles"].get(e["handle"])
            if rec is None or rec.get("bound"): raise LedgerCorrupt("bind 未知/重复 handle")
            rec.update({"local_seq": e["local_seq"], "local_path": e["local_path"],
                        "local_batch": e["local_batch"], "messages_sha256": e["messages_sha256"],
                        "bound": True})
        elif kind == "settle":
            rec = st["handles"].get(e["handle"])
            if rec is None or rec["status"] != "pending": raise LedgerCorrupt("结算 handle 非法/重复")
            st["pending"] -= rec["amount"]; st["block_pending"][rec["block"]] -= rec["amount"]
            if e["actual"] is None:
                st["unknown"] += rec["amount"]; st["block_unknown"][rec["block"]] = st["block_unknown"].get(rec["block"], D("0")) + rec["amount"]
                st["n_unknown"] += 1
                rec["status"] = "unknown"
            else:
                actual = _dec(e["actual"], "actual")
                st["known"] += actual; st["block_known"][rec["block"]] = st["block_known"].get(rec["block"], D("0")) + actual
                if e.get("upper_bound"):
                    st["upper"] += actual; st["n_upper"] += 1
                elif e.get("exact"):
                    st["exact"] += actual; st["n_exact"] += 1
                rec["status"] = "known"; rec["actual"] = actual
        elif kind == "halt":
            st["status"] = "halted"; st["halt"] = st["halt"] or e.get("reason")
        elif kind == "block_sealed":
            st["sealed"].append(e["block"])
        elif kind == "closed":
            st["status"] = "closed"
        else:
            raise LedgerCorrupt("未知事件")
        if st["pending"] < -D("1e-12") or st["known"] < 0 or st["unknown"] < 0:
            raise LedgerCorrupt("金额为负")

    def assert_open(self) -> None:
        with self._mutex:
            if self._state["status"] != "open" or self._state["halt"]:
                raise CoordError("已停机/封存")
            if self.closed_path.exists() and event.get("event") != "closed":
                raise RunClosed("已封存")

    def reserve(self, *, block: str, request_id: str, kind: str, amount: Any,
                local_batch: str, messages_sha256: str, request_index: int) -> str:
        with self._mutex:
            self.assert_open()
            n = self._next_index
            if type(request_index) is not int or request_index != n:
                self._halt("order_mismatch"); raise IdentityError("请求顺序不符")
            if n >= len(self.v["flat"]):
                self._halt("request_overflow"); raise IdentityError("请求已超出计划")
            exp_block, exp_key = self.v["flat"][n]
            if block != exp_block or request_id != exp_key:
                self._halt("membership_mismatch"); raise IdentityError("块/请求身份不符")
            if local_batch != self.manifest["block_batches"][block]:
                self._halt("batch_mismatch"); raise IdentityError("batch 不符")
            expected_kind = exp_key.split("|")[3]
            if kind != expected_kind:
                self._halt("kind_mismatch"); raise IdentityError("kind 不符")
            if block in self._state["sealed"]:
                self._halt("sealed_block"); raise IdentityError("块已封存")
            if self._state["pending"] != 0 or any(r["status"] == "pending" for r in self._state["handles"].values()):
                self._halt("pending_unsettled"); raise CoordError("前序请求未结算")
            prev_sealed = self.v["blocks"][: self.v["blocks"].index(block)]
            if any(b not in self._state["sealed"] for b in prev_sealed):
                self._halt("previous_block_unsealed"); raise CoordError("前块未封存")
            try:
                amount_d = _dec(amount, "amount")
            except CoordError:
                self._halt("invalid_amount"); raise
            if amount_d <= 0:
                self._halt("invalid_amount"); raise GlobalBudgetExceeded("金额必须为正")
            if request_id in {r.get("request_id") for r in self._state["handles"].values()}:
                self._halt("duplicate_request"); raise CoordError("重复请求")
            if self.occupied + amount_d > self.v["global_cap"]:
                self._halt("global_cap"); raise GlobalBudgetExceeded("全局 cap")
            if self._block_occ(block) + amount_d > self.v["block_caps"][block]:
                self._halt("block_cap"); raise GlobalBudgetExceeded("块 cap")
            handle = f"{block}|{request_id}"
            self._append({"event": "reserve", "handle": handle, "block": block, "request_id": request_id,
                          "kind": kind, "amount": str(amount_d), "local_batch": local_batch,
                          "messages_sha256": messages_sha256, "request_index": n})
            self._next_index += 1
            return handle

    def bind_local(self, handle: str, *, local_seq: int, local_path: Path, local_batch: str) -> None:
        with self._mutex:
            rec = self._state["handles"].get(handle)
            if rec is None or rec["status"] != "pending":
                self._halt("bind_invalid"); raise CoordError("bind 状态非法")
            if type(local_seq) is not int or local_seq < 0:
                self._halt("bind_invalid"); raise CoordError("local_seq 必须为非负整数")
            if local_batch != self.manifest["block_batches"][rec["block"]]:
                self._halt("bind_invalid"); raise CoordError("bind batch 与注册不符")
            expected = self.run_dir / "blocks" / rec["block"]
            if not Path(local_path).resolve().is_relative_to(expected.resolve()):
                self._halt("bind_invalid"); raise CoordError("bind 本地路径与注册不符")
            if not rec.get("messages_sha256"):
                self._halt("bind_invalid"); raise CoordError("bind 缺消息摘要")
            if rec.get("bound"):
                self._halt("bind_duplicate"); raise CoordError("重复 bind")
            self._append({"event": "bind_local", "handle": handle, "local_seq": local_seq,
                          "local_path": str(Path(local_path).resolve()), "local_batch": local_batch,
                          "messages_sha256": rec.get("messages_sha256")})

    def settle(self, handle: str, *, actual: Any | None, usage: Any = None, sent_status: str = "unknown",
               request_id: str | None = None, request_model: str | None = None,
               response_model: str | None = None, endpoint: Any = None, http_status: Any = None,
               error: Any = None, upper_bound: bool = False, exact: bool = True) -> None:
        with self._mutex:
            rec = self._state["handles"].get(handle)
            if rec is None:
                self._halt("unknown_handle"); raise CoordError("未知 handle")
            if rec["status"] != "pending":
                self._halt("double_settle"); raise CoordError("重复结算")
            if sent_status not in {"sent", "not_sent", "unknown"}:
                self._halt("invalid_metadata"); raise CoordError("sent_status 必须为 sent/not_sent/unknown")
            if actual is None:
                if exact or upper_bound:
                    self._halt("invalid_metadata"); raise CoordError("unknown 不能带 exact/upper 标签")
            else:
                if bool(exact) == bool(upper_bound):
                    self._halt("invalid_metadata"); raise CoordError("actual 必须且只能有 exact/upper 其一")
                if usage is None:
                    self._halt("invalid_metadata"); raise CoordError("known actual 缺 usage")
            try:
                actual_d = None if actual is None else _dec(actual, "actual")
            except CoordError:
                self._halt("invalid_amount"); raise
            if actual_d is not None and actual_d < 0:
                self._halt("invalid_amount"); raise CoordError("actual 不得为负")
            self._append({"event": "settle", "handle": handle, "actual": None if actual_d is None else str(actual_d),
                          "usage": usage, "sent_status": sent_status,
                          "request_id": request_id,
                          "request_key": rec.get("request_id"),
                          "request_model": request_model, "response_model": response_model,
                          "endpoint": endpoint, "http_status": http_status, "error": error,
                          "upper_bound": bool(upper_bound), "exact": bool(exact)})
            if actual_d is None:
                self._halt(f"request_failed:{str(error)[:60]}" if error else "usage_unknown")
            elif actual_d > rec["amount"]:
                self._halt("over_reservation")

    def retain_unknown(self, handle: str, reason: str) -> None:
        with self._mutex:
            rec = self._state["handles"].get(handle)
            if rec is not None and rec["status"] == "pending":
                try:
                    self._append({"event": "settle", "handle": handle, "actual": None, "usage": None,
                                  "sent_status": "unknown", "error": reason, "upper_bound": False, "exact": False})
                except Exception:
                    pass
            self._halt(reason)

    def halt(self, reason: str) -> None:
        with self._mutex:
            self._halt(reason)

    def _halt(self, reason: str) -> None:
        if self._state["status"] != "halted":
            try:
                self._append({"event": "halt", "reason": reason})
            except Exception:
                self._halt_memory(reason)

    def seal_block(self, block: str) -> None:
        with self._mutex:
            if block in self._state["sealed"]:
                return
            idx = self.v["blocks"].index(block)
            if any(b not in self._state["sealed"] for b in self.v["blocks"][:idx]):
                raise CoordError("前块未正常封存")
            if any(r["block"] == block and r["status"] == "pending" for r in self._state["handles"].values()):
                raise CoordError("块仍有 pending")
            planned = sum(1 for b, _k in self.v["flat"] if b == block)
            if self._state["block_reqs"].get(block, 0) != planned:
                raise CoordError("块请求未按计划完成，不能封存")
            if self.manifest.get("local_sealed_blocks") and block not in self.manifest["local_sealed_blocks"]:
                raise CoordError("缺本地正常封存依据")
            self._append({"event": "block_sealed", "block": block})

    def seal(self, reason: str, *, abnormal: bool = False) -> None:
        with self._mutex:
            if self.closed_path.exists():
                return
            if not abnormal:
                if self._next_index != len(self.v["flat"]):
                    self._halt("seal_incomplete"); raise CoordError("请求未按计划完成，不能正常封存")
                if self._state["pending"] != 0 or self._state["unknown"] != 0:
                    self._halt("seal_unsettled"); raise CoordError("存在 pending/unknown，不能正常封存")
                if any(r["status"] == "pending" for r in self._state["handles"].values()):
                    self._halt("seal_unsettled"); raise CoordError("存在未结算请求")
                if self._state["sealed"] != self.v["blocks"]:
                    self._halt("seal_blocks"); raise CoordError("块未全部正常封存")
            else:
                self._halt(reason or "abnormal_seal")
            snap = self._snapshot()
            snap["status"] = "closed"
            snap["total_if_final"] = str(self._state["known"]) if self._state["pending"] == 0 and self._state["unknown"] == 0 else None
            closed = {"run_id": self.manifest["run_id"], "reason": reason, "abnormal": bool(abnormal),
                      "manifest_sha256": _sha_bytes(_canon(self.manifest)), "snapshot": snap,
                      "checkpoint": {"seq": len(self._events) + 1, "last_hash": "pending"}}
            tmp = self.closed_path.with_suffix(".tmp")
            try:
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(closed, fh, ensure_ascii=False, indent=2)
                    fh.write("\n")
                    fh.flush(); os.fsync(fh.fileno())
                os.replace(tmp, self.closed_path)
                self._fsync_dir(self.run_dir)
            except OSError:
                self._halt_memory("seal_io_failure")
                try:
                    if tmp.exists(): tmp.unlink()
                except OSError:
                    pass
                try:
                    self._lock.close(); self._flock = None
                finally:
                    raise
            try:
                payload = self._append({"event": "closed", "reason": reason, "abnormal": bool(abnormal)})
                closed["checkpoint"] = {"seq": payload["seq"], "last_hash": payload["hash"]}
                with open(self.closed_path, "w", encoding="utf-8") as fh:
                    json.dump(closed, fh, ensure_ascii=False, indent=2)
                    fh.write("\n")
                    fh.flush(); os.fsync(fh.fileno())
                self._fsync_dir(self.run_dir)
            except OSError:
                self._halt_memory("seal_event_failure")
                try:
                    self.closed_path.unlink()
                except OSError:
                    pass
                raise
            finally:
                try:
                    if self._lock and not self._lock.closed:
                        self._lock.close()
                finally:
                    self._flock = None

    def _snapshot(self) -> dict[str, Any]:
        st = self._state
        total = None
        if st["status"] == "closed" and st["pending"] == 0 and st["unknown"] == 0:
            total = str(st["known"])
        return {"run_id": self.manifest["run_id"], "status": st["status"], "halt_reason": st["halt"],
                "pending": str(st["pending"]), "known": str(st["known"]), "unknown": str(st["unknown"]),
                "known_upper": str(st["upper"]), "known_exact": str(st["exact"]),
                "n_exact": st["n_exact"], "n_upper": st["n_upper"], "n_unknown": st["n_unknown"],
                "occupied": str(self.occupied), "requests": st["requests"],
                "next_index": self._next_index, "total_if_final": total, "sealed_blocks": list(st["sealed"])}

    def snapshot(self) -> dict[str, Any]:
        with self._mutex:
            return self._snapshot()


def inspect(run_dir: Path, *, manifest: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """只读回放：校验 manifest/registry/checkpoint/journal/状态机；不创建或修改文件。"""
    run_dir = Path(run_dir)
    manifest_path = run_dir / "coord-manifest.json"
    ledger = run_dir / "global-ledger.jsonl"
    ckpt_path = run_dir / "coord-checkpoint.json"
    if not manifest_path.is_file() or not ledger.is_file() or not ckpt_path.is_file():
        raise LedgerCorrupt("缺 manifest/journal/checkpoint")
    actual = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest is not None and dict(manifest) != actual:
        raise IdentityError("inspect manifest 与 expected 不一致")
    v = validate_manifest(actual)
    run_id = actual["run_id"]
    claim = REGISTRY_ROOT / f"{run_id}.json"
    if not claim.is_file():
        raise IdentityError("缺 registry claim")
    claimed = json.loads(claim.read_text(encoding="utf-8"))
    if claimed.get("run_dir") != str(run_dir.resolve()) or claimed.get("manifest_sha256") != _sha_bytes(_canon(actual)):
        raise IdentityError("registry claim 与 run_dir/manifest 不符")
    ckpt = json.loads(ckpt_path.read_text(encoding="utf-8"))
    if ckpt.get("manifest_sha256") != _sha_bytes(_canon(actual)):
        raise IdentityError("checkpoint manifest 不符")
    raw = ledger.read_bytes()
    if raw and not raw.endswith(b"\n"):
        raise LedgerCorrupt("journal 尾行不完整")
    events = []
    prev = "0" * 64
    for line in raw.splitlines():
        e = json.loads(line)
        if e.get("seq") != len(events) + 1 or e.get("prev") != prev:
            raise LedgerCorrupt("seq/链损坏")
        if _sha_bytes(_canon({k: val for k, val in e.items() if k != "hash"})) != e.get("hash"):
            raise LedgerCorrupt("事件 hash 不符")
        prev = e["hash"]
        events.append(e)
    if len(events) != int(ckpt.get("seq", -1)) or prev != ckpt.get("last_hash"):
        raise LedgerCorrupt("journal 与 checkpoint tip 不一致（可能删尾/清空）")
    state = {"status": "open", "halt": None, "pending": D("0"), "known": D("0"), "unknown": D("0"),
             "upper": D("0"), "exact": D("0"), "n_exact": 0, "n_upper": 0, "n_unknown": 0,
             "requests": 0, "handles": {}, "block_pending": {}, "block_known": {}, "block_unknown": {},
             "block_reqs": {}, "sealed": []}
    next_index = 0
    class Dummy:
        def __init__(self): self._state = state; self.v = v; self.manifest = actual
        def _apply(self, e): CoordRun._apply(self, e)
    dummy = Dummy()
    for e in events:
        kind = e["event"]
        if state["status"] in ("halted", "closed") and kind != "closed":
            raise LedgerCorrupt("halt/closed 后出现后续事件")
        if state["status"] == "closed":
            raise LedgerCorrupt("closed 后仍有事件")
        if kind == "reserve":
            if next_index >= len(v["flat"]):
                raise LedgerCorrupt("reserve 超出计划")
            exp_block, exp_key = v["flat"][next_index]
            if e["block"] != exp_block or e["request_id"] != exp_key or e.get("request_index") != next_index:
                raise LedgerCorrupt("reserve 顺序/身份不符")
            if e["handle"] != f"{exp_block}|{exp_key}" or e["handle"] in state["handles"]:
                raise LedgerCorrupt("reserve handle 非法/重复")
            amt = _dec(e["amount"], "amount")
            if amt <= 0 or e["local_batch"] != actual["block_batches"][exp_block]:
                raise LedgerCorrupt("reserve 金额/batch 非法")
            bocc = state["block_pending"].get(exp_block, D("0")) + state["block_known"].get(exp_block, D("0")) + state["block_unknown"].get(exp_block, D("0"))
            occ = state["pending"] + state["known"] + state["unknown"]
            if occ + amt > v["global_cap"] or bocc + amt > v["block_caps"][exp_block]:
                raise LedgerCorrupt("reserve 超 cap")
            next_index += 1
        elif kind == "bind_local":
            rec = state["handles"].get(e["handle"])
            if rec is None or rec["status"] != "pending" or type(e.get("local_seq")) is not int or e["local_seq"] < 0:
                raise LedgerCorrupt("bind 非法")
            if e.get("messages_sha256") != rec.get("messages_sha256") or not e.get("messages_sha256"):
                raise LedgerCorrupt("bind messages 丢失")
        elif kind == "settle":
            rec = state["handles"].get(e["handle"])
            if rec is None or rec["status"] != "pending":
                raise LedgerCorrupt("settle handle 非法")
        elif kind == "block_sealed":
            idx = v["blocks"].index(e["block"])
            if any(b not in state["sealed"] for b in v["blocks"][:idx]):
                raise LedgerCorrupt("块封存越序")
        dummy._apply(e)
    if state["status"] == "closed":
        closed_path = run_dir / "coord-closed.json"
        if not closed_path.is_file():
            raise LedgerCorrupt("closed 事件缺 closed 文件")
        closed = json.loads(closed_path.read_text(encoding="utf-8"))
        if closed.get("manifest_sha256") != _sha_bytes(_canon(actual)):
            raise LedgerCorrupt("closed manifest 不符")
        if not isinstance(closed.get("abnormal"), bool):
            raise LedgerCorrupt("closed abnormal 标记缺失")
        if closed.get("checkpoint", {}).get("seq") != len(events):
            raise LedgerCorrupt("closed 与 checkpoint 不符")
    total = None
    if state["status"] == "closed" and state["pending"] == 0 and state["unknown"] == 0:
        total = str(state["known"])
    expected = {
        "run_id": run_id, "status": state["status"], "halt_reason": state["halt"],
        "pending": str(state["pending"]), "known": str(state["known"]), "unknown": str(state["unknown"]),
        "known_upper": str(state["upper"]), "known_exact": str(state["exact"]),
        "n_exact": state["n_exact"], "n_upper": state["n_upper"], "n_unknown": state["n_unknown"],
        "occupied": str(state["pending"] + state["known"] + state["unknown"]),
        "requests": state["requests"], "next_index": next_index,
        "total_if_final": total, "sealed_blocks": list(state["sealed"]),
    }
    if state["status"] == "closed":
        if closed.get("snapshot") != expected:
            raise LedgerCorrupt("closed snapshot 与重放状态不一致")
        if bool(closed.get("abnormal")) != bool(state["halt"]):
            raise LedgerCorrupt("closed abnormal 与 halt 状态不一致")
    return {"run_id": run_id, "manifest_sha256": _sha_bytes(_canon(actual)), "events": len(events),
            "last_hash": prev, "checkpoint_seq": int(ckpt.get("seq", -1)),
            "status": state["status"], "halt_reason": state["halt"], "pending": str(state["pending"]),
            "known": str(state["known"]), "unknown": str(state["unknown"]),
            "known_exact": str(state["exact"]), "known_upper": str(state["upper"]),
            "n_exact": state["n_exact"], "n_upper": state["n_upper"], "n_unknown": state["n_unknown"],
            "total_if_final": total, "sealed_blocks": list(state["sealed"]),
            "requests": state["requests"]}

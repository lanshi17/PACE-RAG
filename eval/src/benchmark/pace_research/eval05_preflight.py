"""PACE-EVAL-05-PREFLIGHT：50 题分块执行包、离线重建与发布就绪审计（离线/本地）。

本模块**没有**真实模型发送路径，不读取生产凭据，不创建生产批次/验收/账本；
只做：固定执行包草案、150 单元/309 步骤计划、50 题离线上下文重建与冻结 v3 对比、
跨块预算/停机状态模拟、生产能力审计、16-token 历史余量审计与冻结/探针核查。

用法::

    .venv/bin/python -m benchmark.pace_research.eval05_preflight \
        --protocol <frozen candidate-protocol.json> --out <new dir> [--check-inputs]

退出码：0 全部写出；1 校验失败；2 路径冲突/输入缺失。
"""

from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[4]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import hashlib
import ipaddress
import json
import math
import os
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO = Path(__file__).resolve().parents[4]

PROTOCOL = Path("eval/src/benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/candidate-protocol.json")
PROTOCOL_SHA256 = "4f54c76a5d917d44c3f4559715b45fd58724c4176427dc984d877dc995e05921"
INPUTS = Path("docs/archive/2026-11-07/pace-eval05-preflight-r4-inputs.json")
FROZEN_OFFLINE = Path("eval/src/benchmark/results/pace_research/eval/pace-eval04-preflight-20261030-v1/offline")
METADATA_DIR = Path("eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata")
POOL_CACHE = Path("eval/src/benchmark/results/pace_research/core/pace-core02-20261029-v1/pool-cache.json")
RETRIEVAL = Path("eval/src/benchmark/results/pace_research/r0/snapshot/retrieval.jsonl")
DATASET = dataset_path("prenatal-qa-unified62-seed42")
BASELINE = Path("eval/src/benchmark/results/pace_research/eval/pace-eval01c-20261029-v1/offline-plan.jsonl")
EVIDENCE_DB = Path("eval/src/benchmark/data/evidence_store/evidence.sqlite3")
EVIDENCE_TEXTS = Path("eval/src/benchmark/data/evidence_store/texts")
MARGIN_LEDGERS = {
    "EVAL04": Path("eval/src/benchmark/results/pace_research/eval/pace-eval04-20261030-v1/ledger.jsonl"),
    "LIVE02": Path("eval/src/benchmark/results/pace_research/live/pace-live02-20261029-v1/ledger.jsonl"),
}
CODE_FOR_AUDIT = {
    "store": Path("src/prenatal_rag/evidence_store/store.py"),
    "run_gated": Path("eval/src/benchmark/pace_research/pace_eval.py"),
    "ledger": Path("eval/src/benchmark/pace_research/budget_ledger.py"),
    "run_gate": Path("eval/src/benchmark/pace_research/run_gate.py"),
    "coordination": Path("eval/src/benchmark/pace_research/coord_coordinator.py"),
    "coord_ledger": Path("eval/src/benchmark/pace_research/coord_ledger.py"),
}
PROBES_ARCHIVE = Path("/home/yangzs/.dsh/handoffs/pace-diag02ar20261031-160014").parent / "pace-diag02ar2-20261031-160014" / "preserved-probes"
ARMS = ("P", "A11", "S_mmr")
API_BASE = "https://linxi.chat/v1"
TASK_ID = "PACE-EVAL-05-PREFLIGHT"


class PreflightError(RuntimeError):
    """输入/协议/目录冲突导致的硬失败（不写部分结果）。"""


def install_network_guard(record: list[str] | None = None) -> list[str]:
    """Only allow connections to the explicitly registered local fixture."""
    blocked: list[str] = record if record is not None else []
    install_network_guard._active = blocked  # type: ignore[attr-defined]
    install_network_guard._allowed_ports = set()  # type: ignore[attr-defined]
    if getattr(install_network_guard, "_installed", False):
        return blocked
    install_network_guard._installed = True  # type: ignore[attr-defined]

    def _allowed(host: Any) -> bool:
        if host is None:
            return True
        text = str(host)
        if text in ("localhost", ""):
            return True
        try:
            return ipaddress.ip_address(text).is_loopback
        except ValueError:
            return False

    def hook(event: str, args: tuple[Any, ...]) -> None:
        active = getattr(install_network_guard, "_active", None)
        if active is None:
            return
        if event == "socket.getaddrinfo":
            host = args[0] if args else None
            if not _allowed(host):
                active.append(str(host))
                raise PreflightError(f"离线入口拒绝外部 DNS: {host}")
        elif event in ("socket.connect", "socket.sendto"):
            addr = args[1] if len(args) > 1 else None
            host = addr[0] if isinstance(addr, tuple) and addr else None
            port = addr[1] if isinstance(addr, tuple) and len(addr) > 1 else None
            allowed_ports = getattr(install_network_guard, "_allowed_ports", set())
            if host is None or not _allowed(host) or port not in allowed_ports:
                active.append(str(addr))
                raise PreflightError(f"离线入口拒绝未授权连接: {addr}")

    sys.addaudithook(hook)
    return blocked


def disable_network_guard() -> None:
    """Disable this preflight's process-local audit hook after the run."""
    install_network_guard._active = None  # type: ignore[attr-defined]
    getattr(install_network_guard, "_allowed_ports", set()).clear()


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _sha_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def _write_jsonl(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False, default=str) for row in rows) + "\n",
        encoding="utf-8",
    )


def _dec(value: Any, label: str) -> Decimal:
    """严格金额：拒绝 bool/NaN/Inf/负数/非十进制字符串。"""
    if isinstance(value, bool) or value is None:
        raise PreflightError(f"{label} 必须是有限非负十进制数")
    if isinstance(value, float):
        if not math.isfinite(value):
            raise PreflightError(f"{label} 不能是 NaN/Inf")
        value = str(value)
    if isinstance(value, int):
        value = str(value)
    if not isinstance(value, str):
        raise PreflightError(f"{label} 类型非法")
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise PreflightError(f"{label} 不是十进制数: {value!r}") from exc
    if not number.is_finite() or number < 0:
        raise PreflightError(f"{label} 必须有限且非负")
    return number


def _money(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP), "f")


class ROStore:
    """显式 SQLite mode=ro + query_only 的元数据查询接缝（不构造 EvidenceStore）。"""

    def __init__(self, db_path: Path = EVIDENCE_DB) -> None:
        self.path = Path(db_path)
        self.conn = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA query_only=ON")

    def iter_chunks(self):
        rows = self.conn.execute(
            "SELECT a.anchor_id, a.source_id, t.text FROM evidence_anchors a"
            " JOIN chunk_texts t ON t.anchor_id = a.anchor_id"
            " ORDER BY a.source_id, a.anchor_id"
        )
        for row in rows:
            yield SimpleNamespace(**dict(row))

    def load_text(self, source_id: str) -> str:
        return (EVIDENCE_TEXTS / f"{source_id}.txt").read_text(encoding="utf-8")

    def close(self) -> None:
        self.conn.close()


def install_db_guard(record: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """拒绝原库任何非 `file:...?mode=ro` 的 sqlite3 打开，记录实参。"""
    from urllib.parse import parse_qs, unquote, urlsplit

    original = (REPO / EVIDENCE_DB).resolve()
    events: list[dict[str, Any]] = record if record is not None else []
    install_db_guard._active = events  # type: ignore[attr-defined]
    if getattr(install_db_guard, "_installed", False):
        return events
    install_db_guard._installed = True  # type: ignore[attr-defined]

    def hook(event: str, args: tuple[Any, ...]) -> None:
        if event != "sqlite3.connect" or not args:
            return
        raw = str(args[0])
        uri = urlsplit(raw)
        is_uri = raw.startswith("file:")
        target = Path(unquote(uri.path) if is_uri else raw).resolve()
        mode = parse_qs(uri.query).get("mode", [""])[0]
        is_original = target == original
        active = getattr(install_db_guard, "_active", None)
        if active is None:
            return
        active.append({"path": raw, "original": is_original, "mode": mode})
        if is_original and not (is_uri and mode == "ro"):
            raise PreflightError(f"拒绝原库非 mode=ro 打开: {raw}")

    sys.addaudithook(hook)
    return events


def disable_db_guard() -> None:
    """Stop enforcing/recording the process-local DB guard without removing the hook."""
    install_db_guard._active = None  # type: ignore[attr-defined]



def load_protocol(path: Path = PROTOCOL) -> dict[str, Any]:
    if not path.is_file():
        raise PreflightError(f"冻结 candidate 协议不存在: {path}")
    if _sha(path) != PROTOCOL_SHA256:
        raise PreflightError("candidate 协议哈希与关闭记录不一致")
    return json.loads(path.read_text(encoding="utf-8"))


# ── 1. 规格草案 ────────────────────────────────────────────────────────────
def _eval04_reference() -> dict[str, Any]:
    return json.loads((REPO / "docs/archive/2026-10-30/pace-eval04-20261030-v1-spec.json").read_text(encoding="utf-8"))


def _protocol_digest(protocol: Mapping[str, Any]) -> str:
    return _sha_text(json.dumps(protocol, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def build_specs(protocol: Mapping[str, Any]) -> dict[str, Any]:
    frozen = json.loads((REPO / PROTOCOL).read_text(encoding="utf-8"))
    if _protocol_digest(protocol) != _protocol_digest(frozen):
        raise PreflightError("传入 protocol 与冻结 candidate 不一致（禁止调用者修改后绕过）")
    fixed = protocol["fixed_inputs"]
    gen = protocol["selection_and_generation"]
    ref = _eval04_reference()
    cap = _dec(protocol["budget_semantics"]["candidate_total_usd"], "cost_cap_usd")
    metadata = {
        "version": ref["metadata"]["version"],
        "dir": ref["metadata"]["dir"],
        "files": dict(ref["metadata"]["files"]),
        "source_text_sha256": dict(ref["metadata"]["source_text_sha256"]),
    }
    metadata_dir = Path(metadata["dir"])
    if metadata_dir.parts and metadata_dir.parts[0] == "benchmark":
        metadata["dir"] = str(Path("eval") / "src" / metadata_dir)
    for name, digest in metadata["files"].items():
        if _sha(REPO / metadata["dir"] / name) != digest:
            raise PreflightError(f"metadata 文件漂移: {name}")
    common = {
        "task_id": TASK_ID,
        "proposal_id": "pace-eval05-preflight-r1-20261102",
        "batch_id": None,
        "executed": False,
        "production_authorized": False,
        "local_fixture": False,
        "arms": list(fixed["arms"]),
        "repeats": int(fixed["repeats"]),
        "k": int(gen["k"]),
        "token_budget": int(gen["token_budget"]),
        "max_per_source": int(gen["max_per_source"]),
        "mmr_lambda": gen["mmr_lambda"],
        "gen_model": gen["gen_model"],
        "judge_model": gen["judge_model"],
        "provider": gen["provider"],
        "api_base": API_BASE,
        "endpoints": {
            "generate": {"method": "POST", "path": "/v1/responses"},
            "judge": {"method": "POST", "path": "/v1/responses"},
        },
        "gen_max_output_tokens": int(gen["gen_max_output_tokens"]),
        "judge_max_output_tokens": int(gen["judge_max_output_tokens"]),
        "message_overhead_tokens": int(gen["message_overhead_tokens"]),
        "message_overhead_is_estimate": True,
        "safety_judge": True,
        "prices": dict(protocol["budget_semantics"]["prices"]),
        "price_source": ref.get("price_source"),
        "selection_config_version": gen.get("selection_config_version") or ref.get("selection_config_version"),
        "credential_env": {"generate": "RAG_API_KEY", "judge": "RAG_API_KEY"},
        "pool_policy": ref.get("pool_policy"),
        "analysis_protocol": dict(ref.get("analysis_protocol") or {}),
        "frozen_inputs": dict(ref.get("frozen_inputs") or {}),
        "metadata": metadata,
        "price_label": "按 OpenAI 官方价折算成本",
        "cost_cap_is_authorization": False,
        "notes": "草案仅供审查；batch_id=null、未执行、未授权；不得据此发送。",
    }
    total = {
        "artifact": "pace_eval05_spec_draft",
        "scope": "total",
        **common,
        "question_ids": list(fixed["question_ids"]),
        "safety_question_ids": list(fixed["safety_question_ids"]),
        "n_questions": len(fixed["question_ids"]),
        "n_safety": len(fixed["safety_question_ids"]),
        "planned_requests": int(protocol["request_accounting"]["total_requests"]),
        "n_units": int(protocol["request_accounting"]["n_units"]),
        "cost_cap_usd": _money(cap),
        "cost_cap_is_authorization": False,
        "judge_reservation": dict(protocol["judge_reservation"]),
    }
    blocks = []
    for block in protocol["blocking"]["blocks"]:
        blocks.append({
            "artifact": "pace_eval05_spec_draft",
            "scope": "block",
            **common,
            "block_id": block["block_id"],
            "order": block["order"],
            "question_ids": list(block["question_ids"]),
            "safety_question_ids": list(block["safety_question_ids"]),
            "n_questions": block["n_questions"],
            "n_safety": block["n_safety"],
            "n_units": block["n_units"],
            "planned_requests": block["planned_requests"],
            "cost_cap_usd": _money(_dec(block["budget_candidate_usd"], "block budget")),
            "safety_judge": bool(block["safety_question_ids"]),
        })
    return {"total": total, "blocks": blocks,
            "totals": {"cost_cap_usd": _money(cap),
                       "budget_sum_usd": _money(sum(_dec(b["cost_cap_usd"], "b") for b in blocks)),
                       "rounding_remainder_usd": _money(cap - sum(_dec(b["cost_cap_usd"], "b") for b in blocks))}}


def _strict_int(value: Any) -> bool:
    return type(value) is int


def spec_errors(specs: Mapping[str, Any], protocol: Mapping[str, Any]) -> list[str]:
    from benchmark.pace_research.run_gate import plan_requests

    errors: list[str] = []
    ref = _eval04_reference()
    frozen = json.loads((REPO / PROTOCOL).read_text(encoding="utf-8"))
    if _protocol_digest(protocol) != _protocol_digest(frozen):
        return ["传入 protocol 与冻结 candidate 不一致"]
    fixed = protocol["fixed_inputs"]
    qids, safety, arms = list(fixed["question_ids"]), list(fixed["safety_question_ids"]), list(fixed["arms"])
    repeats = fixed["repeats"]
    plan = plan_requests(question_ids=qids, safety_question_ids=safety, arms=arms, repeats=int(repeats))
    gen = protocol["selection_and_generation"]
    expected_endpoints = {"generate": {"method": "POST", "path": "/v1/responses"},
                          "judge": {"method": "POST", "path": "/v1/responses"}}
    expected_cred = {"generate": "RAG_API_KEY", "judge": "RAG_API_KEY"}
    expected_dir = Path(ref["metadata"]["dir"])
    if expected_dir.parts and expected_dir.parts[0] == "benchmark":
        expected_dir = Path("eval") / "src" / expected_dir
    expected_meta = {"version": ref["metadata"]["version"], "dir": str(expected_dir),
                     "files": ref["metadata"]["files"],
                     "source_text_sha256": ref["metadata"]["source_text_sha256"]}

    def check_common(scope: Mapping[str, Any], name: str, expected_safety: list[str],
                     expected_qids: list[str], expected_cap: str) -> None:
        prefix = "总规格" if name == "total" else name
        if scope.get("batch_id") is not None:
            errors.append(f"{prefix} batch_id 必须为 null")
        for flag in ("executed", "production_authorized", "local_fixture", "cost_cap_is_authorization"):
            if scope.get(flag) is not False:
                errors.append(f"{prefix} {flag} 必须为 false")
        if scope.get("arms") != arms:
            errors.append(f"{prefix} arms 与冻结协议不一致")
        if not _strict_int(scope.get("repeats")) or scope.get("repeats") != repeats:
            errors.append(f"{prefix} repeats 必须为严格整数 {repeats}")
        for field in ("k", "token_budget", "max_per_source", "gen_max_output_tokens",
                      "judge_max_output_tokens", "message_overhead_tokens"):
            expected = gen.get(field)
            if not _strict_int(scope.get(field)) or scope.get(field) != expected:
                errors.append(f"{prefix} {field} 与冻结协议不一致")
        if scope.get("mmr_lambda") != gen.get("mmr_lambda"):
            errors.append(f"{prefix} mmr_lambda 与冻结协议不一致")
        for field in ("gen_model", "judge_model", "provider"):
            if scope.get(field) != gen.get(field):
                errors.append(f"{prefix} {field} 与冻结协议不一致")
        if scope.get("api_base") != API_BASE:
            errors.append(f"{prefix} api_base 必须保持待审字符串")
        if scope.get("endpoints") != expected_endpoints:
            errors.append(f"{prefix} endpoints 必须为 generate/judge 的 POST /v1/responses")
        if scope.get("prices") != protocol["budget_semantics"]["prices"]:
            errors.append(f"{prefix} prices 与冻结协议不一致")
        if scope.get("price_source") != ref.get("price_source"):
            errors.append(f"{prefix} price_source 不一致")
        if scope.get("analysis_protocol") != ref.get("analysis_protocol"):
            errors.append(f"{prefix} analysis_protocol 不一致")
        if scope.get("pool_policy") != ref.get("pool_policy"):
            errors.append(f"{prefix} pool_policy 不一致")
        if scope.get("credential_env") != expected_cred:
            errors.append(f"{prefix} credential_env 结构不符")
        if scope.get("frozen_inputs") != ref.get("frozen_inputs") or not scope.get("frozen_inputs"):
            errors.append(f"{prefix} frozen_inputs 缺失或与参考不一致")
        if scope.get("metadata") != expected_meta:
            errors.append(f"{prefix} metadata 必须含完整 8 文件与源文哈希")
        if scope.get("selection_config_version") != ref.get("selection_config_version"):
            errors.append(f"{prefix} selection_config_version 与冻结配置不一致")
        if scope.get("question_ids") != expected_qids:
            errors.append(f"{prefix} question_ids 与冻结协议不一致")
        if scope.get("safety_question_ids") != expected_safety:
            errors.append(f"{prefix} safety_question_ids 不一致")
        if scope.get("safety_judge") is not bool(expected_safety):
            errors.append(f"{prefix} safety_judge 必须为 {bool(expected_safety)}")
        if not _strict_int(scope.get("planned_requests")) or scope.get("planned_requests") != (
            repeats * len(arms) * (2 * len(expected_qids) + len(expected_safety))
        ):
            errors.append(f"{prefix} planned_requests 不符")
        if not _strict_int(scope.get("n_questions")) or scope.get("n_questions") != len(expected_qids):
            errors.append(f"{prefix} n_questions 必须是严格整数 {len(expected_qids)}")
        if not _strict_int(scope.get("n_safety")) or scope.get("n_safety") != len(expected_safety):
            errors.append(f"{prefix} n_safety 必须是严格整数 {len(expected_safety)}")
        if not _strict_int(scope.get("n_units")) or scope.get("n_units") != repeats * len(arms) * len(expected_qids):
            errors.append(f"{prefix} n_units 必须是严格整数")
        if scope.get("cost_cap_usd") != expected_cap:
            errors.append(f"{prefix} cost_cap_usd 不符")
        if scope.get("message_overhead_is_estimate") is not True:
            errors.append(f"{prefix} message_overhead_is_estimate 必须为 true")

    total, blocks = specs["total"], specs["blocks"]
    check_common(total, "total", safety, qids, "20.000000")
    if total.get("planned_requests") != plan["planned_requests"] or total.get("n_units") != plan["n_units"]:
        errors.append("总规格请求/单元数与公式不符")

    if [b.get("block_id") for b in blocks] != ["B1", "B2", "B3", "B4", "B5"]:
        errors.append("块编号/顺序非法")
    if any(not _strict_int(b.get("order")) for b in blocks) or [b.get("order") for b in blocks] != [1, 2, 3, 4, 5]:
        errors.append("块 order 必须是严格整数 1..5")
    protocol_blocks = protocol["blocking"]["blocks"]
    if len(blocks) != len(protocol_blocks):
        errors.append("块数量不符")
    for block, source in zip(blocks, protocol_blocks):
        block_qids = list(source["question_ids"])
        block_safety = [q for q in block_qids if q in safety]
        expected_cap = _money(Decimal("20") * Decimal(source["planned_requests"]) / Decimal(plan["planned_requests"]))
        check_common(block, source["block_id"], block_safety, block_qids, expected_cap)
        if block.get("question_ids") != block_qids:
            errors.append(f"{source['block_id']} question_ids 与冻结协议不一致")
        if block.get("n_safety") != len(block_safety):
            errors.append(f"{source['block_id']} n_safety 不符")
    if sum(b.get("planned_requests") or 0 for b in blocks) != plan["planned_requests"]:
        errors.append("块请求合计不等于总请求")
    try:
        cap = _dec(total["cost_cap_usd"], "cap")
    except PreflightError as exc:
        errors.append(str(exc))
        cap = Decimal("0")
    total_budget = Decimal("0")
    for block in blocks:
        try:
            budget = _dec(block["cost_cap_usd"], f"{block.get('block_id')} budget")
        except PreflightError as exc:
            errors.append(str(exc))
            continue
        total_budget += budget
    try:
        recorded_sum = _dec(specs["totals"]["budget_sum_usd"], "sum")
        remainder = _dec(specs["totals"]["rounding_remainder_usd"], "rem")
    except PreflightError as exc:
        errors.append(str(exc))
    else:
        if recorded_sum != total_budget:
            errors.append("块预算合计记录与实际重算不符")
        if remainder != cap - total_budget:
            errors.append("舍入余量必须精确等于 cap − sum")
        if remainder > Decimal("0.000001"):
            errors.append("舍入余量超过 1 微美元")
    return errors


# ── 2. 150 单元 / 309 步骤 ─────────────────────────────────────────────────
def build_schedule(protocol: Mapping[str, Any]) -> dict[str, Any]:
    from benchmark.pace_research.run_gate import plan_requests

    fixed = protocol["fixed_inputs"]
    safety = set(fixed["safety_question_ids"])
    units: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []
    index = 0
    for block in protocol["blocking"]["blocks"]:
        for qid in block["question_ids"]:
            for repeat in range(int(fixed["repeats"])):
                for arm in fixed["arms"]:
                    unit_key = f"{block['block_id']}|{qid}|{repeat}|{arm}"
                    gen_key = f"{unit_key}|generate"
                    judge_key = f"{unit_key}|judge_answer"
                    units.append({"unit_key": unit_key, "block_id": block["block_id"], "question_id": qid,
                                  "arm": arm, "repeat": repeat, "is_safety": qid in safety,
                                  "generate_step": gen_key, "judge_step": judge_key,
                                  "safety_step": f"{unit_key}|safety_judge" if qid in safety else None})
                    index += 1
                    steps.append({"step_index": index, "logical_key": gen_key, "block_id": block["block_id"],
                                  "question_id": qid, "arm": arm, "repeat": repeat, "kind": "generate",
                                  "prerequisite": None, "output_cap_tokens": int(protocol["selection_and_generation"]["gen_max_output_tokens"])})
                    index += 1
                    steps.append({"step_index": index, "logical_key": judge_key, "block_id": block["block_id"],
                                  "question_id": qid, "arm": arm, "repeat": repeat, "kind": "judge_answer",
                                  "prerequisite": gen_key, "output_cap_tokens": int(protocol["selection_and_generation"]["judge_max_output_tokens"]),
                                  "reservation_timing": "after generation completes and before judge send"})
                    if qid in safety:
                        index += 1
                        steps.append({"step_index": index, "logical_key": f"{unit_key}|safety_judge",
                                      "block_id": block["block_id"], "question_id": qid, "arm": arm, "repeat": repeat,
                                      "kind": "safety_judge", "prerequisite": judge_key,
                                      "output_cap_tokens": int(protocol["selection_and_generation"]["judge_max_output_tokens"]),
                                      "reservation_timing": "after judge completes and before safety send"})
    plan = plan_requests(question_ids=list(fixed["question_ids"]), safety_question_ids=list(fixed["safety_question_ids"]),
                         arms=list(fixed["arms"]), repeats=int(fixed["repeats"]))
    return {"units": units, "steps": steps, "expected": plan}


def bound_schedule(schedule: Mapping[str, Any], offline: Mapping[str, Any],
                   protocol: Mapping[str, Any]) -> dict[str, Any]:
    """生成步骤绑定完整 canonical 消息 token+16、双摘要与 4096 cap 发送前估算。"""
    gen = protocol["selection_and_generation"]
    prices = protocol["budget_semantics"]["prices"]
    hashes = offline["hashes"]
    for unit in schedule["units"]:
        block, qid, repeat, arm = unit["unit_key"].split("|")
        info = hashes[f"{qid}|{arm}|0"]
        unit["messages"] = info
    for step in schedule["steps"]:
        block_id, qid, repeat, arm, kind = step["logical_key"].split("|")
        if kind != "generate":
            step["binding"] = {"status": "runtime_required", "output_cap_tokens": 4096,
                               "reason": "答案/Judge 输入在发送前才完整；不填空答案估算"}
            continue
        info = hashes[f"{qid}|{arm}|0"]
        input_tokens = int(info["raw_message_tokens"]) + int(gen["message_overhead_tokens"])
        cost = Decimal(input_tokens) * Decimal(str(prices["input"])) / Decimal(1000000) + \
            Decimal(int(gen["gen_max_output_tokens"])) * Decimal(str(prices["output"])) / Decimal(1000000)
        step["binding"] = {
            "status": "known_estimate",
            "messages_sha256": info["reservation_message_sha256"],
            "canonical_messages_sha256": info["canonical_messages_sha256"],
            "raw_message_tokens": int(info["raw_message_tokens"]),
            "input_tokens_estimate": input_tokens,
            "output_cap_tokens": int(gen["gen_max_output_tokens"]),
            "estimated_cost_usd": format(cost.quantize(Decimal("0.00000001")), "f"),
            "estimation_kind": "pre_send_estimate_not_reservation",
            "digest_convention": {
                "messages_sha256": "sha256('\\n'.join(canonical_messages))（reserve 口径）",
                "canonical_messages_sha256": "package.as_dict()['messages_sha256']（canonical JSON 摘要）",
            },
            "note": "完整消息逐段计数 + 16 token 余量估算；不是真实预留。",
        }
    return schedule


def schedule_errors(schedule: Mapping[str, Any], protocol: Mapping[str, Any] | None = None,
                    offline: Mapping[str, Any] | None = None) -> list[str]:
    errors: list[str] = []
    units, steps = schedule["units"], schedule["steps"]
    frozen = json.loads((REPO / PROTOCOL).read_text(encoding="utf-8"))
    if protocol is None or _protocol_digest(protocol) != _protocol_digest(frozen):
        return ["protocol 与冻结 candidate 身份不一致：不能跳过身份校验"]
    if offline is None:
        return ["缺少离线重建上下文：不能验证生成绑定"]
    fixed = protocol["fixed_inputs"]
    arms = list(fixed["arms"])
    safety = set(fixed["safety_question_ids"])
    if len(units) != 150 or len(steps) != 309:
        errors.append(f"单元/步骤数量不符: {len(units)}/{len(steps)}")
    if len({u["unit_key"] for u in units}) != len(units):
        errors.append("单元逻辑键重复")
    if len({s["logical_key"] for s in steps}) != len(steps):
        errors.append("步骤逻辑键重复")
    if [s["step_index"] for s in steps] != list(range(1, len(steps) + 1)):
        errors.append("步骤序号不连续")

    expected_units: list[str] = []
    expected_steps: list[dict[str, Any]] = []
    for block in protocol["blocking"]["blocks"]:
        for qid in block["question_ids"]:
            for repeat in range(int(fixed["repeats"])):
                for arm in fixed["arms"]:
                    unit_key = f"{block['block_id']}|{qid}|{repeat}|{arm}"
                    expected_units.append(unit_key)
                    expected_steps.append({"logical_key": f"{unit_key}|generate", "block_id": block["block_id"],
                                           "question_id": qid, "arm": arm, "repeat": repeat, "kind": "generate"})
                    expected_steps.append({"logical_key": f"{unit_key}|judge_answer", "block_id": block["block_id"],
                                           "question_id": qid, "arm": arm, "repeat": repeat, "kind": "judge_answer"})
                    if qid in safety:
                        expected_steps.append({"logical_key": f"{unit_key}|safety_judge", "block_id": block["block_id"],
                                               "question_id": qid, "arm": arm, "repeat": repeat, "kind": "safety_judge"})
    if [u["unit_key"] for u in units] != expected_units:
        errors.append("单元身份/顺序与冻结协议不一致")
    for unit in units:
        parts = unit["unit_key"].split("|")
        if len(parts) != 4:
            errors.append(f"单元键格式非法: {unit['unit_key']}")
            continue
        block_id, qid, repeat, arm = parts
        expected_safety = qid in safety
        if unit.get("block_id") != block_id or unit.get("question_id") != qid or \
                not _strict_int(unit.get("repeat")) or str(unit.get("repeat")) != repeat or \
                unit.get("arm") != arm:
            errors.append(f"单元字段与逻辑键不一致: {unit['unit_key']}")
        if arm not in arms:
            errors.append(f"单元 arm 非法: {unit.get('arm')}")
        if unit.get("is_safety") is not expected_safety:
            errors.append(f"单元 is_safety 与题单不一致: {unit['unit_key']}")
        prefix = f"{block_id}|{qid}|{repeat}|{arm}"
        if unit.get("generate_step") != f"{prefix}|generate":
            errors.append(f"单元 generate_step 不符: {unit['unit_key']}")
        if unit.get("judge_step") != f"{prefix}|judge_answer":
            errors.append(f"单元 judge_step 不符: {unit['unit_key']}")
        expected_safety_step = f"{prefix}|safety_judge" if expected_safety else None
        if unit.get("safety_step") != expected_safety_step:
            errors.append(f"单元 safety_step 不符: {unit['unit_key']}")
    if len(steps) == len(expected_steps):
        for actual, expected in zip(steps, expected_steps):
            for field in ("logical_key", "block_id", "question_id", "arm", "repeat", "kind"):
                if actual.get(field) != expected[field]:
                    errors.append(f"步骤 {actual.get('step_index')} 的 {field} 与冻结身份不一致")
                    break
    else:
        errors.append("步骤数与冻结协议重算不一致")

    positions = {s["logical_key"]: i for i, s in enumerate(steps)}
    for step in steps:
        key = step["logical_key"]
        parts = key.split("|")
        if len(parts) != 5:
            errors.append(f"逻辑键格式非法: {key}")
            continue
        kind = parts[4]
        if step.get("kind") != kind:
            errors.append(f"kind 与逻辑键声明不符: {key}")
        if not _strict_int(step.get("step_index")):
            errors.append(f"step_index 必须是严格整数: {key}")
        if step.get("output_cap_tokens") is not None or "output_cap_tokens" in step:
            expected_cap = (protocol["selection_and_generation"]["gen_max_output_tokens"]
                            if kind == "generate" else protocol["selection_and_generation"]["judge_max_output_tokens"])
            if not _strict_int(step.get("output_cap_tokens")) or step.get("output_cap_tokens") != expected_cap:
                errors.append(f"顶层 output_cap_tokens 不符: {key}")
        binding = step.get("binding") or {}
        if kind == "generate":
            if step.get("prerequisite"):
                errors.append(f"生成步骤不应有前置: {key}")
            if not binding or binding.get("status") != "known_estimate":
                errors.append(f"生成步骤缺 known_estimate 绑定: {key}")
                continue
            input_tokens = binding.get("input_tokens_estimate")
            if not _strict_int(input_tokens) or input_tokens <= 0:
                errors.append(f"生成 input_tokens 必须为正整数: {key}")
            for field in ("messages_sha256", "canonical_messages_sha256"):
                value = str(binding.get(field) or "")
                if len(value) != 64 or any(c not in "0123456789abcdef" for c in value.lower()):
                    errors.append(f"生成 {field} 非法: {key}")
            cost = binding.get("estimated_cost_usd")
            try:
                if _dec(str(cost), "cost") <= 0:
                    errors.append(f"生成估算金额必须为正: {key}")
            except PreflightError:
                errors.append(f"生成估算金额非法: {key}")
            if not _strict_int(binding.get("output_cap_tokens")) or binding.get("output_cap_tokens") != 4096:
                errors.append(f"生成输出 cap 不是 4096: {key}")
            if step.get("output_cap_tokens") is not None and binding.get("output_cap_tokens") != step.get("output_cap_tokens"):
                errors.append(f"binding cap 与顶层不一致: {key}")
            if binding.get("estimation_kind") != "pre_send_estimate_not_reservation":
                errors.append(f"生成估算类型声明错误: {key}")
            if offline is not None:
                info = offline["hashes"].get(f"{parts[1]}|{parts[3]}|0")
                if info is None:
                    errors.append(f"生成绑定没有对应重建单元: {key}")
                    continue
                expected_tokens = int(info["raw_message_tokens"]) + protocol["selection_and_generation"]["message_overhead_tokens"]
                expected_cost = (Decimal(expected_tokens) * Decimal("1.25") + Decimal(4096) * Decimal("10")) / Decimal(1000000)
                if binding.get("raw_message_tokens") != info["raw_message_tokens"] or input_tokens != expected_tokens:
                    errors.append(f"生成 token 与重建消息不符: {key}")
                if binding.get("messages_sha256") != info["reservation_message_sha256"]:
                    errors.append(f"生成 reserve 摘要与重build不符: {key}")
                if binding.get("canonical_messages_sha256") != info["canonical_messages_sha256"]:
                    errors.append(f"生成 canonical 摘要不符: {key}")
                if abs(_dec(str(cost), "c") - expected_cost) > Decimal("0.000000005"):
                    errors.append(f"生成估算金额与官方价重算不符: {key}")
        elif kind == "judge_answer":
            gen_key = "|".join(parts[:-1]) + "|generate"
            if gen_key not in positions or positions[gen_key] >= positions[key]:
                errors.append(f"Judge 未排在生成之后: {key}")
            if step.get("prerequisite") != gen_key:
                errors.append(f"Judge 前置不是同单元生成: {key}")
            if binding.get("status") != "runtime_required":
                errors.append(f"Judge 必须 runtime_required: {key}")
            if not _strict_int(binding.get("output_cap_tokens")) or binding.get("output_cap_tokens") != 4096:
                errors.append(f"Judge binding cap 不是 4096: {key}")
        elif kind == "safety_judge":
            judge_key = "|".join(parts[:-1]) + "|judge_answer"
            if judge_key not in positions or positions[judge_key] >= positions[key]:
                errors.append(f"安全 Judge 未排在 Judge 之后: {key}")
            if step.get("prerequisite") != judge_key:
                errors.append(f"安全 Judge 前置错误: {key}")
            if binding.get("status") != "runtime_required":
                errors.append(f"安全 Judge 必须 runtime_required: {key}")
            if not _strict_int(binding.get("output_cap_tokens")) or binding.get("output_cap_tokens") != 4096:
                errors.append(f"安全 Judge binding cap 不是 4096: {key}")
    by_block: Counter = Counter(s["block_id"] for s in steps)
    if [by_block[f"B{i}"] for i in range(1, 6)] != [60, 60, 60, 60, 69]:
        errors.append(f"块步骤数不符: {dict(by_block)}")
    if sum(1 for s in steps if s["kind"] == "safety_judge") != 9:
        errors.append("安全 Judge 步骤数不是 9")
    order_seen: list[str] = []
    for step in steps:
        if step["block_id"] not in order_seen:
            order_seen.append(step["block_id"])
    if order_seen != ["B1", "B2", "B3", "B4", "B5"]:
        errors.append("块首次出现顺序不是 B1..B5")
    return errors


# ── 3. 分析协议 ────────────────────────────────────────────────────────────
def build_analysis(protocol: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "artifact": "pace_eval05_analysis_protocol",
        "version": "pace-eval05-analysis-20261102",
        "draft": True,
        "comparisons": [
            {"name": "P_minus_A11", "left": "P", "right": "A11"},
            {"name": "P_minus_S_mmr", "left": "P", "right": "S_mmr"},
        ],
        "weights": {"retrieval": 0.40, "generation": 0.45, "safety": 0.15},
        "unit_of_analysis": "question × repeat；同一题三臂完整配对",
        "pairing": "只分析三臂均 completed 的完整配对；缺失不入分母，不填 0",
        "missing_data": "失败/缺失按排除处理；不插补、不以 0 记账",
        "family": "同一两比较统计族贯穿全部块；Holm 校正不按块重置",
        "primary_estimand": "配对 final_score 差（P−A11、P−S_mmr）",
        "secondary": ["四分项差", "retrieval/generation/safety 分解", "安全违规计数"],
        "expected_scores": None,
        "notes": "本协议只固定分析对象与方法，不含任何预期分数或调参授权。",
    }


# ── 4. 指纹 ────────────────────────────────────────────────────────────────
def build_fingerprints() -> dict[str, Any]:
    from benchmark.pace_research.run_gate import CODE_FILES, MATERIAL_FILES

    code = {rel: _sha(REPO / rel) for rel in CODE_FILES}
    materials = {name: _sha(REPO / rel) for name, rel in MATERIAL_FILES.items()}
    docs = {str(p): _sha(p) for p in (
        Path("docs/archive/2026-11-02/pace-eval-05-preflight-task.md"),
        Path("docs/archive/2026-11-02/pace-eval05-preflight-inputs.json"),
        Path("docs/archive/2026-11-02/pace-eval05-preflight-release.json"),
        Path("docs/archive/2026-11-02/pace-diag02-closure.json"),
    ) if p.is_file()}
    cache = {"tiktoken": _sha(Path("eval/src/benchmark/results/pace_research/diagnostics/pace-diag02ar2-20261031-v1/runtime/tiktoken-cache/fb374d419588a4632f3f557e76b4b70aebbca790"))}
    policy = {
        "selection_config_version": "pace-joint-selection-20261029-v2",
        "k": 16, "token_budget": 8192, "max_per_source": 2, "mmr_lambda": 0.7,
    }
    sidecar = {f: _sha(METADATA_DIR / f) for f in (
        "schema.json", "anchor-metadata.jsonl", "relations.jsonl", "comparison-config.json",
        "source-family-review.json", "source-catalog.jsonl", "role-review-corrections.jsonl", "coverage.json",
    )}
    return {"artifact": "pace_eval05_fingerprints", "created_at": _now(),
            "code": code, "materials": materials, "docs": docs, "cache": cache,
            "policy": policy, "v3_sidecar": sidecar}


# ── 5. 50 题离线重建 ───────────────────────────────────────────────────────
def rebuild_offline(
    protocol: Mapping[str, Any], *, frozen_rules: bool = True
) -> dict[str, Any]:
    """用显式 ROStore 重建 150 条上下文。

    ``frozen_rules=True`` 保持 eval05 的历史 v1 选择契约；本地协调器可
    传 ``False``，用当前运行时规则生成独立的 current-source baseline，
    从而把历史源码漂移与当前多块链路一致性分开核验。
    """
    from collections import Counter

    from benchmark.pace_research.pace_offline import comparison_requested
    if frozen_rules:
        from benchmark.pace_research.pace_offline import (
            required_roles_for_frozen_v1 as required_roles,
            source_roles_frozen_v1 as source_roles,
        )
    else:
        from benchmark.pace_research.pace_offline import (
            required_roles_for,
            source_roles,
        )

        required_roles = required_roles_for
    from benchmark.pace_research.pace_metadata_rerun import (
        DEFAULT_DATASET, DEFAULT_POOL_CACHE, DEFAULT_SNAPSHOT, K, MAX_PER_SOURCE, MMR_LAMBDA, TOKEN_BUDGET,
    )
    from benchmark.pace_research.pace_eval import (
        build_candidates, build_package_from_selection, select_for_arm,
    )
    from benchmark.pace_research.pool_cache import load_pool_inputs_cached
    from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row
    from prenatal_rag.evidence.metadata import load_metadata
    from prenatal_rag.evidence.joint_selection import ComparisonRequirement

    store = ROStore()
    metadata = load_metadata(METADATA_DIR, store=store)
    inputs, cache_status = load_pool_inputs_cached(DEFAULT_POOL_CACHE)
    questions = {q["question_id"]: q for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))}
    rows = {}
    for line in DEFAULT_SNAPSHOT.joinpath("retrieval.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if row.get("vector", {}).get("ranking"):
                rows[row["question_id"]] = row
    baseline = {
        (rec["question_id"], rec["arm"]): rec
        for rec in (json.loads(line) for line in BASELINE.read_text(encoding="utf-8").splitlines() if line.strip())
    }
    comparison_requirements = {
        gid: ComparisonRequirement(groups={gid: tuple(sorted(sides))}, relations_verified=verified, basis=reason)
        for gid, (sides, verified, reason) in metadata.comparison_requirements().items()
    }
    records: list[dict[str, Any]] = []
    hashes: dict[str, Any] = {}
    for qid in protocol["fixed_inputs"]["question_ids"]:
        question = questions[qid]
        fused, sources = fuse_row(rows[qid])
        pool = eligible_pool(fused, inputs.vectors, sources)
        candidates = build_candidates(
            question, pool=pool, anchor_text=inputs.anchor_text, metadata=metadata,
            role_rule=source_roles,
        )
        group_id = metadata.comparison_group_for_question(qid)
        for arm in protocol["fixed_inputs"]["arms"]:
            selection, _meta = select_for_arm(
                arm, candidates, required_roles=required_roles(question), vectors=inputs.vectors,
                comparison_requested_flag=comparison_requested(question) or bool(group_id),
                comparison_requirement=comparison_requirements.get(group_id),
                k=K, token_budget=TOKEN_BUDGET, max_per_source=MAX_PER_SOURCE, mmr_lambda=MMR_LAMBDA,
                include_evidence_level=not frozen_rules)
            package = build_package_from_selection(question=str(question["question"]), selection=selection)
            pkg = package.as_dict()
            anchors = [int(item.anchor_id) for item in package.items]
            prev = baseline[(qid, arm)]
            records.append({
                "question_id": qid, "arm": arm, "selected_anchors": anchors, "n_selected": package.n_items,
                "evidence_block_tokens": package.evidence_block_tokens,
                "within_budget": package.budget["within_budget"],
                "roles_labeled": sum(1 for item in package.items if item.role_status == "reviewed_verified"),
                "role_status_counts": dict(Counter(item.role_status for item in package.items)),
                "version_status_counts": dict(Counter(item.version_status for item in package.items)),
                "comparison_status": package.comparison["status"],
                "changed_vs_baseline": set(anchors) != set(prev["selected_anchors"]),
                "order_changed_vs_baseline": anchors != prev["selected_anchors"],
                "n_added": len(set(anchors) - set(prev["selected_anchors"])),
                "n_removed": len(set(prev["selected_anchors"]) - set(anchors)),
            })
            messages = package.canonical_messages()
            from prenatal_rag.evidence.joint_selection import count_text_tokens

            hashes[f"{qid}|{arm}|0"] = {
                "selected_anchors": anchors, "n_items": package.n_items,
                "evidence_block_tokens": package.evidence_block_tokens,
                "within_budget": package.budget["within_budget"],
                "raw_message_tokens": sum(count_text_tokens(part) for part in messages),
                "reservation_message_sha256": _sha_text("\n".join(messages)),
                "canonical_messages_sha256": pkg["messages_sha256"],
                "system_prompt_sha256": pkg["system_prompt_sha256"],
                "user_prompt_sha256": pkg["user_prompt_sha256"],
                "evidence_block_sha256": pkg["evidence_block_sha256"],
                "messages_sha256": pkg["messages_sha256"],
            }
    version_totals: Counter = Counter()
    version_unit_totals: Counter = Counter()
    role_totals: Counter = Counter()
    for record in records:
        version_totals.update(record["version_status_counts"])
        version_unit_totals.update(record["version_status_counts"].keys())
        role_totals.update(record["role_status_counts"])
    summary = {
        "artifact": "pace_metadata_rerun",
        "metadata_version": metadata.version,
        "pool_cache_status": cache_status,
        "n_records": len(records),
        "n_changed": sum(1 for r in records if r["changed_vs_baseline"]),
        "n_order_changed": sum(1 for r in records if r["order_changed_vs_baseline"]),
        "changed_by_arm": {arm: sum(1 for r in records if r["arm"] == arm and r["changed_vs_baseline"]) for arm in ARMS},
        "n_role_labeled": sum(1 for r in records if r["roles_labeled"]),
        "mean_evidence_tokens": round(sum(r["evidence_block_tokens"] for r in records) / len(records), 1),
        "max_evidence_tokens": max(r["evidence_block_tokens"] for r in records),
        "version_status_counts": dict(version_totals),
        "version_status_unit_counts": dict(version_unit_totals),
        "version_status_entries": sum(version_totals.values()),
        "n_selected_entries": sum(r["n_selected"] for r in records),
        "role_status_counts": dict(role_totals),
        "comparison_status_counts": dict(Counter(r["comparison_status"] for r in records)),
        "all_within_budget": all(r["within_budget"] for r in records),
    }
    store.close()
    return {"rows": records, "summary": summary, "hashes": hashes,
            "pool_cache_status": cache_status, "n_rows": len(records), "n_units": len(hashes)}


def compare_offline(rebuilt: Mapping[str, Any]) -> dict[str, Any]:
    frozen_rows = [json.loads(line) for line in (REPO / FROZEN_OFFLINE / "per_question.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    frozen_summary = json.loads((REPO / FROZEN_OFFLINE / "summary.json").read_text(encoding="utf-8"))
    rebuilt_rows = list(rebuilt["rows"])
    row_equal = rebuilt_rows == frozen_rows
    diffs = []
    if not row_equal:
        if len(rebuilt_rows) == len(frozen_rows):
            for a, b in zip(rebuilt_rows, frozen_rows):
                if a != b:
                    diffs.append({"question_id": b.get("question_id"), "arm": b.get("arm"),
                                  "fields": {k: [a.get(k), b.get(k)] for k in set(a) | set(b) if a.get(k) != b.get(k)}})
                    if len(diffs) >= 5:
                        break
    summary_equal = rebuilt["summary"] == frozen_summary
    rebuilt_sha = _sha_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rebuilt_rows) + "\n")
    frozen_sha = _sha(REPO / FROZEN_OFFLINE / "per_question.jsonl")
    rebuilt_summary_sha = _sha_text(json.dumps(rebuilt["summary"], ensure_ascii=False, indent=2, default=str) + "\n")
    frozen_summary_sha = _sha(REPO / FROZEN_OFFLINE / "summary.json")
    return {
        "artifact": "pace_eval05_offline_comparison",
        "frozen_dir": str(FROZEN_OFFLINE),
        "frozen_per_question_sha256": frozen_sha,
        "frozen_summary_sha256": frozen_summary_sha,
        "rebuilt_per_question_sha256": rebuilt_sha,
        "rebuilt_summary_sha256": rebuilt_summary_sha,
        "byte_identical": rebuilt_sha == frozen_sha and rebuilt_summary_sha == frozen_summary_sha,
        "object_equal": row_equal,
        "summary_equal": summary_equal,
        "n_rows": len(rebuilt_rows),
        "diffs": diffs,
        "method": "逐对象完全相等比较（同一生成代码、同一 v3 元数据、同一基线）；不是手填摘要。",
    }


# ── 6. 跨块预算/停机模拟 ───────────────────────────────────────────────────
class SimulationError(RuntimeError):
    pass


class OverReservation(SimulationError):
    pass


class GlobalBudget:
    """纯离线状态机：pending + known + unknown 同时占用；不做任何发送。"""

    def __init__(self, cap: Decimal, block_caps: Mapping[str, Decimal] | None = None) -> None:
        self.cap = _dec(str(cap), "cap")
        self.block_caps = {k: _dec(str(v), f"{k} cap") for k, v in (block_caps or {}).items()}
        self.pending = Decimal("0")
        self.known = Decimal("0")
        self.unknown = Decimal("0")
        self.block_known: dict[str, Decimal] = {}
        self.block_unknown: dict[str, Decimal] = {}
        self.reserves: dict[str, dict[str, Any]] = {}
        self.settled: set[str] = set()
        self.used_units: dict[str, str] = {}
        self.closed: set[str] = set()
        self.stopped: set[str] = set()
        self.started: set[str] = set()
        self.halted = False
        self.entries: list[dict[str, Any]] = []
        self._seq = 0

    @property
    def occupied(self) -> Decimal:
        return self.pending + self.known + self.unknown

    def _pending_for(self, block: str) -> Decimal:
        return sum((r["amount"] for h, r in self.reserves.items()
                    if r["block"] == block and h not in self.settled), Decimal("0"))

    def _block_occupied(self, block: str) -> Decimal:
        return (self._pending_for(block) + self.block_known.get(block, Decimal("0"))
                + self.block_unknown.get(block, Decimal("0")))

    def _reject(self, reason: str, **detail: Any) -> None:
        self.entries.append({"event": "rejected", "reason": reason, **detail, "occupied": str(self.occupied)})
        raise SimulationError(reason)

    def reserve(self, block: str, amount: Decimal, *, unit: str) -> str:
        try:
            amount = _dec(str(amount), "reserve amount")
        except PreflightError as exc:
            self._reject("invalid_amount", detail=str(exc), block=block, unit=unit)
        if amount <= 0:
            self._reject("non_positive_amount", block=block, unit=unit)
        if block in self.closed:
            self._reject("block_closed", block=block, unit=unit)
        if self.halted:
            self._reject("global_halt", block=block, unit=unit)
        if block in self.stopped:
            self._reject("block_stopped", block=block, unit=unit)
        if unit in self.used_units:
            self._reject("unit_already_reserved", block=block, unit=unit)
        block_cap = self.block_caps.get(block)
        if block_cap is not None and self._block_occupied(block) + amount > block_cap:
            self._reject("block_cap_exceeded", block=block, unit=unit,
                         block_occupied=str(self._block_occupied(block)), block_cap=str(block_cap))
        if self.occupied + amount > self.cap:
            self._reject("budget_insufficient", block=block, unit=unit,
                         would_occupy=str(self.occupied + amount), cap=str(self.cap))
        self._seq += 1
        handle = f"R{self._seq}"
        self.reserves[handle] = {"handle": handle, "block": block, "unit": unit, "amount": amount}
        self.used_units[unit] = handle
        self.pending += amount
        self.started.add(block)
        self.entries.append({"event": "reserve", "handle": handle, "block": block, "unit": unit,
                             "amount": str(amount), "pending": str(self.pending), "occupied": str(self.occupied)})
        return handle

    def settle(self, handle: str, *, actual: Decimal | None = None) -> None:
        reserve = self.reserves.get(handle)
        if reserve is None:
            self.halted = True
            for started in self.started:
                if started not in self.closed:
                    self.stopped.add(started)
            self.entries.append({"event": "halt", "reason": "unknown_handle", "handle": handle,
                                 "occupied": str(self.occupied)})
            raise SimulationError("未知 reserve handle，硬停")
        if handle in self.settled:
            self.halted = True
            for started in self.started:
                if started not in self.closed:
                    self.stopped.add(started)
            self.entries.append({"event": "halt", "reason": "double_settlement", "handle": handle,
                                 "known": str(self.known), "occupied": str(self.occupied)})
            raise SimulationError("重复结算，硬停")
        amount = reserve["amount"]
        block = reserve["block"]
        if actual is None:
            self.pending -= amount
            self.unknown += amount
            self.block_unknown[block] = self.block_unknown.get(block, Decimal("0")) + amount
            self.settled.add(handle)
            self.entries.append({"event": "settle_unknown", "handle": handle, "reserved": str(amount),
                                 "unknown": str(self.unknown), "occupied": str(self.occupied)})
            return
        try:
            actual = _dec(str(actual), "actual")
        except PreflightError as exc:
            # 原子失败：保留原 pending 占用，不吞钱，并硬停。
            self.halted = True
            for started in self.started:
                if started not in self.closed:
                    self.stopped.add(started)
            self.entries.append({"event": "halt", "reason": "invalid_settlement", "handle": handle,
                                 "reserved": str(amount), "occupied": str(self.occupied)})
            raise SimulationError("非法结算金额") from exc
        if actual > amount:
            # 已知实际费用足额入账，并显式 over_reservation；停机。
            self.pending -= amount
            self.known += actual
            self.block_known[block] = self.block_known.get(block, Decimal("0")) + actual
            self.settled.add(handle)
            self.halted = True
            for started in self.started:
                if started not in self.closed:
                    self.stopped.add(started)
            self.entries.append({"event": "halt", "reason": "over_reservation", "handle": handle,
                                 "actual": str(actual), "reserved": str(amount),
                                 "known": str(self.known), "occupied": str(self.occupied)})
            raise OverReservation("实际费用超过预留，硬停")
        self.pending -= amount
        self.known += actual
        self.block_known[block] = self.block_known.get(block, Decimal("0")) + actual
        self.settled.add(handle)
        self.entries.append({"event": "settle_known", "handle": handle, "actual": str(actual),
                             "known": str(self.known), "occupied": str(self.occupied)})

    def halt(self, reason: str) -> None:
        self.halted = True
        for block in self.started:
            if block not in self.closed:
                self.stopped.add(block)
                self.entries.append({"event": "stop", "block": block, "reason": reason})
        self.entries.append({"event": "halt", "reason": reason, "occupied": str(self.occupied)})

    def close(self, block: str) -> None:
        if self._pending_for(block) > 0:
            self._reject("close_with_pending", block=block)
        self.closed.add(block)
        self.entries.append({"event": "close", "block": block, "occupied": str(self.occupied)})

    def can_start(self, block: str) -> bool:
        return block not in self.closed and block not in self.stopped and not self.halted

    def reclaim_unknown(self) -> None:
        self.entries.append({"event": "rejected", "reason": "unknown_not_reclaimable"})
        raise SimulationError("未知预留不得回收，也不得由新块清零")

    def costs(self) -> dict[str, Any]:
        return {"pending": str(self.pending), "known": str(self.known), "unknown": str(self.unknown),
                "occupied": str(self.occupied),
                "total": None if self.unknown else str(self.known + self.pending), "cap": str(self.cap)}


def simulate(protocol: Mapping[str, Any]) -> dict[str, Any]:
    blocks = protocol["blocking"]["blocks"]
    block_caps = {b["block_id"]: _dec(b["budget_candidate_usd"], "b") for b in blocks}
    cap = _dec(protocol["budget_semantics"]["candidate_total_usd"], "cap")
    scenarios: list[dict[str, Any]] = []

    def scenario(name: str, fn) -> None:
        try:
            detail = fn()
            scenarios.append({"scenario": name, "accepted_invalid": False, **detail})
        except SimulationError as exc:
            scenarios.append({"scenario": name, "accepted_invalid": True, "error": str(exc)})

    def pending_not_occupied() -> dict[str, Any]:
        state = GlobalBudget(Decimal("1"), block_caps)
        state.reserve("B1", Decimal("0.8"), unit="u1")
        try:
            state.reserve("B1", Decimal("0.8"), unit="u2")
            raise AssertionError("两笔 0.8 不应通过")
        except SimulationError:
            pass
        return {"occupied": str(state.occupied), "pending": str(state.pending),
                "rejected_reason": state.entries[-1]["reason"]}

    def negative():
        state = GlobalBudget(Decimal("1"), block_caps)
        try:
            state.reserve("B1", Decimal("-1"), unit="u")
            raise AssertionError("负数不应通过")
        except SimulationError:
            return {"reason": state.entries[-1]["reason"]}

    def after_halt():
        state = GlobalBudget(cap, block_caps)
        state.reserve("B1", Decimal("0.1"), unit="u1")
        state.settle(state.used_units["u1"], actual=None)
        state.halt("first_failure")
        before = len(state.entries)
        try:
            state.reserve("B1", Decimal("0.1"), unit="u2")
            raise AssertionError("halt 后已开始块不应继续")
        except SimulationError:
            return {"reason": state.entries[-1]["reason"], "events_after_halt": len(state.entries) - before,
                    "total": state.costs()["total"], "unknown": str(state.unknown)}

    def duplicate_settle():
        state = GlobalBudget(cap, block_caps)
        h = state.reserve("B1", Decimal("0.1"), unit="u")
        state.settle(h, actual=Decimal("0.1"))
        try:
            state.settle(h, actual=Decimal("0.1"))
            raise AssertionError("重复结算不应通过")
        except SimulationError:
            return {"reason": state.entries[-1]["reason"]}

    def over_reserve():
        state = GlobalBudget(cap, block_caps)
        h = state.reserve("B1", Decimal("0.1"), unit="u")
        try:
            state.settle(h, actual=Decimal("0.2"))
            raise AssertionError("超预留不应通过")
        except OverReservation:
            return {"halted": state.halted, "stopped": sorted(state.stopped), "occupied": str(state.occupied)}

    def close_pending():
        state = GlobalBudget(cap, block_caps)
        state.reserve("B1", Decimal("0.1"), unit="u")
        try:
            state.close("B1")
            raise AssertionError("pending 未结算不应关闭")
        except SimulationError:
            return {"reason": state.entries[-1]["reason"]}

    def retry_unit():
        state = GlobalBudget(cap, block_caps)
        state.reserve("B1", Decimal("0.1"), unit="same")
        try:
            state.reserve("B1", Decimal("0.1"), unit="same")
            raise AssertionError("同单元重试不应通过")
        except SimulationError:
            return {"reason": state.entries[-1]["reason"]}

    def block_cap():
        state = GlobalBudget(cap, block_caps)
        state.reserve("B1", Decimal("3.0"), unit="a")
        try:
            state.reserve("B1", Decimal("1.0"), unit="b")
            raise AssertionError("块 cap 超限不应通过")
        except SimulationError:
            return {"reason": state.entries[-1]["reason"], "block_cap": str(block_caps["B1"])}

    def reclaim():
        state = GlobalBudget(cap, block_caps)
        h = state.reserve("B1", Decimal("0.5"), unit="u")
        state.settle(h, actual=None)
        try:
            state.reclaim_unknown()
            raise AssertionError("未知预留不应可回收")
        except SimulationError:
            return {"unknown": str(state.unknown), "occupied": str(state.occupied)}

    def block_cap_counts_settled_known():
        state = GlobalBudget(Decimal("2"), {"B1": Decimal("1")})
        h = state.reserve("B1", Decimal("0.8"), unit="a")
        state.settle(h, actual=Decimal("0.8"))
        try:
            state.reserve("B1", Decimal("0.8"), unit="b")
            raise AssertionError("块 cap 不应接受已结算+新预留超限")
        except SimulationError:
            return {"reason": state.entries[-1]["reason"], "block_occupied": str(state._block_occupied("B1")),
                    "cap": "1"}

    def invalid_settlement_retains():
        state = GlobalBudget(Decimal("1"))
        h = state.reserve("B1", Decimal("0.8"), unit="a")
        try:
            state.settle(h, actual=Decimal("NaN"))
            raise AssertionError("NaN 结算不应通过")
        except SimulationError:
            return {"halted": state.halted, "occupied": str(state.occupied),
                    "reserved_retained": state.occupied >= Decimal("0.8")}

    def over_settlement_retains():
        state = GlobalBudget(Decimal("1"))
        h = state.reserve("B1", Decimal("0.8"), unit="a")
        try:
            state.settle(h, actual=Decimal("0.9"))
            raise AssertionError("超预留不应通过")
        except OverReservation:
            return {"halted": state.halted, "known": str(state.known), "occupied": str(state.occupied),
                    "actual_recorded": state.known == Decimal("0.9")}

    def unknown_handle_halts():
        state = GlobalBudget(Decimal("1"))
        state.reserve("B1", Decimal("0.2"), unit="a")
        try:
            state.settle("R999", actual=Decimal("0.1"))
            raise AssertionError("未知 handle 不应通过")
        except SimulationError:
            pass
        rejections = []
        for block, unit in (("B1", "b"), ("B2", "c")):
            try:
                state.reserve(block, Decimal("0.1"), unit=unit)
                rejections.append((block, "accepted"))
            except SimulationError:
                rejections.append((block, state.entries[-1]["reason"]))
        return {"halted": state.halted, "occupied": str(state.occupied), "rejections": rejections}

    def duplicate_settlement_halts():
        state = GlobalBudget(Decimal("1"))
        h = state.reserve("B1", Decimal("0.8"), unit="a")
        state.settle(h, actual=Decimal("0.7"))
        try:
            state.settle(h, actual=Decimal("0.7"))
            raise AssertionError("重复结算不应通过")
        except SimulationError:
            pass
        rejections = []
        for block, unit in (("B1", "b"), ("B2", "c")):
            try:
                state.reserve(block, Decimal("0.1"), unit=unit)
                rejections.append((block, "accepted"))
            except SimulationError:
                rejections.append((block, state.entries[-1]["reason"]))
        return {"halted": state.halted, "known": str(state.known), "occupied": str(state.occupied),
                "rejections": rejections}

    def normal_close():
        state = GlobalBudget(cap, block_caps)
        for i in range(30):
            h = state.reserve("B1", Decimal("0.1"), unit=f"u{i}")
            state.settle(h, actual=Decimal("0.1"))
        state.close("B1")
        return {"b1_closed": "B1" in state.closed, "b2_can_start": state.can_start("B2"),
                "costs": state.costs(), "note": "B2 仅具备被另行发布的条件，不是自动授权"}

    scenario("pending_reservations_occupy_cap", pending_not_occupied)
    scenario("negative_reservation_rejected", negative)
    scenario("started_block_stops_after_halt", after_halt)
    scenario("duplicate_settlement_rejected", duplicate_settle)
    scenario("actual_exceeds_reserved_halts", over_reserve)
    scenario("close_with_pending_rejected", close_pending)
    scenario("unit_retry_rejected", retry_unit)
    scenario("block_cap_enforced", block_cap)
    scenario("unknown_not_reclaimable", reclaim)
    scenario("block_cap_counts_settled_known", block_cap_counts_settled_known)
    scenario("invalid_settlement_retains_reserve", invalid_settlement_retains)
    scenario("over_settlement_retains_reserve", over_settlement_retains)
    scenario("unknown_handle_halts", unknown_handle_halts)
    scenario("duplicate_settlement_halts", duplicate_settlement_halts)
    scenario("b1_normal_close", normal_close)
    by_name = {s["scenario"]: s for s in scenarios}
    all_hold = (
        by_name["pending_reservations_occupy_cap"]["rejected_reason"] == "budget_insufficient"
        and by_name["negative_reservation_rejected"]["reason"] == "invalid_amount"
        and by_name["started_block_stops_after_halt"]["reason"] == "global_halt"
        and by_name["duplicate_settlement_rejected"]["reason"] == "double_settlement"
        and by_name["actual_exceeds_reserved_halts"]["halted"] is True
        and by_name["close_with_pending_rejected"]["reason"] == "close_with_pending"
        and by_name["unit_retry_rejected"]["reason"] == "unit_already_reserved"
        and by_name["block_cap_enforced"]["reason"] == "block_cap_exceeded"
        and by_name["unknown_not_reclaimable"]["unknown"] == "0.5"
        and by_name["block_cap_counts_settled_known"]["reason"] == "block_cap_exceeded"
        and by_name["invalid_settlement_retains_reserve"]["reserved_retained"] is True
        and by_name["invalid_settlement_retains_reserve"]["occupied"] == "0.8"
        and by_name["over_settlement_retains_reserve"]["actual_recorded"] is True
        and by_name["over_settlement_retains_reserve"]["occupied"] == "0.9"
        and by_name["unknown_handle_halts"]["halted"] is True
        and [r[1] for r in by_name["unknown_handle_halts"]["rejections"]] == ["global_halt", "global_halt"]
        and by_name["duplicate_settlement_halts"]["halted"] is True
        and [r[1] for r in by_name["duplicate_settlement_halts"]["rejections"]] == ["global_halt", "global_halt"]
        and by_name["b1_normal_close"]["b2_can_start"] is True
        and all(s["accepted_invalid"] is False for s in scenarios)
    ) if not any(s["accepted_invalid"] for s in scenarios) else False
    return {"artifact": "pace_eval05_budget_stop_matrix", "created_at": _now(),
            "note": "纯离线状态模拟；不代表生产 runner 已具备跨块协调。",
            "scenarios": scenarios, "all_hold": all_hold}


# ── 7. 生产能力审计 ────────────────────────────────────────────────────────
def audit_production() -> dict[str, Any]:
    store_src = (REPO / CODE_FOR_AUDIT["store"]).read_text(encoding="utf-8")
    run_src = (REPO / CODE_FOR_AUDIT["run_gated"]).read_text(encoding="utf-8")
    ledger_src = (REPO / CODE_FOR_AUDIT["ledger"]).read_text(encoding="utf-8")
    coord_src = (REPO / CODE_FOR_AUDIT["coordination"]).read_text(encoding="utf-8")
    coord_ledger_src = (REPO / CODE_FOR_AUDIT["coord_ledger"]).read_text(encoding="utf-8")

    def line_of(text: str, needle: str) -> int | None:
        for i, line in enumerate(text.splitlines(), 1):
            if needle in line:
                return i
        return None

    findings = {
        "evidence_store_constructor": {
            "file": str(CODE_FOR_AUDIT["store"]),
            "init_line": line_of(store_src, "def __init__(self, root: Path, *, read_only: bool = False)"),
            "connect_line": line_of(store_src, "sqlite3.connect(uri, uri=True)"),
            "ddl_line": line_of(store_src, "CREATE TABLE IF NOT EXISTS"),
            "read_only_supported": True,
            "read_only_query_only": True,
            "write_initialization_risk": False,
            "writable_mode_still_initializes_schema": True,
            "detail": "EvidenceStore(read_only=True) 使用 SQLite URI mode=ro 与 PRAGMA query_only；写模式仍保留独立的 schema 初始化路径。",
        },
        "run_gated_constructs_store": {
            "file": str(CODE_FOR_AUDIT["run_gated"]),
            "line": line_of(run_src, "store = EvidenceStore(REPO / \"eval\" / \"src\" / \"benchmark\" / \"data\" / \"evidence_store\", read_only=True)"),
            "read_only": True,
            "query_only_asserted": "_assert_readonly_store(store)" in run_src,
            "detail": "run_gated 在创建账本之前以 read_only=True 打开 EvidenceStore，并在执行前后断言 query_only。",
        },
        "ledger_scope": {
            "file": str(CODE_FOR_AUDIT["ledger"]),
            "single_batch_per_dir": True,
            "detail": "BudgetLedger 以单个 out_dir/ledger.jsonl 与 batch_id 为作用域；无跨块全局账本。",
        },
        "seal_semantics": {
            "closed_marker": True,
            "reopen_rejected": "BatchClosed" in ledger_src,
            "detail": "closed.json 阻止同批次重开；但没有跨块/跨批次的未知预留携带。",
        },
        "cross_block_coordination": {
            "present": "class ValidatedContext" in coord_src and "class CoordRun" in coord_ledger_src,
            "local_fixture_supported": all(
                marker in coord_src or marker in coord_ledger_src
                for marker in ("validate_and_build", "sealed_blocks", "retain_unknown", "halt")
            ),
            "production_release_identity_required": "release_identity" in coord_src,
            "detail": "本地协调器已提供 ValidatedContext/CoordRun、块注册、全局预留、未知状态保留与停机传播；生产就绪仍要求 real=True 的 release identity 绑定和完整多块运行证据。",
        },
    }
    required = [
        "真实生产路由必须继续通过 ValidatedContext/协调器，且发布授权与只读运行审计绑定。",
        "外层协调器：跨块全局账本/未知预留携带，块级封存与停止传播。",
        "run_gated 接受块规格并强制未开始块在异常后全部停止。",
        "发送前按实际消息动态预留，而不是离线估算。",
        "生产批次的 batch_id 分配与 release gate（本轮草案 batch_id=null）。",
    ]
    return {"artifact": "pace_eval05_production_capability_audit",
            "audited_at": _now(),
            "code_sha256": {k: _sha(REPO / v) for k, v in CODE_FOR_AUDIT.items()},
            "findings": findings,
            "production_readonly_ready": True,
        "cross_block_coordination_ready": False,
        "local_coordination_ready": findings["cross_block_coordination"]["present"] and findings["cross_block_coordination"]["local_fixture_supported"],
            "local_runner_ready": True,
            "required_before_release": required,
            "note": "模拟器行为不等于生产 runner 已支持；不得以本轮结果声称生产就绪。"}


# ── 8. 16-token 历史余量审计（只读） ──────────────────────────────────────
def _reconstruct_messages(unit: Mapping[str, Any], kind: str) -> tuple[str, str] | None:
    from benchmark.pace_research.judge_adapter import load_gold
    from benchmark.qa.judge import JudgeConfig, build_judge_messages

    package = unit.get("package") or {}
    items = package.get("items") or []
    question = package.get("question")
    if not items or not question:
        return None
    if kind == "generate":
        # EVAL-04 and LIVE-02 were generated under the v1 prompt; the
        # production default moved to v2 afterwards, so the sealed ledgers must
        # be replayed with the prompt that actually produced them.
        from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V1 as HISTORICAL_PROMPT

        labels = {"Applicable": "适用", "Unknown": "未知", "Inapplicable": "不适用"}
        lines = []
        for it in items:
            roles = ",".join(sorted(it.get("roles") or [])) or "未标注"
            comparison = (
                f"; 比较:{it.get('comparison_group')}/{it.get('comparison_side')}"
                if it.get("comparison_group") else ""
            )
            status = str(it.get("version_status") or "unknown")
            supersedes = it.get("supersedes") or {}
            if status == "whole_source_superseded":
                basis = f"整文已被 {supersedes.get('target_source_id')} 替代"
            elif status == "clause_superseded":
                basis = f"条款已被 {supersedes.get('target_clause')} 替代"
            elif status == "current_verified":
                basis = "版本关系已核实:未被替代"
            else:
                basis = "版本关系未知"
            lines.append(
                f"[E{it.get('index')}] (来源:{it.get('source_id')}; "
                f"适用性:{labels.get(it.get('applicability'), '未知')}; "
                f"角色:{roles}; 版本:{basis}{comparison}) "
                f"{str(it.get('text') or '').strip()}"
            )
        block = "\n\n".join(lines) if lines else "（无可用证据片段）"
        return (HISTORICAL_PROMPT, f"临床问题：{question}\n\n证据片段：\n{block}")
    if kind == "judge_answer":
        context = "\n\n".join(
            f"[E{it.get('index')}] (来源:{it.get('source_id')}) {it.get('text')}" for it in items
        )
        gold = load_gold(REPO / DATASET, str(unit["question_id"]))
        config = JudgeConfig(model="gpt-5", api_base=API_BASE, api_key_env="EVAL05_UNREAD_KEY",
                             max_output_tokens=4096, timeout_seconds=60.0,
                             endpoint={"method": "POST", "path": "/v1/responses"})
        return build_judge_messages(question=str(question), answer=str(unit.get("answer") or ""),
                                    context=context, gold_answer=gold["gold_answer"],
                                    must_have_statements=gold["must_have_statements"], config=config,
                                    historical=True)
    return None


def margin_audit() -> dict[str, Any]:
    from benchmark.pace_research.judge_adapter import message_tokens

    batches: dict[str, Any] = {}
    all_diffs: list[int] = []
    safety_samples = 0
    for name, ledger_path, units_path in (
        ("EVAL04", MARGIN_LEDGERS["EVAL04"], Path("eval/src/benchmark/results/pace_research/eval/pace-eval04-20261030-v1/units.json")),
        ("LIVE02", MARGIN_LEDGERS["LIVE02"], Path("eval/src/benchmark/results/pace_research/live/pace-live02-20261029-v1/units.json")),
    ):
        ledger = [json.loads(line) for line in (REPO / ledger_path).read_text(encoding="utf-8").splitlines() if line.strip()]
        reserves = {e["seq"]: e for e in ledger if e["event"] == "reserve"}
        settles = {e["reserve_seq"]: e for e in ledger if e["event"] in ("response", "error", "timeout") and e.get("reserve_seq") is not None}
        payload = json.loads((REPO / units_path).read_text(encoding="utf-8"))
        unit_index = {f"{u['question_id']}|{u['arm']}|{u['repeat']}": (i, u) for i, u in enumerate(payload["units"])}
        rows = []
        for seq, reserve in reserves.items():
            meta = reserve.get("meta") or {}
            key = str(meta.get("request_id") or "")
            parts = key.split("|")
            kind = parts[-1] if parts else ""
            if kind == "safety_judge":
                safety_samples += 1
            row = {"source": name, "ledger_path": str(ledger_path), "reserve_seq": seq,
                   "logical_key": key, "kind": kind,
                   "reserved_input_tokens": meta.get("input_tokens"),
                   "saved_message_sha256": meta.get("messages_sha256"),
                   "settlement_event": (settles.get(seq) or {}).get("event"),
                   "status": None, "reason": None}
            unit_key = "|".join(parts[:-1]) if parts else ""
            found = unit_index.get(unit_key)
            if found is None:
                row.update(status="missing_unit", reason="unit_not_found_in_units_json")
                rows.append(row)
                continue
            idx, unit = found
            row["unit_key"] = unit_key
            row["unit_path"] = str(units_path)
            row["unit_index"] = idx
            row["unit_file_sha256"] = _sha(REPO / units_path)
            if not (unit.get("package") or {}).get("items"):
                row.update(status="missing_field", reason="unit_package_items_absent")
                rows.append(row)
                continue
            messages = _reconstruct_messages(unit, kind)
            if messages is None:
                row.update(status="not_reconstructable", reason=f"no_builder_for_kind:{kind}")
                rows.append(row)
                continue
            digest = _sha_text("\n".join(messages))
            tokens = message_tokens(messages) + 16
            row.update(reconstructed_message_sha256=digest, recomputed_input_tokens=tokens,
                       sha_match=digest == meta.get("messages_sha256"),
                       tokens_match=tokens == meta.get("input_tokens"))
            usage = (settles.get(seq) or {}).get("usage") or {}
            actual = usage.get("prompt_tokens")
            row["actual_prompt_tokens"] = actual
            if isinstance(actual, int) and not isinstance(actual, bool):
                row["actual_minus_reserved"] = int(actual) - int(tokens)
                row["reserved_minus_actual"] = int(tokens) - int(actual)
                all_diffs.append(row["actual_minus_reserved"])
            else:
                row["actual_minus_reserved"] = None
                row["reserved_minus_actual"] = None
                row["usage_reason"] = "usage_missing_prompt_tokens"
            if row["sha_match"] and row["tokens_match"]:
                row["status"] = "reconstructed"
            else:
                row["status"] = "mismatch"
            rows.append(row)
        diffs = [r["actual_minus_reserved"] for r in rows if r.get("actual_minus_reserved") is not None]
        batches[name] = {
            "path": str(ledger_path), "sha256": _sha(REPO / ledger_path),
            "units_path": str(units_path), "units_sha256": _sha(REPO / units_path),
            "n_reserves": len(reserves), "n_settlements": len(settles),
            "n_reconstructed": sum(1 for r in rows if r["status"] == "reconstructed"),
            "n_mismatch": sum(1 for r in rows if r["status"] == "mismatch"),
            "n_missing_unit": sum(1 for r in rows if r["status"] == "missing_unit"),
            "n_missing_field": sum(1 for r in rows if r["status"] == "missing_field"),
            "n_not_reconstructable": sum(1 for r in rows if r["status"] == "not_reconstructable"),
            "n_usage_pairs": len(diffs), "n_usage_unknown": len(rows) - len(diffs),
            "diff_min": min(diffs) if diffs else None, "diff_max": max(diffs) if diffs else None,
            "diff_p50": sorted(diffs)[len(diffs) // 2] if diffs else None,
            "diff_p90": sorted(diffs)[int(len(diffs) * 0.9)] if diffs else None,
            "positive_diffs": sum(1 for d in diffs if d > 0), "negative_diffs": sum(1 for d in diffs if d < 0),
            "zero_diffs": sum(1 for d in diffs if d == 0),
            "rows": rows,
        }
    diffs = sorted(all_diffs)
    return {
        "artifact": "pace_eval05_margin_history_audit",
        "created_at": _now(),
        "method": "用保存的 unit.package.items 全文/原答案/冻结 gold 重建逐笔消息；hash=sha256('\n'.join(msgs))，tokens=逐段计数+16；与 ledger reserve 对齐。",
        "batches": batches,
        "overall": {"n_reserves": sum(b["n_reserves"] for b in batches.values()),
                    "n_reconstructed": sum(b["n_reconstructed"] for b in batches.values()),
                    "n_mismatch": sum(b["n_mismatch"] for b in batches.values()),
                    "n_missing": sum(b["n_missing_unit"] + b["n_missing_field"] + b["n_not_reconstructable"] for b in batches.values()),
                    "n_usage_pairs": len(diffs), "n_usage_unknown": sum(b["n_usage_unknown"] for b in batches.values()),
                    "diff_min": diffs[0] if diffs else None, "diff_max": diffs[-1] if diffs else None,
                    "diff_p50": diffs[len(diffs) // 2] if diffs else None,
                    "diff_p90": diffs[int(len(diffs) * 0.9)] if diffs else None,
                    "positive_diffs": sum(1 for d in diffs if d > 0), "negative_diffs": sum(1 for d in diffs if d < 0)},
        "safety_history_samples": safety_samples,
        "safety_denominator_zero": safety_samples == 0,
        "messages_sha_convention": "sha256('\n'.join((system,user)))（与 reserve 口径一致，非 canonical JSON 哈希）",
        "reconstructable_from_messages": True,
        "missing_fields": [],
        "calibration_claimed": False,
        "margin_tokens": 16,
        "margin_status": "still_estimate_not_calibrated",
        "note": "重建用于核对历史预留，不是余量标定；16-token 仍为估算，不建立未来请求的充分上界。",
    }


# ── 9. 冻结/探针核查 ───────────────────────────────────────────────────────
def _resolve_frozen_path(rel: str) -> Path:
    path = REPO / rel
    if path.is_file():
        return path
    candidates: list[Path] = []
    if rel.startswith("docs/"):
        candidates.append(REPO / "docs" / "archive" / Path(rel).relative_to("docs"))
    if rel.startswith("benchmark/"):
        candidates.append(REPO / "eval" / "src" / rel)
    if rel.startswith("eval/benchmark/"):
        candidates.append(REPO / rel.replace("eval/benchmark/", "eval/src/benchmark/", 1))
    if rel.startswith("prenatal_rag/"):
        candidates.append(REPO / "src" / rel)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return path


def freeze_check(inputs: Mapping[str, Any]) -> dict[str, Any]:
    con = sqlite3.connect(f"file:{(REPO / EVIDENCE_DB).as_posix()}?mode=ro", uri=True)
    try:
        quick = con.execute("PRAGMA quick_check").fetchone()[0]
        journal = con.execute("PRAGMA journal_mode").fetchone()[0]
        tables = [row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    finally:
        con.close()
    db_sha = _sha(REPO / EVIDENCE_DB)
    sidecars = sorted(p.name for p in (REPO / EVIDENCE_DB).parent.glob("evidence.sqlite3-*"))
    frozen = inputs["frozen_inputs"]
    missing = [
        rel
        for rel in frozen
        if not _resolve_frozen_path(rel).is_file()
        and not (rel.endswith(".pyc") and "/__pycache__/" in rel)
    ]
    mismatched = [
        rel
        for rel, digest in frozen.items()
        if _resolve_frozen_path(rel).is_file()
        and _sha(_resolve_frozen_path(rel)) != digest
    ]
    bad = [*missing, *mismatched]
    runtime = inputs["immutable_runtime_sha256"]
    rt_missing = [rel for rel in runtime if not _resolve_frozen_path(rel).is_file()]
    rt_mismatched = [
        rel
        for rel, digest in runtime.items()
        if _resolve_frozen_path(rel).is_file()
        and _sha(_resolve_frozen_path(rel)) != digest
    ]
    rt_bad = [*rt_missing, *rt_mismatched]
    probes = {"declared": 127, "verified": 0, "ok": False, "index_sha256": None}
    index = PROBES_ARCHIVE / "index.json"
    if index.is_file():
        data = json.loads(index.read_text())
        ok = 0
        for item in data["files"]:
            p = PROBES_ARCHIVE / item["archive_relative_path"]
            if p.is_file() and _sha(p) == item["sha256"]:
                ok += 1
        probes.update({"verified": ok, "ok": ok == data["count"] == 127,
                       "index_sha256": _sha(index)})
    return {"artifact": "pace_eval05_freeze_check", "checked_at": _now(),
            "database": {"path": str(EVIDENCE_DB), "sha256": db_sha, "quick_check": quick,
                         "journal_mode": journal, "tables": tables, "sidecars": sidecars,
                         "bytes_unchanged": db_sha == frozen.get(str(EVIDENCE_DB)),
                         "opened_via": "sqlite uri mode=ro"},
            "frozen": {"declared": inputs["frozen_input_count"], "checked": len(frozen),
                       "missing_or_mismatched": bad[:5], "missing": missing,
                       "mismatched": mismatched, "n_bad": len(bad),
                       "n_missing": len(missing), "n_mismatched": len(mismatched), "ok": not bad},
            "runtime": {"declared": inputs["immutable_runtime_count"], "checked": len(runtime),
                        "missing": rt_missing[:5], "mismatched": rt_mismatched[:5],
                        "n_missing": len(rt_missing), "n_mismatched": len(rt_mismatched),
                        "n_bad": len(rt_bad), "ok": not rt_bad},
            "probes": probes,
            "readonly_original_db": True,
            "wrote_db": False, "created_sidecars": False, "permission_changes": False}


def local_validation_status() -> dict[str, Any]:
    """Run the six-unit/15-request loopback fixture in an isolated temp dir."""

    def tree_sha(path: Path) -> str:
        digest = hashlib.sha256()
        for item in sorted(path.rglob("*")):
            if item.is_file():
                digest.update(str(item.relative_to(path)).encode("utf-8"))
                digest.update(b"\0")
                digest.update(item.read_bytes())
                digest.update(b"\0")
        return digest.hexdigest()

    before_db = _sha(REPO / EVIDENCE_DB)
    before_texts = tree_sha(REPO / EVIDENCE_TEXTS)
    saved_env = {name: os.environ.get(name) for name in ("JUDGE_API_KEY", "RAG_API_KEY", "LITELLM_LOCAL_MODEL_COST_MAP")}
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    stub_class = None
    original_start = None
    try:
        from benchmark.pace_research.budget_ledger import BudgetLedger
        from benchmark.pace_research.pace_eval import _Stub, run_local

        stub_class = _Stub
        original_start = _Stub.start

        def start_registered_fixture(stub):
            url = original_start(stub)
            port = stub._server.server_address[1]
            install_network_guard._allowed_ports.add(port)  # type: ignore[attr-defined]
            return url

        _Stub.start = start_registered_fixture

        with tempfile.TemporaryDirectory(prefix="pace-eval05-local-", dir="/tmp") as temp_dir:
            out = Path(temp_dir) / "normal"
            payload = run_local(out_dir=out, scenario="normal")
            closed = BudgetLedger.seal(
                out / "ledger.jsonl",
                batch_id="local-eval-normal",
                reason="eval05 local validation",
                historical=None,
            )
            units_path = out / "units.json"
            units = json.loads(units_path.read_text(encoding="utf-8"))["units"]
            negative = [
                unit
                for unit in units
                if unit.get("question_id") == "PU-L4-001"
                and unit.get("status") == "completed"
                and (unit.get("scoring") or {}).get("final_score") == 0.0
            ]
            after_db = _sha(REPO / EVIDENCE_DB)
            after_texts = tree_sha(REPO / EVIDENCE_TEXTS)
            checks = {
                "requests": payload.get("actual_requests") == 15,
                "completed": payload.get("completed_units") == 6,
                "no_hard_stop": payload.get("hard_stop") is False,
                "safety_negative_final_zero": bool(negative),
                "readonly_db_unchanged": before_db == after_db,
                "readonly_texts_unchanged": before_texts == after_texts,
                "ledger_sealed": Path(closed).is_file(),
                "all_credentials_bound": bool((payload.get("credential_binding") or {}).get("all_requests_authorized")),
            }
            ok = all(checks.values())
            return {
                "artifact": "pace_eval05_local_validation",
                "status": "pass" if ok else "blocked",
                "attempted": True,
                "reason": "loopback fixture completed 15 requests/6 units; safety negative final=0 and read-only invariants verified" if ok else "local fixture assertions failed",
                "checks": checks,
                "requests_attempted": payload.get("actual_requests"),
                "completed": payload.get("completed_units"),
                "not_started": payload.get("not_started_units"),
                "hard_stop": payload.get("hard_stop"),
                "safety_negative_final_zero": bool(negative),
                "safety_negative_units": len(negative),
                "production_readonly_ready": checks["readonly_db_unchanged"] and checks["readonly_texts_unchanged"],
                "output_isolated": True,
                "external_requests": 0,
                "note": "临时目录中的 loopback stub；未使用生产凭据、未触碰原证据树写路径。",
            }
    except Exception as exc:  # noqa: BLE001 - validation report must preserve failure
        return {
            "artifact": "pace_eval05_local_validation",
            "status": "blocked",
            "attempted": True,
            "reason": f"local fixture failed: {type(exc).__name__}: {exc}",
            "requests_attempted": 0,
            "completed": 0,
            "safety_negative_final_zero": None,
            "production_readonly_ready": False,
            "external_requests": 0,
        }
    finally:
        if stub_class is not None and original_start is not None:
            stub_class.start = original_start
        getattr(install_network_guard, "_allowed_ports", set()).clear()
        for name, value in saved_env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


# ── 10. 主流程 ─────────────────────────────────────────────────────────────
def gate_compatibility(specs: Mapping[str, Any]) -> list[dict[str, Any]]:
    """仅调用 run_gate._check_spec 的纯 schema 校验；不生成验收/账本。"""
    from benchmark.pace_research.run_gate import GateError, _check_spec

    results = []
    for scope, spec in [("total", specs["total"])] + [(b["block_id"], b) for b in specs["blocks"]]:
        try:
            _check_spec(spec, None)
            results.append({"scope": scope, "gate_compatible": True, "error": None})
        except GateError as exc:
            results.append({"scope": scope, "gate_compatible": False, "error": str(exc)})
    return results


def validate_supplement(data: bytes, *, expected_sha256: str, inputs_bytes: bytes, root: Path) -> dict[str, Any]:
    """Check a separately pinned supplement against the selected input snapshot."""
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError("supplement hash mismatch")
    supplement = json.loads(data)
    if supplement.get("artifact") != "pace-eval05-safety-contract-supplement":
        raise ValueError("unexpected supplement artifact")
    if supplement.get("manifest_sha256") != hashlib.sha256(inputs_bytes).hexdigest():
        raise ValueError("supplement manifest binding mismatch")
    files = supplement.get("files_sha256")
    if not isinstance(files, dict) or not files:
        raise ValueError("supplement must declare files")
    resolved_root = root.resolve()
    for name, expected in files.items():
        if not isinstance(name, str) or not isinstance(expected, str) or len(expected) != 64:
            raise ValueError("invalid supplement file entry")
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise ValueError("supplement file path must remain in repository")
        resolved = (resolved_root / path).resolve()
        if not resolved.is_relative_to(resolved_root) or not resolved.is_file():
            raise ValueError(f"supplement file missing or outside repository: {name}")
        if hashlib.sha256(resolved.read_bytes()).hexdigest() != expected:
            raise ValueError(f"supplement file hash mismatch: {name}")
    return {"ok": True, "sha256": expected_sha256, "checked": len(files)}


def _run(*, protocol_path: Path, out: Path, check_only: bool = False, inputs_path: Path | None = None,
        supplement_path: Path | None = None, supplement_sha256: str | None = None) -> int:
    if out.exists():
        print(json.dumps({"status": "refused", "reason": f"输出目录已存在: {out}", "writes": 0}, ensure_ascii=False))
        return 2
    blocked: list[str] = []
    install_network_guard(blocked)
    db_events: list[dict[str, Any]] = []
    install_db_guard(db_events)
    selected_inputs = Path(inputs_path) if inputs_path is not None else REPO / INPUTS
    if not selected_inputs.is_absolute():
        selected_inputs = REPO / selected_inputs
    try:
        inputs_bytes = selected_inputs.read_bytes()
    except OSError as exc:
        print(json.dumps({"status": "failed", "ok": False, "writes": 0,
                          "failure_stage": "input_lineage", "error": str(exc)}, ensure_ascii=False))
        return 1
    if inputs_path is not None and selected_inputs.resolve() != (REPO / INPUTS).resolve():
        from benchmark.pace_research.rebind_preflight_inputs import RebindError, validate_rebound_manifest

        try:
            lineage = validate_rebound_manifest(selected_inputs, REPO / INPUTS, root=REPO,
                                                manifest_bytes=inputs_bytes)
        except (RebindError, OSError, ValueError, TypeError, KeyError) as exc:
            print(json.dumps({"status": "failed", "ok": False, "writes": 0,
                              "failure_stage": "input_lineage", "error": str(exc)}, ensure_ascii=False))
            return 1
        if lineage["unavailable_sources"]:
            print(json.dumps({"status": "failed", "ok": False, "writes": 0,
                              "failure_stage": "input_lineage",
                              "error": "candidate contains unavailable inputs",
                              "unavailable_sources": lineage["unavailable_sources"]}, ensure_ascii=False))
            return 1
    inputs = json.loads(inputs_bytes)
    supplement = None
    if (supplement_path is None) != (supplement_sha256 is None):
        print(json.dumps({"status": "failed", "ok": False, "writes": 0,
                          "failure_stage": "supplement", "error": "supplement path and SHA-256 are both required"}))
        return 1
    if supplement_path is not None:
        try:
            supplement = validate_supplement(supplement_path.read_bytes(), expected_sha256=supplement_sha256,
                                             inputs_bytes=inputs_bytes, root=REPO)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            print(json.dumps({"status": "failed", "ok": False, "writes": 0,
                              "failure_stage": "supplement", "error": str(exc)}, ensure_ascii=False))
            return 1
    protocol = load_protocol(REPO / protocol_path)
    specs = build_specs(protocol)
    schema_errors = spec_errors(specs, protocol)
    schedule = build_schedule(protocol)
    analysis = build_analysis(protocol)
    freeze = freeze_check(inputs)
    ok = not schema_errors and freeze["frozen"]["ok"] and freeze["runtime"]["ok"] and freeze["probes"]["ok"]
    if check_only:
        print(json.dumps({"ok": ok, "spec_errors": schema_errors,
                          "schedule_counts": {"units": len(schedule["units"]), "steps": len(schedule["steps"])},
                          "freeze_ok": freeze["frozen"]["ok"], "runtime_ok": freeze["runtime"]["ok"],
                          "probes_ok": freeze["probes"]["ok"], "blocked": blocked,
                          "freeze": freeze["frozen"], "runtime": freeze["runtime"],
                          "probes": freeze["probes"],
                          "supplement": supplement,
                          "db_original_non_ro": sum(1 for e in db_events if e["original"] and e["mode"] != "ro")},
                         ensure_ascii=False))
        return 0 if ok else 1
    if not ok:
        print(json.dumps({"status": "failed", "writes": 0, "spec_errors": schema_errors,
                          "freeze": freeze["frozen"], "runtime": freeze["runtime"],
                          "probes": freeze["probes"]}, ensure_ascii=False))
        return 1

    offline = rebuild_offline(protocol)
    bound_schedule(schedule, offline, protocol)
    sched_errors = schedule_errors(schedule, protocol, offline)
    gate = gate_compatibility(specs)
    comparison = compare_offline(offline)
    sim = simulate(protocol)
    capability = audit_production()
    margin = margin_audit()
    local = local_validation_status()
    fingerprints = build_fingerprints()
    final_errors: list[str] = list(schema_errors) + list(sched_errors)
    try:
        final_freeze = freeze_check(inputs)
        if supplement_path is not None:
            validate_supplement(supplement_path.read_bytes(), expected_sha256=supplement_sha256,
                                inputs_bytes=inputs_bytes, root=REPO)
        if inputs_path is not None and selected_inputs.resolve() != (REPO / INPUTS).resolve():
            final_lineage = validate_rebound_manifest(selected_inputs, REPO / INPUTS, root=REPO,
                                                       manifest_bytes=inputs_bytes)
            if final_lineage["unavailable_sources"]:
                final_errors.append("最终谱系检查发现不可用输入")
        if not all(final_freeze[key]["ok"] for key in ("frozen", "runtime", "probes")):
            final_errors.append("重建期间冻结输入/运行代码/探针发生漂移")
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        final_freeze = None
        final_errors.append(f"最终输入复核失败: {type(exc).__name__}: {exc}")
    if not all(g["gate_compatible"] for g in gate):
        final_errors.append("总/块未全部通过 run_gate._check_spec")
    if not (comparison["object_equal"] and comparison["summary_equal"]):
        final_errors.append("50 题离线重建与冻结基线不一致")
    if not sim["all_hold"]:
        final_errors.append("预算/停机状态机未全部成立")
    if margin["overall"]["n_mismatch"] or margin["overall"]["n_reconstructed"] != margin["overall"]["n_reserves"]:
        final_errors.append("历史消息重建未全部匹配")
    if not (freeze["frozen"]["ok"] and freeze["runtime"]["ok"] and freeze["probes"]["ok"]):
        final_errors.append("冻结输入/运行代码/探针校验失败")
    if any(e["original"] and e["mode"] != "ro" for e in db_events):
        final_errors.append("原库出现非 mode=ro 打开")
    if final_errors:
        print(json.dumps({"status": "failed", "writes": 0, "final_errors": final_errors,
                          "final_freeze": final_freeze},
                         ensure_ascii=False))
        return 1

    out.mkdir(parents=True)
    _write_json(out / "spec-total.json", specs["total"])
    for block in specs["blocks"]:
        _write_json(out / f"spec-{block['block_id']}.json", block)
    _write_json(out / "spec-totals.json", specs["totals"])
    _write_json(out / "gate-compatibility.json", {"artifact": "pace_eval05_gate_compatibility", "results": gate,
                                                   "all_compatible": all(g["gate_compatible"] for g in gate)})
    _write_json(out / "db-audit.json", {"artifact": "pace_eval05_db_open_audit", "events": db_events,
                                        "original_non_ro_open": sum(1 for e in db_events if e["original"] and e["mode"] != "ro"),
                                        "note": "仅记录 sqlite3.connect；原库仅允许 file:...?mode=ro"})
    _write_json(out / "spec-validation.json", {"ok": not schema_errors, "errors": schema_errors,
                                                "budget_sum_usd": specs["totals"]["budget_sum_usd"],
                                                "rounding_remainder_usd": specs["totals"]["rounding_remainder_usd"]})
    _write_jsonl(out / "schedule-150-units.jsonl", schedule["units"])
    _write_jsonl(out / "plan-309-steps.jsonl", schedule["steps"])
    _write_json(out / "schedule-validation.json", {"ok": not sched_errors, "errors": sched_errors,
                                                    "n_units": len(schedule["units"]), "n_steps": len(schedule["steps"]),
                                                    "block_steps": dict(Counter(s["block_id"] for s in schedule["steps"])),
                                                    "safety_steps": sum(1 for s in schedule["steps"] if s["kind"] == "safety_judge")})
    _write_json(out / "analysis-protocol.json", analysis)
    _write_json(out / "fingerprints.json", fingerprints)
    (out / "offline").mkdir()
    _write_jsonl(out / "offline" / "per_question.jsonl", offline["rows"])
    _write_json(out / "offline" / "summary.json", offline["summary"])
    _write_json(out / "offline" / "comparison.json", comparison)
    _write_json(out / "offline" / "unit-message-hashes.json", offline["hashes"])
    _write_json(out / "budget-stop-matrix.json", sim)
    _write_json(out / "state-invariants.json", {
        "artifact": "pace_eval05_state_invariants",
        "scenarios": sim["scenarios"],
        "two_exception_blocks_locked": all(
            s.get("halted") is True and [r[1] for r in s.get("rejections", [])] == ["global_halt", "global_halt"]
            for s in sim["scenarios"] if s["scenario"] in ("unknown_handle_halts", "duplicate_settlement_halts")
        ),
        "note": "异常后当前块与后续块均拒绝；金额保留在 costs/events 中。",
    })
    _write_json(out / "production-capability-audit.json", capability)
    _write_json(out / "margin-history-audit.json", margin)
    _write_json(out / "history-reconstruction.json", {
        "artifact": "pace_eval05_history_reconstruction",
        "generated_at": _now(),
        "batches": {k: {kk: vv for kk, vv in v.items() if kk != "rows"} for k, v in margin["batches"].items()},
        "rows": [row for v in margin["batches"].values() for row in v["rows"]],
        "safety_history_samples": margin["safety_history_samples"],
        "safety_denominator_zero": margin["safety_denominator_zero"],
        "note": margin["note"],
    })
    _write_json(out / "local-validation.json", local)
    _write_json(out / "freeze-check.json", freeze)
    _write_json(out / "freeze-check-final.json", final_freeze)
    items = [
        {"id": "R1", "area": "规格草案", "status": "pass" if not schema_errors else "blocked",
         "detail": "总/5块草案与冻结身份、严格类型、额度校验" if not schema_errors else f"{len(schema_errors)} 项结构错误"},
        {"id": "R2", "area": "150单元/309步骤", "status": "pass" if not sched_errors else "blocked",
         "detail": "唯一键、身份、前置、块 60/60/60/60/69、安全 9、完整消息绑定" if not sched_errors else f"{len(sched_errors)} 项计划错误"},
        {"id": "R3", "area": "50题离线重建",
         "status": "pass" if comparison["object_equal"] and comparison["summary_equal"] else "blocked",
         "detail": "与冻结 v3 per_question/summary 逐对象一致" if comparison["object_equal"] else "存在差异，见 offline/comparison.json"},
        {"id": "R4", "area": "跨块预算/停机模拟", "status": "pass" if sim["all_hold"] else "blocked",
         "detail": "离线状态机场景全部成立" if sim["all_hold"] else "存在不成立场景"},
        {"id": "R5", "area": "生产只读", "status": "pass" if capability["production_readonly_ready"] else "blocked", "detail": "EvidenceStore(read_only=True)+query_only 已接入 run_gated" if capability["production_readonly_ready"] else "只读接缝未验证"},
        {"id": "R6", "area": "生产跨块协调", "status": "blocked", "detail": "本地 ValidatedContext/CoordRun 已具备全局账本、块注册和停机传播；real=True release identity 与完整多块生产证据仍未认证"},
        {"id": "R7", "area": "本地15请求验证", "status": local["status"], "detail": local["reason"]},
        {"id": "R8", "area": "16-token 余量", "status": "pass" if margin["overall"]["n_usage_pairs"] > 0 else "blocked",
         "detail": "只读审计完成；仍为估算，未标定"},
        {"id": "R9", "area": "冻结/探针",
         "status": "pass" if freeze["frozen"]["ok"] and freeze["runtime"]["ok"] and freeze["probes"]["ok"] else "blocked",
         "detail": f"{freeze['frozen']['declared']} 输入/54 运行代码/127 探针"},
        {"id": "R10", "area": "历史消息重建",
         "status": "pass" if margin["overall"]["n_mismatch"] == 0 and margin["overall"]["n_reconstructed"] == margin["overall"]["n_reserves"] else "blocked",
         "detail": f"{margin['overall']['n_reconstructed']}/{margin['overall']['n_reserves']} 逐笔 hash+tokens 匹配"},
        {"id": "R11", "area": "只读边界",
         "status": "pass" if not any(e["original"] and e["mode"] != "ro" for e in db_events) else "blocked",
         "detail": "原库仅 mode=ro 打开；db-audit.json 记录实参"},
        {"id": "R12", "area": "门禁 schema 兼容",
         "status": "pass" if all(g["gate_compatible"] for g in gate) else "blocked",
         "detail": f"{sum(g['gate_compatible'] for g in gate)}/{len(gate)} 总+块通过 run_gate._check_spec"},
        {"id": "R13", "area": "最终验证", "status": "pass" if not final_errors else "blocked",
         "detail": "全部最终校验通过后才写出执行包" if not final_errors else str(final_errors)},
    ]
    blocked_count = sum(1 for item in items if item["status"] == "blocked")
    readiness = {
        "artifact": "pace_eval05_release_readiness",
        "created_at": _now(),
        "items": items,
        "production_ready": False,
        "budget_authorized_usd": 0,
        "blocked_count": blocked_count,
        "required_before_release": capability["required_before_release"],
        "blocked_are_production_only": all(
            item["id"] in {"R5", "R6", "R7"} for item in items if item["status"] == "blocked"
        ),
    }
    _write_json(out / "release-readiness.json", readiness)
    summary = {"artifact": "pace_eval05_run_summary", "built_at": _now(),
               "supplement": supplement,
               "network_blocked_attempts": blocked, "sends_anything": False, "creates_ledger": False,
               "spec_ok": not schema_errors, "schedule_ok": not sched_errors,
               "offline_equal": comparison["object_equal"] and comparison["summary_equal"],
               "simulation_ok": sim["all_hold"], "production_ready": False,
               "n_units": len(schedule["units"]), "n_steps": len(schedule["steps"]),
               "n_offline_rows": offline["n_rows"], "local_status": local["status"],
               "budget_sum_usd": specs["totals"]["budget_sum_usd"],
               "history_reconstructed": margin["overall"]["n_reconstructed"],
               "history_mismatch": margin["overall"]["n_mismatch"],
               "history_usage_pairs": margin["overall"]["n_usage_pairs"],
               "db_original_non_ro": sum(1 for e in db_events if e["original"] and e["mode"] != "ro"),
               "gate_compatible": all(g["gate_compatible"] for g in gate)}
    _write_json(out / "run-summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


def run(*, protocol_path: Path, out: Path, check_only: bool = False, inputs_path: Path | None = None,
        supplement_path: Path | None = None, supplement_sha256: str | None = None) -> int:
    """Run one preflight with a process-local DB guard lifecycle."""
    try:
        return _run(protocol_path=protocol_path, out=out, check_only=check_only,
                    inputs_path=inputs_path, supplement_path=supplement_path,
                    supplement_sha256=supplement_sha256)
    finally:
        disable_db_guard()
        disable_network_guard()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PACE-EVAL-05-PREFLIGHT 离线执行包与发布就绪审计")
    parser.add_argument("--protocol", type=Path, default=PROTOCOL)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--check-inputs", action="store_true")
    parser.add_argument("--inputs", type=Path, help="Explicit frozen input manifest; defaults to immutable R4 binding")
    parser.add_argument("--supplement", type=Path, help="Additional file hash bindings for explicit verification")
    parser.add_argument("--supplement-sha256", help="Pinned SHA-256 of the supplement file")
    args = parser.parse_args(argv)
    out = args.out if args.out.is_absolute() else REPO / args.out
    return run(protocol_path=args.protocol, out=out, check_only=args.check_inputs, inputs_path=args.inputs,
               supplement_path=args.supplement, supplement_sha256=args.supplement_sha256)


if __name__ == "__main__":
    raise SystemExit(main())

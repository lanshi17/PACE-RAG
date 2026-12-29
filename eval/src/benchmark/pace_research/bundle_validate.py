"""manifest/spec/acceptance 的共享纯只读验证；preview 与 validate_and_build 共用。"""

from __future__ import annotations

import copy
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping, Sequence

from benchmark.pace_research.coord_ledger import validate_manifest
from benchmark.pace_research.coord01_local import REPO, POOL_CACHE, load_protocol, request_order
from benchmark.pace_research.pace_eval import DEFAULT_DATASET, DEFAULT_SNAPSHOT, _validate_run_spec
from benchmark.pace_research.run_gate import CODE_FILES, code_fingerprint, material_fingerprint, verify_run_gate


def _sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _canon(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def validate_bundle(*, manifest: Mapping[str, Any], specs: Sequence[Mapping[str, Any]],
                    acceptances: Sequence[Path], pool_cache: Path, real: bool = False,
                    fixed_protocol: Mapping[str, Any] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    m = copy.deepcopy(dict(manifest)); ss = [copy.deepcopy(dict(s)) for s in specs]
    accs = [Path(a) for a in acceptances]
    v = validate_manifest(m)
    if len(ss) != len(accs) or len(ss) != len(v["blocks"]):
        raise ValueError("spec/acceptance/manifest 块数不一致")
    if m.get("code_sha256") != code_fingerprint():
        raise ValueError("manifest 当前代码漂移")
    if m.get("material_sha256") != material_fingerprint():
        raise ValueError("manifest 材料漂移")
    if m.get("protocol_path") and m.get("protocol_sha256") != _sha(REPO / str(m.get("protocol_path"))):
        raise ValueError("manifest protocol 文件/hash 不符")
    if real:
        if m.get("local_fixture") is not False:
            raise ValueError("真实模式 local_fixture 非法")
    elif m.get("local_fixture") is not True or m.get("production_authorized") is not False:
        raise ValueError("本地模式标志非法")
    pool = m.get("pool_cache") or {}
    pp = (REPO / str(pool.get("path", ""))).resolve()
    if not pp.is_file() or _sha(pp) != pool.get("sha256"):
        raise ValueError("pool_cache manifest 文件/hash 不符")
    if Path(pool_cache).resolve() != pp or _sha(pool_cache) != pool.get("sha256"):
        raise ValueError("pool_cache 参数路径/hash 不符")
    md_root = (REPO / str(m.get("metadata", {}).get("dir", ""))).resolve()
    if not md_root.is_dir():
        raise ValueError("metadata.dir 不存在")
    protocol = load_protocol()
    protocol_qids = set(protocol["fixed_inputs"]["question_ids"])
    dataset_qids = {str(q["question_id"]) for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))}
    snapshot_qids = {str(json.loads(x)["question_id"]) for x in (DEFAULT_SNAPSHOT / "retrieval.jsonl").read_text().splitlines() if x.strip()}
    seen: set[str] = set()
    for block, spec, acc in zip(v["blocks"], ss, accs):
        _validate_run_spec(spec, snapshot=DEFAULT_SNAPSHOT, allow_production=real)
        qids = list(spec.get("question_ids") or [])
        if not qids or len(set(qids)) != len(qids):
            raise ValueError(f"{block} 题号空/重复")
        for q in qids:
            if q not in protocol_qids or q not in dataset_qids or q not in snapshot_qids:
                raise ValueError(f"{block} 未知题号 {q}")
            if q in seen:
                raise ValueError(f"跨块重复题号 {q}")
            seen.add(q)
        if qids != list(m["block_questions"][block]):
            raise ValueError(f"{block} 题号与 manifest 不符")
        if str(spec.get("batch_id")) != str(m["block_batches"][block]):
            raise ValueError(f"{block} batch 不符")
        if Decimal(str(spec.get("cost_cap_usd"))) != Decimal(str(m["block_caps_usd"][block])):
            raise ValueError(f"{block} cap 与 manifest 不符")
        if int(spec.get("planned_requests")) != int(m["block_max_requests"][block]):
            raise ValueError(f"{block} 请求数与 manifest 不符")
        if list(spec.get("arms") or []) != list(m["arms"]) or int(spec.get("repeats", 0)) != int(m["repeats"]):
            raise ValueError(f"{block} arms/repeats 与 manifest 不符")
        expected = request_order({"block_id": block, "question_ids": qids}, set(protocol["fixed_inputs"]["safety_question_ids"]))
        if list(m["request_order"][block]) != expected:
            raise ValueError(f"{block} request_order 与计划不符")
        if m.get("route") is not None and spec.get("api_base") != m.get("route"):
            raise ValueError(f"{block} route 与 manifest 不符")
        if dict(spec.get("prices") or {}) != dict(m.get("prices") or {}):
            raise ValueError(f"{block} 价格不符")
        if str(spec.get("metadata", {}).get("dir")) != str(m.get("metadata", {}).get("dir")):
            raise ValueError(f"{block} metadata.dir 不符")
        if dict(spec.get("metadata", {}).get("files") or {}) != dict(m.get("metadata", {}).get("files") or {}):
            raise ValueError(f"{block} metadata 文件清单不符")
        for n, digest in spec["metadata"]["files"].items():
            if not (md_root / n).is_file() or _sha(md_root / n) != digest:
                raise ValueError(f"{block} metadata 内容不符 {n}")
        # 源文本 hash 必须来自真实 DB
        import sqlite3
        db = REPO / "eval/src/benchmark/data/evidence_store/evidence.sqlite3"
        con = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
        try:
            actual_sources = dict(con.execute("SELECT source_id, text_sha256 FROM source_documents"))
        finally:
            con.close()
        if dict(spec["metadata"].get("source_text_sha256") or {}) != actual_sources:
            raise ValueError(f"{block} source_text_sha256 不符")
        if spec.get("pool_policy") != m["pool_cache"].get("policy"):
            raise ValueError(f"{block} pool_policy 不符")
        if spec.get("analysis_protocol", {}).get("sha256") != m.get("protocol_sha256"):
            raise ValueError(f"{block} protocol sha 不符")
        if _sha(REPO / str(spec["analysis_protocol"]["path"])) != m["protocol_sha256"]:
            raise ValueError(f"{block} protocol 文件不符")
        record = verify_run_gate(acceptance_path=acc, spec=spec, pool_cache=Path(pool_cache))
        if list(record.get("code_files") or []) != list(CODE_FILES):
            raise ValueError(f"{block} acceptance code_files 不符")
        if record.get("code_sha256") != m.get("code_sha256") or record.get("material_sha256") != m.get("material_sha256"):
            raise ValueError(f"{block} acceptance code/material 不符")
        local = record.get("local_acceptance") or {}
        rp = Path(local.get("report_path", ""))
        if not rp.is_absolute():
            rp = REPO / rp
        if not rp.is_file() or _sha(rp) != local.get("report_sha256"):
            raise ValueError(f"{block} acceptance 报告 hash 不符")
        if int(local.get("exit_code", -1)) != 0:
            raise ValueError(f"{block} acceptance 报告 exit 非0")
    if m.get("local_report_path"):
        rp = Path(m["local_report_path"])
        if not rp.is_file() or _sha(rp) != m.get("local_report_sha256") or int(json.loads(rp.read_text()).get("exit_code", -1)) != 0:
            raise ValueError("manifest 本地报告 hash/exit 不符")
    elif real:
        raise ValueError("真实模式缺 manifest 本地报告")
    if fixed_protocol is not None:
        p = fixed_protocol
        blocks = p["blocking"]["blocks"]
        if [b["block_id"] for b in blocks] != v["blocks"]:
            raise ValueError("固定协议块不符")
        if [list(b["question_ids"]) for b in blocks] != [list(m["block_questions"][b]) for b in v["blocks"]]:
            raise ValueError("固定协议题号不符")
        for s, b in zip(ss, blocks):
            if int(s["planned_requests"]) != int(b["planned_requests"]) or Decimal(str(s["cost_cap_usd"])) != Decimal(str(b["budget_candidate_usd"])):
                raise ValueError(f"{b['block_id']} 固定协议请求/预算不符")
            if list(s.get("safety_question_ids") or []) != list(b["safety_question_ids"]):
                raise ValueError(f"{b['block_id']} 固定协议 safety 不符")
            if int(s.get("k", 0)) != 16 or int(s.get("token_budget", 0)) != 8192 or int(s.get("max_per_source", 0)) != 2 or float(s.get("mmr_lambda", 0)) != 0.7 or int(s.get("repeats", 0)) != 1:
                raise ValueError(f"{b['block_id']} 固定协议 k/B/c/lambda/repeat 不符")
            if int(s.get("message_overhead_tokens", -1)) != 16 or s.get("message_overhead_is_estimate") is not True:
                raise ValueError(f"{b['block_id']} +16 估算不符")
            if s.get("gen_model") != "gpt-5" or s.get("judge_model") != "gpt-5" or int(s.get("gen_max_output_tokens", 0)) != 4096 or int(s.get("judge_max_output_tokens", 0)) != 4096:
                raise ValueError(f"{b['block_id']} 模型/输出不符")
            if s.get("endpoints") != {"generate": {"method": "POST", "path": "/v1/responses"}, "judge": {"method": "POST", "path": "/v1/responses"}}:
                raise ValueError(f"{b['block_id']} endpoints 不符")
            if s.get("safety_judge") is not bool(b["safety_question_ids"]):
                raise ValueError(f"{b['block_id']} safety_judge 不符")
        if Decimal(str(m["global_cost_cap_usd"])) != Decimal(str(p["budget_semantics"]["candidate_total_usd"])):
            raise ValueError("全局预算与固定协议不符")
        if int(m["global_max_requests"]) != int(p["request_accounting"]["total_requests"]):
            raise ValueError("总请求数与固定协议不符")
    return m, ss

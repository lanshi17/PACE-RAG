"""真实运行门禁：批次验收、完整 spec、材料/缓存/政策、代码指纹、本地证据。

本轮不发布批次；门禁只提供**同一函数**的正反向验证：
- 本地测试规格 + 测试验收记录 → 通过并驱动共同执行循环；
- 缺批次/规格不符/指纹漂移/材料漂移/报告不符/错价/未登记模型 → 发送前拒绝。

代码指纹覆盖实际运行依赖（含 CLI、编排、选择/消息、Judge、评分、后检、计量），
指纹集合本身也写入验收记录并参与比对。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]

__all__ = [
    "GateError",
    "CODE_FILES",
    "code_fingerprint",
    "material_fingerprint",
    "build_record",
    "verify_run_gate",
]

CODE_FILES: tuple[str, ...] = (
    # selection / messages
    "prenatal_rag/applicability/gestational_age.py",
    "prenatal_rag/conditions/extract.py",
    "prenatal_rag/conditions/filter.py",
    "prenatal_rag/conditions/query.py",
    "prenatal_rag/conditions/schema.py",
    "prenatal_rag/evidence/selection.py",
    "prenatal_rag/evidence/supersession.py",
    "prenatal_rag/evidence/joint_selection.py",
    "prenatal_rag/evidence/pace_package.py",
    # postcheck
    "prenatal_rag/citations/backref.py",
    "prenatal_rag/postcheck/version_safety.py",
    "prenatal_rag/evidence/version_citations.py",
    # orchestration
    "benchmark/pace_research/qa_unit.py",
    "prenatal_rag/evidence_store/store.py",
    # evaluation / adapters
    "benchmark/pace_research/pace_eval.py",
    "benchmark/pace_research/run_gate.py",
    "benchmark/pace_research/judge_adapter.py",
    "benchmark/pace_research/scoring_bridge.py",
    "benchmark/pace_research/r1_objective.py",
    "benchmark/pace_research/pace_offline.py",
    "benchmark/pace_research/pace_metadata_rerun.py",
    "benchmark/pace_research/pace_paired_analysis.py",
    "benchmark/pace_research/transport.py",
    "benchmark/pace_research/diag02a_r1_matrix.py",
    "benchmark/pace_research/diag02a_r2_matrix.py",
    "benchmark/pace_research/diag02a_r3_synthetic.py",
    "benchmark/pace_research/diagnostics_support.py",
    "prenatal_rag/evidence/metadata.py",
    "benchmark/pace_research/pace_core02_offline.py",
    "benchmark/pace_research/pool_cache.py",
    "benchmark/pace_research/pool_inputs.py",
    "benchmark/pace_research/vector_policy.py",
    "benchmark/pace_research/snapshot_wide_candidates.py",
    "benchmark/pace_research/arm_selection.py",
    "benchmark/pace_research/s_variants.py",
    "benchmark/pace_research/evidence_budget.py",
    "benchmark/pace_research/arm_contexts.py",
    # scoring / judge
    "benchmark/qa/judge.py",
    "benchmark/qa/scoring.py",
    "benchmark/qa/models.py",
    "benchmark/qa/schema.py",
    "benchmark/qa/__init__.py",
    "benchmark/common/__init__.py",
    "benchmark/common/answers.py",
    "benchmark/common/scoring_options.py",
    "benchmark/common/usage.py",
    # metering
    "benchmark/pace_research/llm_client.py",
    "benchmark/pace_research/official_pricing.py",
    "benchmark/pace_research/budget_ledger.py",
    "benchmark/pace_research/coord_ledger.py",
    "benchmark/pace_research/coord_coordinator.py",
    "benchmark/pace_research/coord01_local.py",
    "benchmark/pace_research/runtime_ro01_local.py",
    "benchmark/pace_research/production_release.py",
    "benchmark/pace_research/real_candidate.py",
    "benchmark/pace_research/real_cli.py",
    "benchmark/pace_research/bundle_validate.py",
    "benchmark/pace_research/faults_verify.py",
    "benchmark/pace_research/faults_driver.py",
    "benchmark/pace_research/acceptance.py",
    "benchmark/common/endpoints.py",
    "benchmark/config/environment.py",
    "benchmark/baseline/prenatal_rag_client/prompting.py",
    "benchmark/baseline/light_rag_client/client.py",
)

MATERIAL_FILES = {
    "retrieval.jsonl": "benchmark/results/pace_research/r0/snapshot/retrieval.jsonl",
    "vdb_chunks.json": "benchmark/data/light_rag_unified62/rag_storage/light_rag_unified62/vdb_chunks.json",
    "dataset": "benchmark/qa/dataset/unified_62_seed42.json",
    "evidence.sqlite3": "benchmark/data/evidence_store/evidence.sqlite3",
    "scoring_config": "benchmark/qa/dataset/scoring_config.yaml",
}

def plan_requests(
    *,
    question_ids: Sequence[str],
    safety_question_ids: Sequence[str],
    arms: Sequence[str],
    repeats: int,
) -> dict[str, Any]:
    """统一请求计划：repeats × arms × (2×题数 + 安全题数)。"""
    q = list(question_ids)
    sids = list(safety_question_ids)
    if len(set(q)) != len(q):
        raise GateError("question_ids 含重复")
    if len(set(sids)) != len(sids):
        raise GateError("safety_question_ids 含重复")
    extra = [qid for qid in sids if qid not in set(q)]
    if extra:
        raise GateError(f"safety_question_ids 不在题单内: {extra}")
    per_unit = 2
    n_units = repeats * len(arms) * len(q)
    n_safety = repeats * len(arms) * len(sids)
    return {
        "n_questions": len(q),
        "n_units": n_units,
        "n_safety_steps": n_safety,
        "planned_requests": n_units * per_unit + n_safety,
        "formula": "repeats*len(arms)*(2*len(question_ids)+len(safety_question_ids))",
    }


REQUIRED_SPEC_FIELDS = (
    "batch_id",
    "question_ids",
    "arms",
    "k",
    "token_budget",
    "max_per_source",
    "mmr_lambda",
    "repeats",
    "gen_model",
    "judge_model",
    "provider",
    "api_base",
    "endpoints",
    "gen_max_output_tokens",
    "judge_max_output_tokens",
    "message_overhead_tokens",
    "planned_requests",
    "cost_cap_usd",
    "prices",
    "safety_judge",
)


class GateError(RuntimeError):
    """发送前门禁失败；调用方必须零发送。"""


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def code_fingerprint() -> dict[str, str]:
    return {rel: _sha256(REPO / rel) for rel in CODE_FILES}


def material_fingerprint(snapshot: Path | None = None) -> dict[str, str]:
    out: dict[str, str] = {}
    for name, rel in MATERIAL_FILES.items():
        path = Path(rel)
        if snapshot is not None and name == "retrieval.jsonl":
            path = Path(snapshot) / "retrieval.jsonl"
        out[name] = _sha256(REPO / path if not path.is_absolute() else path)
    return out


def build_record(
    *,
    spec: Mapping[str, Any],
    local_acceptance: Mapping[str, Any],
    pool_cache: Path,
    policy: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "batch_id": spec["batch_id"],
        "spec": dict(spec),
        "code_sha256": code_fingerprint(),
        "code_fingerprint_version": "pace-run-gate-20261029-v1",
        "code_files": list(CODE_FILES),
        "material_sha256": material_fingerprint(),
        "pool_cache": {
            "path": str(pool_cache),
            "sha256": _sha256(pool_cache),
            "policy": dict(policy),
        },
        "local_acceptance": dict(local_acceptance),
    }


def _check_spec(spec: Mapping[str, Any], expected: Mapping[str, Any] | None) -> None:
    missing = [name for name in REQUIRED_SPEC_FIELDS if name not in spec]
    if missing:
        raise GateError(f"spec 缺字段: {missing}")
    if expected is not None and dict(expected) != dict(spec):
        raise GateError("spec 与发布规格不一致")
    from benchmark.pace_research.official_pricing import MODEL_REGISTRY, official_price_for

    prices = spec.get("prices") or {}
    models = (spec["gen_model"], spec["judge_model"])
    for model in models:
        registration = MODEL_REGISTRY.get(model)
        if registration is None or registration.get("status") != "production_registered":
            raise GateError(
                f"模型 {model} 未完成生产路由登记；需 provider/route/credential_env/官方价格"
            )
        info = official_price_for(model)
        if info is None or not all(isinstance(info.get(k), (int, float)) for k in ("input", "cached_input", "output")):
            raise GateError(f"模型 {model} 缺官方价")
        if prices.get("input") != info["input"] or prices.get("cached_input") != info["cached_input"] or prices.get("output") != info["output"]:
            raise GateError(f"官方价不符: {prices}")
    if prices.get("tier") != "Standard":
        raise GateError("价格档位必须为 Standard")
    endpoints = spec.get("endpoints") or {}
    for role in ("generate", "judge"):
        endpoint = endpoints.get(role) or {}
        if endpoint.get("method") != "POST" or endpoint.get("path") != "/v1/responses":
            raise GateError(f"{role} endpoint 必须为 POST /v1/responses")
    if spec["provider"] != "openai":
        raise GateError("provider 必须为 openai")
    safety_ids = list(spec.get("safety_question_ids") or [])
    plan = plan_requests(
        question_ids=spec["question_ids"],
        safety_question_ids=safety_ids,
        arms=spec["arms"],
        repeats=int(spec.get("repeats") or 1),
    )
    if bool(spec.get("safety_judge")) != bool(safety_ids):
        raise GateError("safety_judge 与 safety_question_ids 不一致")
    if spec["planned_requests"] != plan["planned_requests"]:
        raise GateError(
            f"请求数与题单/安全清单不符: {spec['planned_requests']} != {plan['planned_requests']}"
        )


def _verify_referenced_files(spec: Mapping[str, Any]) -> None:
    """核验 spec 里引用的协议/frozen_inputs 的实际字节。"""
    protocol = spec.get("analysis_protocol")
    if isinstance(protocol, Mapping):
        path = REPO / str(protocol.get("path"))
        if not path.is_file():
            raise GateError(f"分析协议不存在: {path}")
        if _sha256(path) != protocol.get("sha256"):
            raise GateError("分析协议字节与 spec 不符")
    frozen = spec.get("frozen_inputs")
    if isinstance(frozen, Mapping):
        for name, meta in frozen.items():
            if not isinstance(meta, Mapping):
                raise GateError(f"frozen_inputs[{name}] 结构非法")
            path = REPO / str(meta.get("path"))
            if not path.is_file():
                raise GateError(f"frozen input 不存在: {path}")
            if _sha256(path) != meta.get("sha256"):
                raise GateError(f"frozen input 字节与 spec 不符: {name}")


def _verify_metadata(spec: Mapping[str, Any], metadata_dir: Path | None) -> None:
    """sidecar 必须由 spec 指定并实际加载校验；不接受 spec 外目录。"""
    block = spec.get("metadata")
    if block is None:
        if metadata_dir is not None:
            raise GateError("spec 未授权 sidecar，不能额外注入 metadata_dir")
        return
    if not isinstance(block, Mapping):
        raise GateError("spec.metadata 必须是对象")
    declared_dir = (REPO / str(block.get("dir"))).resolve()
    if metadata_dir is not None and Path(metadata_dir).resolve() != declared_dir:
        raise GateError(
            f"metadata_dir 与 spec 不一致: {Path(metadata_dir).resolve()} != {declared_dir}"
        )
    if not declared_dir.is_dir():
        raise GateError(f"sidecar 目录不存在: {declared_dir}")
    files = block.get("files")
    if not isinstance(files, Mapping) or not files:
        raise GateError("spec.metadata.files 缺失")
    for name, expected in files.items():
        path = declared_dir / str(name)
        if not path.is_file():
            raise GateError(f"sidecar 文件不存在: {path}")
        if _sha256(path) != expected:
            raise GateError(f"sidecar 文件字节不符: {name}")
    from prenatal_rag.evidence.metadata import MetadataError, load_metadata

    try:
        index = load_metadata(declared_dir)
    except MetadataError as exc:
        raise GateError(f"sidecar 加载失败: {exc}") from exc
    if index.version != block.get("version"):
        raise GateError("sidecar 版本与 spec 不一致")
    expected_texts = block.get("source_text_sha256") or {}
    if expected_texts:
        import sqlite3

        from benchmark.pace_research.run_gate import MATERIAL_FILES as _MF  # noqa: F401

        db_path = (REPO / "benchmark/data/evidence_store/evidence.sqlite3").resolve()
        con = sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)
        try:
            con.execute("PRAGMA query_only = ON")
            for source_id, digest in expected_texts.items():
                row = con.execute(
                    "select text_sha256 from source_documents where source_id = ?", (source_id,)
                ).fetchone()
                if row is None or row[0] != digest:
                    raise GateError(f"来源文本哈希不符: {source_id}")
        finally:
            con.close()


def verify_run_gate(
    *,
    acceptance_path: Path,
    spec: Mapping[str, Any],
    pool_cache: Path,
    expected_spec: Mapping[str, Any] | None = None,
    require_materials: bool = True,
    allow_batch_ids: Sequence[str] | None = None,
    snapshot: Path | None = None,
    metadata_dir: Path | None = None,
) -> dict[str, Any]:
    """通过返回记录；任一不符抛 ``GateError``（发送前）。"""
    acceptance_path = Path(acceptance_path)
    if not acceptance_path.is_file():
        raise GateError(f"缺少验收记录: {acceptance_path}")
    record = json.loads(acceptance_path.read_text(encoding="utf-8"))

    if record.get("batch_id") != spec["batch_id"]:
        raise GateError("批次 ID 与验收记录不一致")
    if allow_batch_ids is not None and spec["batch_id"] not in allow_batch_ids:
        raise GateError(f"批次未在允许列表: {spec['batch_id']}")

    _check_spec(spec, expected_spec)
    if dict(record.get("spec") or {}) != dict(spec):
        raise GateError("spec 与验收记录不一致")
    _verify_referenced_files(spec)
    _verify_metadata(spec, metadata_dir)

    recorded_files = list(record.get("code_files") or [])
    if recorded_files != list(CODE_FILES):
        raise GateError("验收记录的代码清单与运行门禁清单不一致")
    current = code_fingerprint()
    if record.get("code_sha256") != current:
        changed = sorted(
            key
            for key in set(record.get("code_sha256") or {}) | set(current)
            if (record.get("code_sha256") or {}).get(key) != current.get(key)
        )
        raise GateError(f"代码指纹不一致: {changed}")

    if require_materials:
        current_materials = material_fingerprint(snapshot)
        if record.get("material_sha256") != current_materials:
            raise GateError("材料指纹不一致")
        pool = record.get("pool_cache") or {}
        if _sha256(pool_cache) != pool.get("sha256"):
            raise GateError("pool-cache 哈希不一致")
        if pool.get("policy") != {"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"}:
            raise GateError(f"池政策版本不一致: {pool.get('policy')}")

    local = record.get("local_acceptance") or {}
    required_local = ("report_path", "report_sha256", "exit_code", "completed_at")
    missing = [name for name in required_local if name not in local]
    if missing:
        raise GateError(f"本地验收证据缺项: {missing}")
    if local["exit_code"] != 0:
        raise GateError("本地验收未通过")
    report = REPO / local["report_path"] if not Path(local["report_path"]).is_absolute() else Path(local["report_path"])
    if not report.is_file():
        raise GateError(f"本地验收报告不存在: {report}")
    if _sha256(report) != local["report_sha256"]:
        raise GateError("本地验收报告哈希不一致")
    return record

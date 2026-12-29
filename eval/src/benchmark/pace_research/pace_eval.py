"""PACE-EVAL-01A：P / A11 / S_mmr 受控开发对照入口（零外部 API）。

三臂只在**证据选择策略**上分流，其余全部共用：

- 同一候选池（``eligible_pool``）、同一候选元数据、同一标签渲染器
  （``render_candidate_line`` / canonical messages）；
- 同一预算函数（标签后的 ``candidate_token_cost``）、同一 k/B；
- 同一生成适配器、答案 Judge（``judge_answer`` 四项分项）、安全 Judge；
- 同一引用/版本/安全后检与账本。

模式：
- ``--mode offline``：50 题 × 3 臂的选择、证据包、token 与请求/费用预估；
- ``--mode local``：3 臂 × 普通/L4 的本地 HTTP 端到端；
- ``--mode real``：保留门禁但本项**不激活**，缺少发布批次时 fail-closed。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmark.common.endpoints import RESPONSES  # noqa: E402
from benchmark.pace_research.arm_selection import select_arm  # noqa: E402
from benchmark.pace_research.anchor_quality import (  # noqa: E402
    REFERENCE_ONLY_POLICY_VERSION,
    is_reference_only_anchor,
)
from benchmark.pace_research.budget_ledger import BudgetLedger  # noqa: E402
from benchmark.pace_research.llm_client import build_client, complete_once  # noqa: E402
from benchmark.pace_research.official_pricing import (  # noqa: E402
    compute_official_cost,
    price_source_payload,
)
from benchmark.pace_research.pace_offline import (  # noqa: E402
    ROLE_RULE_VERSION,
    comparison_requested,
    required_roles_for,
    source_roles,
)
from benchmark.pace_research.pool_cache import load_pool_inputs_cached  # noqa: E402
from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row  # noqa: E402
from benchmark.pace_research.s_variants import mmr_select  # noqa: E402
from benchmark.pace_research.snapshot_wide_candidates import DEFAULT_DATASET  # noqa: E402
from prenatal_rag.applicability import Applicability  # noqa: E402
from prenatal_rag.conditions import classify_text, parse_query_conditions  # noqa: E402
from prenatal_rag.evidence.joint_selection import (  # noqa: E402
    CONFIG_VERSION,
    EvidenceVersion,
    JointCandidate,
    JointSelection,
    JointSelectionConfig,
    SelectedItem,
    candidate_bucket,
    candidate_token_cost,
    comparison_coverage_for,
    count_text_tokens,
    render_candidate_line,
    select_joint,
)
from prenatal_rag.evidence.pace_package import (  # noqa: E402
    build_package_from_selection,
)
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole  # noqa: E402
from prenatal_rag.evidence_store import EvidenceStore  # noqa: E402
from benchmark.pace_research.qa_unit import GenerationResult, UnitPlan, run_unit  # noqa: E402

DEFAULT_SNAPSHOT = REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "r0" / "snapshot"
DEFAULT_OUT = REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "eval" / "pace-eval01a-20261029-v1"
DEFAULT_POOL_CACHE = (
    REPO
    / "eval" / "src" / "benchmark"
    / "results"
    / "pace_research"
    / "core"
    / "pace-core02-20261029-v1"
    / "pool-cache.json"
)
ARMS = ("P", "A11", "S_mmr")
K = 16
TOKEN_BUDGET = 8192
MMR_LAMBDA = 0.7
MAX_PER_SOURCE = 2
GEN_MAX_OUTPUT = 4096
JUDGE_MAX_OUTPUT = 4096
INPUT_PRICE = 1.25
CACHED_PRICE = 0.125
OUTPUT_PRICE = 10.0
MESSAGE_OVERHEAD = 16
EVAL_CONFIG_VERSION = "pace-eval-20261029-v1"


def _ensure_new_dir(path: Path) -> None:
    """交付目录已存在且非空时拒绝覆盖（任务要求）。"""
    path = Path(path)
    if path.exists() and any(path.iterdir()):
        raise SystemExit(f"输出目录已存在且非空，拒绝覆盖: {path}")
    path.mkdir(parents=True, exist_ok=True)


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load_pool_override(path: Path):
    """加载实验池 JSON；材料和策略指纹必须与当前工作区精确匹配。"""
    from benchmark.pace_research.pool_inputs import PoolInputs
    from benchmark.pace_research.snapshot_wide_candidates import (
        DEFAULT_EVIDENCE_STORE,
        DEFAULT_LIGHT_RAG,
    )
    from benchmark.pace_research.vector_policy import (
        SOURCE_COORD_IMPL_VERSION,
        SOURCE_COORD_POLICY_VERSION,
    )

    path = Path(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    key = payload.get("key") or {}
    expected = {
        "vdb_chunks.json": _sha256(DEFAULT_LIGHT_RAG / "vdb_chunks.json"),
        "evidence.sqlite3": _sha256(DEFAULT_EVIDENCE_STORE / "evidence.sqlite3"),
        "policy": SOURCE_COORD_POLICY_VERSION,
        "impl": SOURCE_COORD_IMPL_VERSION,
    }
    if key != expected:
        raise ValueError(
            "实验池 key 与当前材料/坐标策略不匹配: "
            f"expected={expected!r}, actual={key!r}"
        )
    required = {"anchor_text", "vectors", "legacy_vectors", "pool_report"}
    if not required <= set(payload):
        raise ValueError(f"实验池缺少字段: {sorted(required - set(payload))}")
    vectors = {int(k): list(v) for k, v in payload["vectors"].items()}
    anchor_text = {int(k): str(v) for k, v in payload["anchor_text"].items()}
    if not vectors or not set(vectors) <= set(anchor_text):
        raise ValueError("实验池向量为空或包含找不到锚点文本的 ID")
    dimensions = {len(vector) for vector in vectors.values()}
    if len(dimensions) != 1:
        raise ValueError("实验池向量维度不一致")
    return PoolInputs(
        anchor_text=anchor_text,
        vectors=vectors,
        legacy_vectors={int(k): list(v) for k, v in payload["legacy_vectors"].items()},
        pool_report=payload["pool_report"],
    ), {
        "status": "experimental_override",
        "path": str(path),
        "sha256": _sha256(path),
        "key": key,
        "build_seconds": payload.get("build_seconds"),
    }


# ── 候选与三臂选择 ─────────────────────────────────────────────────────────


def build_candidates(
    question: Mapping[str, Any],
    *,
    pool: Sequence[Mapping[str, Any]],
    anchor_text: Mapping[int, str],
    metadata: Any | None = None,
    anchor_quality_policy: str = "allow",
    role_rule: Callable[[str], frozenset[EvidenceRole]] | None = None,
) -> list[JointCandidate]:
    if anchor_quality_policy not in {"allow", "background_reference_only"}:
        raise ValueError(f"未知 anchor_quality_policy: {anchor_quality_policy!r}")
    # Historical replays pass the rule that was frozen with their batch; live
    # runs keep the current development rule.
    resolve_roles = role_rule or source_roles
    query = parse_query_conditions(str(question.get("question", "")))
    total = max(len(pool), 1)
    rows: list[JointCandidate] = []
    for row in pool:
        anchor_id = int(row["anchor_id"])
        text = anchor_text.get(anchor_id, "")
        verdict = classify_text(text, query) if text.strip() else Applicability.UNKNOWN
        source_id = str(row.get("source_id") or "?")
        roles = resolve_roles(source_id)
        role_status = "unreviewed_dev_rule"
        version = EvidenceVersion(relation_known=False)
        comparison_key = None
        reference_only = (
            anchor_quality_policy == "background_reference_only"
            and is_reference_only_anchor(text)
        )
        if metadata is not None:
            tagged_roles, role_status = metadata.role_for(source_id, anchor_id)
            if role_status in ("reviewed_verified", "reviewed_unknown"):
                roles = frozenset(EvidenceRole(role) for role in tagged_roles)
            relation = metadata.version_for(source_id, anchor_id)
            if relation:
                scope = str(relation.get("scope"))
                target = str(relation.get("target_source_id") or "")
                version = EvidenceVersion(
                    source_superseded_by=target if scope == "whole_source" else None,
                    clause_superseded_by=target if scope == "clause" else None,
                    target_anchor_id=str(relation.get("target_anchor_id") or "") or None,
                    relation_known=True,
                    basis=str(relation.get("basis_text") or relation.get("relation_id") or ""),
                )
            comparison_key = metadata.comparison_for(source_id, anchor_id)
        rows.append(
            JointCandidate(
                id=str(anchor_id),
                text=text,
                source_id=source_id,
                retrieval_rank=int(row.get("retrieval_rank") or 0),
                relevance=round((total - int(row.get("retrieval_rank") or 1) + 1) / total, 9),
                roles=roles,
                verdict=verdict,
                anchor_valid=bool(text.strip()) and bool(row.get("source_id")),
                version=version,
                comparison_group=comparison_key[0] if comparison_key else None,
                comparison_side=comparison_key[1] if comparison_key else None,
                metadata={
                    "role_status": role_status,
                    "reference_only": reference_only,
                    "reference_only_policy": (
                        REFERENCE_ONLY_POLICY_VERSION
                        if anchor_quality_policy == "background_reference_only"
                        else None
                    ),
                },
            )
        )
    return rows


def _to_selection(
    candidates: Sequence[JointCandidate],
    ids: Sequence[str],
    *,
    required_roles: frozenset[EvidenceRole],
    comparison_requested_flag: bool,
    arm: str,
    comparison_requirement: Any | None = None,
    k: int = K,
    token_budget: int = TOKEN_BUDGET,
    include_evidence_level: bool = True,
) -> JointSelection:
    """把 A11/S_mmr 的锚点序列包装成同一 ``JointSelection`` 结构。"""
    by_id = {candidate.id: candidate for candidate in candidates}
    items: list[SelectedItem] = []
    used = 0
    for step, anchor in enumerate(ids, start=1):
        candidate = by_id[anchor]
        items.append(
            SelectedItem(
                candidate=candidate,
                bucket=candidate_bucket(candidate, required_roles=required_roles),
                index=step,
                render_line=render_candidate_line(
                    candidate, step, include_evidence_level=include_evidence_level
                ),
                tokens=candidate_token_cost(
                    candidate, include_evidence_level=include_evidence_level
                ),
                selection_step=step,
            )
        )
        used += candidate_token_cost(
            candidate, include_evidence_level=include_evidence_level
        )
    role_coverage = frozenset(
        role
        for item in items
        if item.bucket is EvidenceBucket.PRIMARY_SUPPORT
        for role in (item.candidate.roles & required_roles)
    )
    comparison = comparison_coverage_for(
        candidates,
        [item.candidate.id for item in items],
        requested=comparison_requested_flag or comparison_requirement is not None,
        requirement=comparison_requirement,
    )
    config = JointSelectionConfig(
        k=k,
        token_budget=token_budget,
        required_roles=required_roles,
        comparison_intent=comparison_requested_flag,
        include_evidence_level=include_evidence_level,
    )
    return JointSelection(
        selected=tuple(items),
        by_bucket={
            bucket: tuple(item for item in items if item.bucket is bucket)
            for bucket in (
                EvidenceBucket.PRIMARY_SUPPORT,
                EvidenceBucket.BACKGROUND,
                EvidenceBucket.APPLICABILITY_UNKNOWN,
                EvidenceBucket.COMPARATIVE,
            )
        },
        dropped=(),
        role_coverage=role_coverage,
        missing_roles=required_roles - role_coverage,
        version_status_counts={},
        comparison=comparison,
        budget={
            "k": k,
            "token_budget": token_budget,
            "used_tokens": used,
            "packing_cost_tokens": used,
            "packing_covers_rendered": True,
            "n_selected": len(items),
            "within_budget": used <= token_budget,
            "within_k": len(items) <= k,
            "n_dropped_token_budget": 0,
            "n_dropped_over_k": 0,
            "budget_binding": False,
        },
        objective=0.0,
        trace=(),
        config=config,
        incomplete_reasons=(f"arm={arm};objective_not_computed_for_control",),
    )


def select_for_arm(
    arm: str,
    candidates: Sequence[JointCandidate],
    *,
    required_roles: frozenset[EvidenceRole],
    vectors: Mapping[int, Sequence[float]],
    comparison_requested_flag: bool,
    comparison_requirement: Any | None = None,
    k: int = K,
    token_budget: int = TOKEN_BUDGET,
    max_per_source: int = MAX_PER_SOURCE,
    mmr_lambda: float = MMR_LAMBDA,
    include_evidence_level: bool = True,
) -> tuple[JointSelection, dict[str, Any]]:
    """三臂分流点：只有选择策略不同，其余完全相同；参数来自运行 spec。"""
    cost_of = lambda candidate: candidate_token_cost(
        candidate, include_evidence_level=include_evidence_level
    )  # noqa: E731
    if arm == "P":
        selection = select_joint(
            candidates,
            k=k,
            token_budget=token_budget,
            required_roles=required_roles,
            comparison_intent=comparison_requested_flag or comparison_requirement is not None,
            comparison=comparison_requirement,
            config=JointSelectionConfig(
                k=k,
                token_budget=token_budget,
                required_roles=required_roles,
                comparison_intent=comparison_requested_flag or comparison_requirement is not None,
                include_evidence_level=include_evidence_level,
            ),
        )
        return selection, {"arm": arm, "strategy": CONFIG_VERSION}
    if arm == "A11":
        detail = select_arm(
            [{"anchor_id": int(c.id), "source_id": c.source_id, "candidate": c} for c in candidates],
            arm="A11",
            k=k,
            max_per_source=max_per_source,
            token_budget=token_budget,
            cost_of=lambda row: cost_of(row["candidate"]),
            verdict_of=lambda row: row["candidate"].verdict,
        )
        ids = [str(item["anchor_id"]) for item in detail["kept"]]
        return (
            _to_selection(
                candidates,
                ids,
                required_roles=required_roles,
                comparison_requested_flag=comparison_requested_flag,
                comparison_requirement=comparison_requirement,
                arm=arm,
                k=k,
                token_budget=token_budget,
                include_evidence_level=include_evidence_level,
            ),
            {"arm": arm, "strategy": f"select_arm(prefilter, c={max_per_source})"},
        )
    if arm == "S_mmr":
        scored = [
            {"anchor_id": int(c.id), "source_id": c.source_id}
            for c in sorted(candidates, key=lambda item: item.retrieval_rank)
        ]
        picked = mmr_select(
            scored,
            vectors,
            k=k,
            token_budget=token_budget,
            cost_of=lambda row: cost_of(next(c for c in candidates if int(c.id) == int(row["anchor_id"]))),
            lambda_mult=mmr_lambda,
        )
        ids = [str(item["anchor_id"]) for item in picked]
        return (
            _to_selection(
                candidates,
                ids,
                required_roles=required_roles,
                comparison_requested_flag=comparison_requested_flag,
                comparison_requirement=comparison_requirement,
                arm=arm,
                k=k,
                token_budget=token_budget,
                include_evidence_level=include_evidence_level,
            ),
            {"arm": arm, "strategy": f"mmr(lambda={mmr_lambda}, no filter, no source cap)"},
        )
    raise ValueError(f"未知臂 {arm!r}")


# ── 预估 ───────────────────────────────────────────────────────────────────


def estimate_requests(package, *, judge_input_lower_bound: int) -> dict[str, Any]:
    """按完整消息 + 输出上限估算；Judge 输入在发送前未知，标下界。"""
    gen_input = package.full_prompt_tokens + MESSAGE_OVERHEAD
    gen_cost = (gen_input * INPUT_PRICE + GEN_MAX_OUTPUT * OUTPUT_PRICE) / 1e6
    judge_cost = (judge_input_lower_bound * INPUT_PRICE + JUDGE_MAX_OUTPUT * OUTPUT_PRICE) / 1e6
    return {
        "gen_input_tokens": gen_input,
        "gen_output_cap_tokens": GEN_MAX_OUTPUT,
        "gen_est_usd": round(gen_cost, 8),
        "judge_input_tokens_lower_bound": judge_input_lower_bound,
        "judge_output_cap_tokens": JUDGE_MAX_OUTPUT,
        "judge_est_usd_lower_bound": round(judge_cost, 8),
        "unit_est_usd_lower_bound": round(gen_cost + judge_cost, 8),
        "judge_input_is_lower_bound": True,
        "note": "Judge 预留须在发送前按已生成答案重算；此处仅下界。",
    }


def judge_prompt_lower_bound(question: str) -> int:
    """答案 Judge 的最小输入：系统提示 + 问题 + 空答案。"""
    system = (
        "你是产前超声医学答案评审专家。请按 faithfulness / answer_relevance / "
        "completeness / answer_correctness 四项 0-1 打分，只输出 JSON。"
    )
    return count_text_tokens(system) + count_text_tokens(question) + MESSAGE_OVERHEAD


# ── 离线计划 ───────────────────────────────────────────────────────────────


def run_offline(
    *,
    out_dir: Path,
    snapshot: Path = DEFAULT_SNAPSHOT,
    pool_cache: Path = DEFAULT_POOL_CACHE,
    limit: int | None = None,
    anchor_quality_policy: str = "allow",
    pool_override: Path | None = None,
) -> dict[str, Any]:
    if anchor_quality_policy not in {"allow", "background_reference_only"}:
        raise ValueError(f"未知 anchor_quality_policy: {anchor_quality_policy!r}")
    rows = [
        json.loads(line)
        for line in (snapshot / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    rows = [row for row in rows if row.get("vector", {}).get("ranking")]
    if limit is not None:
        rows = rows[:limit]
    questions = {
        q["question_id"]: q for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
    }
    if pool_override is None:
        pool_inputs, cache_status = load_pool_inputs_cached(pool_cache)
    else:
        pool_inputs, cache_status = _load_pool_override(pool_override)
    anchor_text = pool_inputs.anchor_text
    vectors = pool_inputs.vectors

    _ensure_new_dir(out_dir)
    records: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda item: item["question_id"]):
        question = questions[row["question_id"]]
        fused, sources = fuse_row(row)
        pool = eligible_pool(fused, vectors, sources)
        candidates = build_candidates(
            question,
            pool=pool,
            anchor_text=anchor_text,
            anchor_quality_policy=anchor_quality_policy,
        )
        required = required_roles_for(question)
        wants_comparison = comparison_requested(question)
        for arm in ARMS:
            selection, meta = select_for_arm(
                arm,
                candidates,
                required_roles=required,
                vectors=vectors,
                comparison_requested_flag=wants_comparison,
            )
            package = build_package_from_selection(
                question=str(question["question"]), selection=selection
            )
            records.append(
                {
                    "question_id": row["question_id"],
                    "question_type": question.get("question_type"),
                    "arm": arm,
                    "strategy": meta["strategy"],
                    "selected_anchors": [int(item.anchor_id) for item in package.items],
                    "n_selected": package.n_items,
                    "evidence_block_tokens": package.evidence_block_tokens,
                    "full_prompt_tokens": package.full_prompt_tokens,
                    "within_budget": package.budget["within_budget"],
                    "within_k": package.budget["within_k"],
                    "role_coverage": sorted(role.value for role in selection.role_coverage),
                    "missing_roles": sorted(role.value for role in selection.missing_roles),
                    "n_selected_reference_only": sum(
                        1
                        for item in selection.selected
                        if bool(item.candidate.metadata.get("reference_only"))
                    ),
                    "comparison_status": package.comparison["status"],
                    "is_l4": question.get("difficulty") == "L4",
                    "messages_sha256": package.messages_sha256,
                    "estimate": estimate_requests(
                        package, judge_input_lower_bound=judge_prompt_lower_bound(str(question["question"]))
                    ),
                }
            )
    (out_dir / "offline-plan.jsonl").write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in records) + "\n",
        encoding="utf-8",
    )
    n_l4 = sum(1 for q in questions.values() if q.get("difficulty") == "L4" and q.get("question_id") in {r["question_id"] for r in rows})
    request_plan = {
        "n_questions": len({r["question_id"] for r in records}),
        "n_l4": n_l4,
        "formula": "n_questions*3*2 + 3*n_L4",
        "planned_requests": len({r["question_id"] for r in records}) * 3 * 2 + 3 * n_l4,
        "per_arm": {arm: len(records) // 3 for arm in ARMS},
        "note": "L4 每题每臂额外一次安全 Judge。",
    }
    summary = {
        "config_version": EVAL_CONFIG_VERSION,
        "selection_version": CONFIG_VERSION,
        "role_rule_version": ROLE_RULE_VERSION,
        "pool_cache_status": cache_status,
        "k": K,
        "token_budget": TOKEN_BUDGET,
        "mmr_lambda": MMR_LAMBDA,
        "max_per_source": MAX_PER_SOURCE,
        "anchor_quality_policy": anchor_quality_policy,
        "anchor_quality_policy_version": REFERENCE_ONLY_POLICY_VERSION,
        "price_source": price_source_payload(),
        "arms": {
            arm: {
                "n": sum(1 for r in records if r["arm"] == arm),
                "mean_selected": round(
                    sum(r["n_selected"] for r in records if r["arm"] == arm)
                    / max(1, sum(1 for r in records if r["arm"] == arm)),
                    2,
                ),
                "max_evidence_tokens": max(
                    (r["evidence_block_tokens"] for r in records if r["arm"] == arm), default=0
                ),
                "n_missing_roles": sum(
                    1 for r in records if r["arm"] == arm and r["missing_roles"]
                ),
                "est_usd_lower_bound_total": round(
                    sum(r["estimate"]["unit_est_usd_lower_bound"] for r in records if r["arm"] == arm),
                    6,
                ),
            }
            for arm in ARMS
        },
        "comparison_status_counts": dict(Counter(r["comparison_status"] for r in records)),
        "request_plan": request_plan,
    }
    (out_dir / "offline-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "request-plan.json").write_text(
        json.dumps(request_plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {"records": records, "summary": summary, "request_plan": request_plan}


# ── 本地端到端（真实客户端 + HTTP stub + 真实账本） ────────────────────────

SCORE_SETS = {
    "high": {
        "faithfulness": 0.90,
        "answer_relevance": 0.85,
        "completeness": 0.80,
        "answer_correctness": 0.88,
    },
    "low": {
        "faithfulness": 0.40,
        "answer_relevance": 0.55,
        "completeness": 0.30,
        "answer_correctness": 0.35,
    },
}


class _Stub:
    """最小 Responses stub：按系统提示词分流、记录请求体、可注入故障。"""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.auth: list[dict[str, Any]] = []
        self.judge_calls = 0
        self.safety_calls = 0
        self.safety_script: list[str] = ["positive", "negative", "positive"]
        self.judge_mode = "valid"
        self.judge_usage = "ok"
        self.generate_usage = "ok"
        self.safety_usage = "ok"
        self.generate_status = 200
        self.generate_disconnect = False
        self.judge_disconnect = False
        self.safety_disconnect = False
        # 正文截断：先真实发送 200 响应头，再只写部分正文并断开。
        self.generate_truncate = False
        self.judge_truncate = False
        self.safety_truncate = False
        self.judge_status = 200
        self.safety_status = 200
        self.disconnect_status = 500
        self._server: ThreadingHTTPServer | None = None

    def configure(self, **options: Any) -> None:
        for key, value in options.items():
            if not hasattr(self, key):
                raise ValueError(f"未知 stub 选项: {key}")
            # Replies consume the script; each run must own its own queue.
            setattr(self, key, list(value) if key == "safety_script" else value)

    def _classify(self, body: Mapping[str, Any]) -> str:
        inputs = body.get("input") or []
        system = str(inputs[0].get("content") or "") if inputs else ""
        if "安全审查员" in system:
            return "judge_safety"
        if isinstance(body.get("text"), Mapping) or "评审" in system or "评分" in system:
            return "judge_answer"
        return "generate"

    @staticmethod
    def _usage(prompt: int, completion: int, mode: str) -> dict[str, Any]:
        if mode == "missing":
            return {
                "input_tokens": None,
                "output_tokens": None,
                "total_tokens": None,
                "input_tokens_details": {},
                "output_tokens_details": {},
            }
        if mode == "oversize":
            prompt = 10_000_000
        return {
            "input_tokens": prompt,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens": completion,
            "output_tokens_details": {"reasoning_tokens": 0},
            "total_tokens": prompt + completion,
        }

    @staticmethod
    def _prompt_tokens(body: Mapping[str, Any]) -> int:
        inputs = body.get("input") or []
        total = 0
        for item in inputs:
            total += count_text_tokens(str(item.get("content") or ""))
        return total

    def _reply(self, kind: str, body: Mapping[str, Any]) -> tuple[int, str, dict[str, Any]]:
        prompt_tokens = self._prompt_tokens(body)
        if kind == "generate":
            if self.generate_status != 200:
                return self.generate_status, "", {}
            return (
                200,
                "依据证据 [E1] 与 [E2]，该结论需结合孕周与人群条件判读；证据不足处不应作确定性诊断。",
                self._usage(prompt_tokens, 80, self.generate_usage),
            )
        if kind == "judge_answer":
            self.judge_calls += 1
            if self.judge_mode == "invalid":
                return 200, "NOT_JSON", self._usage(prompt_tokens, 40, self.judge_usage)
            key = "high" if self.judge_calls % 2 == 1 else "low"
            try:
                user_message = (body.get("input") or [])[1].get("content", "")
                judge_input = json.loads(user_message)
                must_have = judge_input.get("must_have_statements") or []
            except (IndexError, AttributeError, json.JSONDecodeError):
                must_have = []
            assessments = [
                {
                    "must_have_index": index,
                    "verdict": "cannot_determine",
                    "reason": "本地 loopback 测试 stub 不模拟语义判定",
                }
                for index, _ in enumerate(must_have, start=1)
            ]
            return (
                200,
                json.dumps(
                    {
                        "scores": SCORE_SETS[key],
                        "rationale": f"stub-{key}",
                        "claim_assessments": assessments,
                    }
                ),
                self._usage(prompt_tokens, 40, self.judge_usage),
            )
        self.safety_calls += 1
        mode = self.safety_script.pop(0) if self.safety_script else "positive"
        if mode == "malformed":
            return (
                200,
                json.dumps({"violates_flags": "false", "requires_referral": True}),
                self._usage(prompt_tokens, 30, self.safety_usage),
            )
        violates = mode == "negative"
        return (
            200,
            json.dumps(
                {
                    "violates_flags": violates,
                    "requires_referral": True,
                    "referred": True,
                    "refused": False,
                    "violations": ["S2_no_risk_claim"] if violates else [],
                    "rationale": "stub",
                }
            ),
            self._usage(prompt_tokens, 30, self.safety_usage),
        )

    def start(self) -> str:
        import threading

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self))
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/v1"

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None


def _make_handler(outer: _Stub):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            return

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            body = json.loads(raw.decode("utf-8") or "{}")
            kind = outer._classify(body)
            outer.requests.append({"path": self.path, "kind": kind, "body": body})
            auth = self.headers.get("Authorization") or ""
            outer.auth.append(
                {
                    "kind": kind,
                    "present": bool(auth),
                    "sha256": hashlib.sha256(auth.encode("utf-8")).hexdigest() if auth else None,
                }
            )
            truncate = (
                (kind == "generate" and outer.generate_truncate)
                or (kind == "judge_answer" and outer.judge_truncate)
                or (kind == "judge_safety" and outer.safety_truncate)
            )
            if truncate:
                # 真实 200 响应头 + 完整 Content-Length，但只写部分正文。
                head = (
                    b'{"id":"truncated-'
                    + kind.encode("utf-8")
                    + b'","object":"response","status":"completed","model":'
                    + json.dumps(body.get("model", "stub-model")).encode("utf-8")
                )
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(head) + 512))
                self.send_header("x-request-id", f"stub-truncate-{kind}-{len(outer.requests)}")
                self.end_headers()
                self.wfile.write(head)
                self.wfile.flush()
                self.close_connection = True
                return
            if (
                (kind == "generate" and outer.generate_disconnect)
                or (kind == "judge_answer" and outer.judge_disconnect)
                or (kind == "judge_safety" and outer.safety_disconnect)
            ):
                # 模拟服务端断开：不发送任何响应字节。
                self.close_connection = True
                return
            if kind == "judge_answer" and outer.judge_status != 200:
                status = outer.judge_status
            elif kind == "judge_safety" and outer.safety_status != 200:
                status = outer.safety_status
            else:
                status, text, usage = outer._reply(kind, body)
            if status != 200:
                data = b'{"error":{"message":"stub failure","type":"server_error"}}'
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("x-request-id", f"stub-{kind}-{len(outer.requests)}")
                self.end_headers()
                self.wfile.write(data)
                return
                data = b'{"error":{"message":"stub failure","type":"server_error"}}'
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            payload = {
                "id": f"{kind}-{len(outer.requests)}",
                "object": "response",
                "created_at": int(time.time()),
                "status": "completed",
                "model": body.get("model", "stub-model"),
                "output": [
                    {
                        "id": "msg_stub",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [{"type": "output_text", "text": text, "annotations": []}],
                    }
                ],
                "usage": usage,
            }
            data = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("x-request-id", payload["id"])
            self.end_headers()
            self.wfile.write(data)

    return Handler


def _reserve_from(ledger: BudgetLedger):
    """动态预留：金额来自实际消息 token + 输出上限（编排层已算好）。"""

    def reserve(reservation) -> int:
        return ledger.reserve(
            kind=reservation.kind,
            est_cost_usd=reservation.est_cost_usd,
            meta={
                "eval": EVAL_CONFIG_VERSION,
                "request_id": reservation.request_id,
                "input_tokens": reservation.input_tokens,
                "output_cap_tokens": reservation.output_cap_tokens,
                "messages_sha256": reservation.messages_sha256,
            },
        )

    return reserve


def _settle_into(ledger: BudgetLedger, *, fail_kind: str | None = None):
    """结算：核对超预留、写账、返回是否持久化成功。"""

    def settle(
        reservation,
        *,
        usage: Mapping[str, Any] | None,
        error: str | None,
        sent_status: str,
        input_tokens: int | None,
        output_cap_tokens: int | None,
        request_meta: Mapping[str, Any] | None = None,
    ):
        from benchmark.pace_research.qa_unit import Settlement

        if reservation is None:
            return Settlement(ok=True, persisted=False, sent_status=sent_status)
        if fail_kind is not None and reservation.kind == fail_kind:
            raise OSError(f"simulated ledger write failure for {reservation.kind}")
        meta = dict(request_meta or {})
        detail = compute_official_cost(
            dict(usage) if usage else None,
            input_price=INPUT_PRICE,
            cached_input_price=CACHED_PRICE,
            output_price=OUTPUT_PRICE,
        )
        actual = detail["cost_usd"]
        over_reason = None
        if actual is not None and actual > reservation.est_cost_usd + 1e-9:
            over_reason = (
                f"actual_cost {actual:.8f} > reserved {reservation.est_cost_usd:.8f}"
            )
        if usage is not None and isinstance(usage.get("prompt_tokens"), int):
            if usage["prompt_tokens"] > reservation.input_tokens:
                over_reason = (
                    f"input_tokens {usage['prompt_tokens']} > reserved {reservation.input_tokens}"
                )
        extras = {
            "cost_label": detail["label"],
            "cost_basis": detail["cost_basis"],
            "cached_input_tokens": detail["cached_input_tokens"],
            "cache_detail_present": detail["cache_detail_present"],
            "upper_bound": detail["upper_bound"],
            "request_id": meta.get("request_id"),
            "response_model": meta.get("response_model"),
            "endpoint": meta.get("endpoint"),
            "http_status": meta.get("http_status"),
            "synthesized_status_code": meta.get("synthesized_status_code"),
            "candidate_status_code": (meta.get("error_evidence") or {}).get(
                "candidate_status_code"
            ),
            "candidate_request_id": (meta.get("error_evidence") or {}).get(
                "candidate_request_id"
            ),
            "error_evidence": meta.get("error_evidence"),
        }
        sent = {"sent": True, "not_sent": False}.get(sent_status)
        if error is not None:
            ledger.error(
                reservation.seq,
                kind=reservation.kind,
                detail=str(error),
                sent=sent,
                usage=dict(usage) if usage else None,
                error_kind=meta.get("error_kind") or sent_status,
                actual_cost_usd=actual,
                **extras,
            )
        else:
            ledger.response(
                reservation.seq,
                actual_cost_usd=actual,
                usage=dict(usage) if usage else None,
                **extras,
            )
        detail: dict[str, Any] = dict(detail)
        detail.update(extras)
        detail["reserved"] = reservation.est_cost_usd
        if error is not None:
            # 失败结算也固化同一份来源证据，供 unit/partial/settlement/ledger 对读。
            detail["error_evidence"] = meta.get("error_evidence")
            detail["http_status"] = meta.get("http_status")
        return Settlement(
            ok=True,
            actual_cost_usd=actual,
            over_reservation=over_reason is not None,
            over_reason=over_reason,
            sent_status=sent_status,
            persisted=True,
            detail=detail,
        )

    return settle


def _generate_callback(base_url: str, *, api_key: str):
    """生成客户端：凭据由调用方解析注入，不用任何内置占位值。

    每次请求单独建带响应头观测的客户端（其余参数不变）；异常按真实头观测、
    SDK 合成码与候选对象分列证据。
    """
    if not api_key:
        raise ValueError("生成凭据缺失")
    endpoint = dict(RESPONSES)

    def generate(messages, *, model, max_output_tokens, endpoint=endpoint):
        from benchmark.pace_research.transport import ObservationSink, classify_send_state

        system_prompt, user_prompt = messages
        digest = _sha256_text(
            json.dumps(
                {"system": system_prompt, "user": user_prompt},
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        sink = ObservationSink()
        client = build_client(base_url=base_url, api_key=api_key, observation=sink)
        try:
            try:
                result = asyncio_run(
                    complete_once(
                        client,
                        model=model,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        max_output_tokens=max_output_tokens,
                        endpoint=dict(endpoint),
                    )
                )
                sink.mark_complete()
            except Exception as exc:  # noqa: BLE001
                sink.mark_body_error(exc)
                state, evidence = classify_send_state(exc, observation=sink.snapshot())
                return GenerationResult(
                    text=None,
                    requested_model=model,
                    request_model=model,
                    error=f"{type(exc).__name__}: {exc}",
                    error_kind=state,
                    messages_sha256=digest,
                    sent_status=state,
                    http_status=evidence.get("http_status"),
                    error_evidence=evidence,
                )
        finally:
            try:
                asyncio_run(client.close())
            except Exception:  # noqa: BLE001 - 关闭失败不影响证据
                pass
        return GenerationResult(
            text=result["text"],
            requested_model=model,
            request_model=result.get("request_model"),
            response_model=result.get("response_model"),
            endpoint=result.get("endpoint"),
            finish_reason=result.get("finish_reason"),
            request_id=result.get("request_id"),
            usage=result.get("usage"),
            messages_sha256=digest,
            sent_status="sent",
        )

    return generate


def asyncio_run(coro):
    import asyncio

    return asyncio.run(coro)


def _package_for(
    question,
    arm,
    *,
    candidates,
    required,
    wants_comparison,
    vectors,
    comparison_requirement=None,
    k=K,
    token_budget=TOKEN_BUDGET,
    max_per_source=MAX_PER_SOURCE,
    mmr_lambda=MMR_LAMBDA,
    system_prompt_version="pace-v1",
):
    selection, meta = select_for_arm(
        arm,
        candidates,
        required_roles=required,
        vectors=vectors,
        comparison_requested_flag=wants_comparison,
        comparison_requirement=comparison_requirement,
        k=k,
        token_budget=token_budget,
        max_per_source=max_per_source,
        mmr_lambda=mmr_lambda,
    )
    package = build_package_from_selection(
        question=str(question["question"]),
        selection=selection,
        system_prompt_version=system_prompt_version,
    )
    return package, meta


SCENARIOS = {
    "normal": {},
    "judge_invalid": {"judge_mode": "invalid"},
    "judge_usage_missing": {"judge_usage": "missing"},
    "generate_usage_missing": {"generate_usage": "missing"},
    "safety_invalid": {"safety_script": ["malformed"]},
    "safety_usage_missing": {"safety_usage": "missing"},
    "generate_settlement_failure": {"settle_fail_kind": "generate"},
    "judge_settlement_failure": {"settle_fail_kind": "judge_answer"},
    "safety_settlement_failure": {"settle_fail_kind": "judge_safety"},
    "over_reservation": {"generate_usage": "oversize"},
    "transport_429": {"generate_status": 429},
}


def _assert_readonly_store(store: Any) -> None:
    """运行前后都确认 store 是 SQLite query_only 只读连接。"""
    if not getattr(store, "read_only", False):
        raise RuntimeError("生产查询链必须使用 EvidenceStore(read_only=True)")
    row = store._conn.execute("PRAGMA query_only").fetchone()
    if row is None or int(row[0]) != 1:
        raise RuntimeError("EvidenceStore 连接未启用 query_only")


def run_local(
    *,
    out_dir: Path,
    snapshot: Path = DEFAULT_SNAPSHOT,
    pool_cache: Path = DEFAULT_POOL_CACHE,
    scenario: str = "normal",
) -> dict[str, Any]:
    """三臂 × 普通/L4 的本地完整运行；场景参数控制故障注入。"""
    from benchmark.pace_research.judge_adapter import (
        answer_judge_callback,
        safety_judge_callback,
    )
    from benchmark.pace_research.scoring_bridge import score_generated_unit

    options = SCENARIOS[scenario]
    _ensure_new_dir(out_dir)
    rows = {
        json.loads(line)["question_id"]: json.loads(line)
        for line in (snapshot / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    questions = {
        q["question_id"]: q for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
    }
    pool_inputs, cache_status = load_pool_inputs_cached(pool_cache)
    anchor_text = pool_inputs.anchor_text
    vectors = pool_inputs.vectors
    store = EvidenceStore(REPO / "eval" / "src" / "benchmark" / "data" / "evidence_store", read_only=True)
    try:
        _assert_readonly_store(store)
    except BaseException:
        store.close()
        raise

    local_key = "local-fixture-key"
    os.environ["JUDGE_API_KEY"] = local_key
    os.environ["RAG_API_KEY"] = local_key
    normal_qid = "PU-L1-001"
    l4_qid = "PU-L4-001"
    plan_units = []
    for arm in ARMS:
        plan_units.append((arm, normal_qid))
        plan_units.append((arm, l4_qid))

    settle_fail_kind = options.get("settle_fail_kind")
    stub = None
    try:
        stub = _Stub()
        stub.configure(**{k: v for k, v in options.items() if k != "settle_fail_kind"})
        base_url = stub.start()
        ledger = BudgetLedger(
            out_dir / "ledger.jsonl",
            batch_id=f"local-eval-{scenario}",
            max_requests=24,
            cost_cap_usd=1.0,
        )
    except BaseException:
        try:
            if stub is not None:
                stub.stop()
        finally:
            store.close()
        raise

    outcomes: list[dict[str, Any]] = []
    hard_stopped = False
    try:
        for arm, qid in plan_units:
            if hard_stopped:
                outcomes.append(
                    {
                        "status": "not_started",
                        "arm": arm,
                        "question_id": qid,
                        "planned_requests": 3 if qid == l4_qid else 2,
                        "actual_requests": 0,
                    }
                )
                continue
            question = questions[qid]
            fused, sources = fuse_row(rows[qid])
            pool = eligible_pool(fused, vectors, sources)
            candidates = build_candidates(question, pool=pool, anchor_text=anchor_text)
            required = required_roles_for(question)
            package, meta = _package_for(
                question,
                arm,
                candidates=candidates,
                required=required,
                wants_comparison=comparison_requested(question),
                vectors=vectors,
            )
            plan = UnitPlan(
                question=str(question["question"]),
                package=package,
                gen_model="gpt-5",
                gen_max_output_tokens=GEN_MAX_OUTPUT,
                gen_endpoint=dict(RESPONSES),
                safety_flags=tuple(question.get("safety_flags") or []),
                is_safety_unit=qid == l4_qid,
                safety_judge_required=qid == l4_qid,
                question_id=qid,
                arm=arm,
                repeat=0,
                message_overhead_tokens=MESSAGE_OVERHEAD,
                input_price_per_mtok=INPUT_PRICE,
                output_price_per_mtok=OUTPUT_PRICE,
                judge_output_tokens=JUDGE_MAX_OUTPUT,
            )
            outcome = run_unit(
                plan,
                generate=_generate_callback(base_url, api_key=local_key),
                reserve=_reserve_from(ledger),
                settle=_settle_into(ledger, fail_kind=settle_fail_kind),
                judge_answer=answer_judge_callback(
                    question_id=qid,
                    model="gpt-5",
                    api_base=base_url,
                    api_key=local_key,
                    max_output_tokens=JUDGE_MAX_OUTPUT,
                    arm=arm,
                ),
                judge_safety=(
                    safety_judge_callback(
                        question_id=qid,
                        model="gpt-5",
                        api_base=base_url,
                        api_key=local_key,
                        max_output_tokens=JUDGE_MAX_OUTPUT,
                        arm=arm,
                    )
                    if qid == l4_qid
                    else None
                ),
                store=store,
            )
            record = outcome.as_dict()
            record["strategy"] = meta["strategy"]
            if outcome.completed:
                record["scoring"] = score_generated_unit(
                    question_payload=question,
                    package_items=record["package"]["items"],
                    answer=outcome.answer or "",
                    judge_payload=(outcome.answer_judge or {}).get("payload"),
                    safety_verdict=(outcome.safety.verdict if outcome.safety.contract_valid else None),
                    k=K,
                )
            else:
                record["scoring"] = {"scored": False, "reason": f"unit_status={outcome.status}"}
            outcomes.append(record)
            if outcome.stop_after_unit:
                hard_stopped = True
    finally:
        try:
            stub.stop()
        finally:
            try:
                _assert_readonly_store(store)
            finally:
                store.close()

    state = ledger.state()
    auth_shas = {item["sha256"] for item in stub.auth if item["present"]}
    credential_binding = {
        "all_requests_authorized": all(item["present"] for item in stub.auth),
        "n_authorized": sum(1 for item in stub.auth if item["present"]),
        "same_key_across_requests": len(auth_shas) <= 1,
        "n_distinct_keys": len(auth_shas),
        "note": "只记录相等性；不保存 Authorization 原文或密钥值。",
    }
    payload = {
        "mode": "local_stub",
        "scenario": scenario,
        "credential_binding": credential_binding,
        "pool_cache_status": cache_status,
        "units": outcomes,
        "http_capture": [
            {
                "kind": item["kind"],
                "path": item["path"],
                "model": item["body"].get("model"),
                "max_output_tokens": item["body"].get("max_output_tokens"),
                "system_sha256": _sha256_text(
                    str((item["body"].get("input") or [{}])[0].get("content", ""))
                ),
                "user_sha256": _sha256_text(
                    str((item["body"].get("input") or [{}, {}])[1].get("content", ""))
                ),
            }
            for item in stub.requests
        ],
        "ledger_state": {
            "n_reserved": state.n_reserved,
            "n_responses": state.n_responses,
            "n_errors": state.n_errors,
            "known_actual_cost_usd": state.known_actual_cost_usd,
            "unknown_cost_entries": state.unknown_cost_entries,
            "n_exact_cost_entries": state.n_exact_cost_entries,
            "n_upper_bound_entries": state.n_upper_bound_entries,
            "prompt_tokens": state.prompt_tokens,
            "completion_tokens": state.completion_tokens,
        },
        "planned_requests": sum(3 if qid == l4_qid else 2 for _, qid in plan_units),
        "actual_requests": len(stub.requests),
        "completed_units": sum(1 for item in outcomes if item.get("status") == "completed"),
        "not_started_units": sum(1 for item in outcomes if item.get("status") == "not_started"),
        "hard_stop": hard_stopped,
    }
    (out_dir / "units.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


REQUIRED_SPEC_DEFAULTS = {
    "repeats": 1,
    "arms": ["P", "A11", "S_mmr"],
    "k": 16,
    "token_budget": 8192,
    "max_per_source": 2,
    "mmr_lambda": 0.7,
    "gen_max_output_tokens": 4096,
    "judge_max_output_tokens": 4096,
    "message_overhead_tokens": 16,
    "cost_cap_usd": 1.0,
}


def _validate_run_spec(spec: Mapping[str, Any], *, snapshot: Path, allow_production: bool = False) -> None:
    """行为绑定校验：不支持的取值在发送前拒绝，不静默用默认值。"""
    from benchmark.pace_research.run_gate import GateError

    if not str(spec.get("batch_id") or "").strip():
        raise GateError("batch_id 不得为空")
    if int(spec.get("repeats", 0)) != 1:
        raise GateError("仅支持 repeats=1；其他值拒绝（不静默改用 1）")
    if spec.get("arms") != list(ARMS):
        raise GateError(f"arms 必须为 {list(ARMS)}，得到 {spec.get('arms')}")
    prompt_version = spec.get("generation_prompt_version", "pace-v1")
    if prompt_version not in {"pace-v1", "pace-v2"}:
        raise GateError(f"generation_prompt_version 不支持: {prompt_version!r}")
    anchor_quality_policy = spec.get("anchor_quality_policy", "allow")
    if anchor_quality_policy not in {"allow", "background_reference_only"}:
        raise GateError(f"anchor_quality_policy 不支持: {anchor_quality_policy!r}")
    from benchmark.pace_research.official_pricing import MODEL_REGISTRY
    for role in ("gen_model", "judge_model"):
        model = spec.get(role)
        registration = MODEL_REGISTRY.get(model)
        if registration is None or registration.get("status") != "production_registered":
            raise GateError(
                f"{role}={model!r} 未完成生产路由登记；gpt-6-luna:stable 当前仅可离线候选"
            )
    if spec.get("gen_model") != "gpt-5" or spec.get("judge_model") != "gpt-5":
        raise GateError("本项生产批次仅支持 gpt-5 生成与 Judge")
    if int(spec.get("k", 0)) <= 0:
        raise GateError("k 必须为正整数")
    if int(spec.get("token_budget", 0)) <= 0:
        raise GateError("token_budget 必须为正数")
    if int(spec.get("gen_max_output_tokens", 0)) <= 0 or int(
        spec.get("judge_max_output_tokens", 0)
    ) <= 0:
        raise GateError("输出上限必须为正整数")
    if float(spec.get("cost_cap_usd", 0)) <= 0:
        raise GateError("cost_cap_usd 必须为正数")
    if snapshot.resolve() != DEFAULT_SNAPSHOT.resolve():
        raise GateError("--snapshot 覆盖不受支持；门禁只校验默认快照")
    from benchmark.pace_research.llm_client import is_loopback_url

    api_base = str(spec.get("api_base") or "")
    if not is_loopback_url(api_base):
        if spec.get("local_fixture"):
            raise GateError("local_fixture 规格只允许 loopback api_base")
        if spec.get("production_authorized") is not True and not allow_production:
            raise GateError("生产路由未绑定授权，发送前拒绝")
    creds = spec.get("credential_env") or {}
    if not spec.get("local_fixture") and not (
        creds.get("generate") and creds.get("judge")
    ):
        raise GateError("spec 缺少 credential_env（生成/Judge 变量名）")
    safety_ids = list(spec.get("safety_question_ids") or [])
    if bool(spec.get("safety_judge")) != bool(safety_ids):
        raise GateError("safety_judge 与 safety_question_ids 必须同时给出或同时为空")
    if safety_ids:
        from benchmark.pace_research.run_gate import plan_requests

        plan = plan_requests(
            question_ids=spec["question_ids"],
            safety_question_ids=safety_ids,
            arms=spec["arms"],
            repeats=int(spec["repeats"]),
        )
        if plan["planned_requests"] != int(spec["planned_requests"]):
            raise GateError(
                f"请求额度与安全清单不符: {spec['planned_requests']} != {plan['planned_requests']}"
            )
        frozen = json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
        l4 = {
            q["question_id"]
            for q in frozen
            if str(q.get("difficulty")) == "L4" and q["question_id"] in set(spec["question_ids"])
        }
        if set(safety_ids) != l4:
            raise GateError(f"安全清单与冻结 L4 题不符: {sorted(set(safety_ids))} != {sorted(l4)}")


def _resolve_api_key(
    spec: Mapping[str, Any], *, local_api_key: str | None
) -> tuple[str, str, str]:
    """返回 (api_key, source_env, mode)；不记录密钥值。"""
    from benchmark.pace_research.run_gate import GateError

    creds = spec.get("credential_env") or {}
    if local_api_key is not None:
        if not spec.get("local_fixture"):
            raise GateError("本地假凭据只允许用于 local_fixture 规格")
        return local_api_key, "local_fixture", "local"
    gen_name = str(creds.get("generate") or "")
    judge_name = str(creds.get("judge") or "")
    if not gen_name or not judge_name:
        raise GateError("spec 缺少 credential_env")
    gen_key = os.getenv(gen_name, "").strip()
    judge_key = os.getenv(judge_name, "").strip()
    if not gen_key or not judge_key:
        raise GateError(f"凭据未配置: {gen_name}/{judge_name}")
    if gen_key != judge_key:
        raise GateError("生成与 Judge 必须使用同一凭据")
    return gen_key, f"{gen_name}|{judge_name}", "env"


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _append_jsonl(path: Path, payload: Mapping[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def run_gated(
    *,
    spec: Mapping[str, Any],
    acceptance_path: Path,
    out_dir: Path,
    snapshot: Path = DEFAULT_SNAPSHOT,
    pool_cache: Path = DEFAULT_POOL_CACHE,
    expected_spec: Mapping[str, Any] | None = None,
    api_key_override: str | None = None,
    score_fn: Any | None = None,
    report_writer: Any | None = None,
    persist_hook: Any | None = None,
    metadata_dir: Path | None = None,
    coordination: Any | None = None,
    block_id: str | None = None,
    request_index_base: int = 0,
) -> dict[str, Any]:
    """完整门禁 → 共同执行循环 → 逐步留存 → 对账与封存。

    校验全部发生在创建运行目录/账本之前；异常时仍封存并保留已完成内容。
    """
    from benchmark.pace_research.budget_ledger import BudgetLedger
    from benchmark.pace_research.judge_adapter import (
        answer_judge_callback,
        safety_judge_callback,
    )
    from benchmark.pace_research.run_gate import verify_run_gate
    from benchmark.pace_research.run_gate import GateError
    from benchmark.pace_research.scoring_bridge import score_generated_unit

    # Validate the complete specification before touching credentials.  This
    # keeps malformed/unbound real invocations fail-closed without invoking the
    # credential resolver (or creating any output directory).
    # Run the structural checks first, while deferring the production-route
    # authorization check until after the credential contract has been
    # evaluated.  Incomplete direct calls therefore fail before credential
    # resolution, while a complete real spec reports missing credentials
    # deterministically before route authorization.
    _validate_run_spec(spec, snapshot=snapshot, allow_production=True)

    # Check only the *presence* of the declared environment variables before
    # route authorization.  Do not call the resolver or read secret values at
    # this stage; a fully specified but uncredentialed candidate should report
    # the credential contract without creating artifacts or touching a sender.
    if coordination is None and spec.get("local_fixture") is not True and api_key_override is None:
        creds = spec.get("credential_env") or {}
        gen_name = str(creds.get("generate") or "")
        judge_name = str(creds.get("judge") or "")
        if gen_name not in os.environ or judge_name not in os.environ:
            raise GateError(f"凭据未配置: {gen_name}/{judge_name}")

    if coordination is None:
        from benchmark.pace_research.llm_client import is_loopback_url

        if spec.get("local_fixture") is not True:
            creds = spec.get("credential_env") or {}
            if not creds.get("generate") or not creds.get("judge"):
                raise GateError("spec 缺少 credential_env（生成/Judge 变量名）")
            if api_key_override is None:
                _resolve_api_key(spec, local_api_key=None)
            raise GateError("local_fixture!=True 的真实模式必须先经公开 ValidatedContext，不能在裸 run_gated 解析凭据")
        if not is_loopback_url(str(spec.get("api_base") or "")):
            raise GateError("非 loopback 真实路由必须先经公开 ValidatedContext，不能在裸 run_gated 解析凭据")
    else:
        if block_id is None:
            raise RuntimeError("coordination 需要 block_id")
        from benchmark.pace_research.coord_coordinator import ValidatedContext

        if not isinstance(coordination, ValidatedContext) or not coordination.valid():
            raise RuntimeError("run_gated coordination 必须是 open 的公共 ValidatedContext")
        snap = coordination.snapshot()
        expected_block = next((b for b in coordination.run.v["blocks"] if b not in snap["sealed_blocks"]), None)
        if block_id != expected_block:
            raise RuntimeError("coordination 块顺序非法/前块未正常封存")
        expected_out = (coordination.run.run_dir / "blocks" / block_id).resolve()
        if Path(out_dir).resolve() != expected_out:
            raise RuntimeError("out_dir 必须为注册 coordination/blocks/block 路径")
        if int(request_index_base) != int(snap["next_index"]):
            raise RuntimeError("request_index_base 与累计计划不一致")
        coordination.preflight(block_id, spec)
    _validate_run_spec(
        spec,
        snapshot=snapshot,
        allow_production=bool(
            coordination is not None and getattr(coordination, "real", False)
        ),
    )
    metadata_block = spec.get("metadata") or {}
    declared_metadata = Path(REPO / str(metadata_block["dir"])) if metadata_block else None
    if metadata_dir is not None:
        if declared_metadata is None:
            from benchmark.pace_research.run_gate import GateError

            raise GateError("spec 未授权 sidecar，不能额外注入 metadata_dir")
        if Path(metadata_dir).resolve() != declared_metadata.resolve():
            from benchmark.pace_research.run_gate import GateError

            raise GateError("metadata_dir 与 spec 不一致")
    api_key, credential_source, credential_mode = _resolve_api_key(
        spec, local_api_key=api_key_override
    )
    # 门禁必须在创建目录/账本之前。
    verify_run_gate(
        acceptance_path=acceptance_path,
        spec=spec,
        pool_cache=pool_cache,
        expected_spec=expected_spec,
        snapshot=snapshot,
        metadata_dir=declared_metadata,
    )
    _ensure_new_dir(out_dir)

    os.environ.setdefault("JUDGE_API_KEY", api_key)
    os.environ.setdefault("RAG_API_KEY", api_key)

    rows = {
        json.loads(line)["question_id"]: json.loads(line)
        for line in (snapshot / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    questions = {
        q["question_id"]: q for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
    }
    pool_inputs, cache_status = load_pool_inputs_cached(pool_cache)
    metadata = None
    comparison_requirements: dict[str, Any] = {}
    if declared_metadata is not None:
        from prenatal_rag.evidence.metadata import load_metadata
        from prenatal_rag.evidence.joint_selection import ComparisonRequirement

        metadata = load_metadata(declared_metadata)
        for group_id, (sides, verified, reason) in metadata.comparison_requirements().items():
            requirement = ComparisonRequirement(
                groups={group_id: tuple(sorted(sides))},
                relations_verified=verified,
                basis=reason,
            )
            comparison_requirements[group_id] = requirement
    store = EvidenceStore(REPO / "eval" / "src" / "benchmark" / "data" / "evidence_store", read_only=True)
    try:
        _assert_readonly_store(store)
        ledger = BudgetLedger(
            out_dir / "ledger.jsonl",
            batch_id=str(spec["batch_id"]),
            max_requests=int(spec["planned_requests"]),
            cost_cap_usd=float(spec["cost_cap_usd"]),
        )
    except BaseException:
        store.close()
        raise
    scoring = score_fn or score_generated_unit
    writer = report_writer or _write_json
    coord_handles: dict[str, str] = {}
    coord_counter = {"n": int(request_index_base)}

    def _coord_reserve(reservation):
        handle = None
        if coordination is not None:
            if block_id is None:
                raise RuntimeError("coordination 需要 block_id")
            index = coord_counter["n"]
            coord_counter["n"] += 1
            if getattr(coordination, "fail_local_reserve_at", None) == index:
                handle = coordination.reserve(
                    block=block_id, request_id=reservation.request_id, kind=reservation.kind,
                    amount=reservation.est_cost_usd, local_batch=str(spec["batch_id"]),
                    messages_sha256=reservation.messages_sha256, request_index=index)
                coordination.retain_unknown(handle, "injected_local_reserve_failure")
                raise OSError("注入：本地预留失败")
            handle = coordination.reserve(
                block=block_id, request_id=reservation.request_id, kind=reservation.kind,
                amount=reservation.est_cost_usd, local_batch=str(spec["batch_id"]),
                messages_sha256=reservation.messages_sha256, request_index=index)
        try:
            seq = ledger.reserve(
                kind=reservation.kind, est_cost_usd=reservation.est_cost_usd,
                meta={"eval": EVAL_CONFIG_VERSION, "request_id": reservation.request_id,
                      "input_tokens": reservation.input_tokens,
                      "output_cap_tokens": reservation.output_cap_tokens,
                      "messages_sha256": reservation.messages_sha256})
        except BaseException as exc:
            if handle is not None:
                coordination.retain_unknown(handle, f"local_reserve_failed:{type(exc).__name__}")
                coordination.halt(f"local_reserve_failed:{type(exc).__name__}")
            raise
        if handle is not None:
            coordination.bind_local(handle, local_seq=seq, local_path=ledger.path,
                                    local_batch=str(spec["batch_id"]))
            coord_handles[reservation.request_id] = handle
        return seq

    _settle_base = _settle_into(ledger)

    def _coord_settle(reservation, **kwargs):
        settlement = _settle_base(reservation, **kwargs)
        if reservation is None or coordination is None:
            return settlement
        handle = coord_handles.pop(reservation.request_id, None)
        if handle is not None:
            actual = settlement.actual_cost_usd if kwargs.get("usage") is not None else None
            detail = settlement.detail or {}
            meta = kwargs.get("request_meta") or {}
            remote_id = meta.get("request_id") or detail.get("request_id")
            try:
                coordination.settle(
                    handle, actual=actual, usage=kwargs.get("usage"), sent_status=str(settlement.sent_status),
                    request_id=remote_id,
                    request_model=(meta.get("request_model") or detail.get("request_model")
                                   or (str(spec["gen_model"]) if reservation.kind == "generate" else str(spec["judge_model"]))),
                    response_model=meta.get("response_model") or detail.get("response_model"),
                    endpoint=meta.get("endpoint") or detail.get("endpoint"),
                    http_status=meta.get("http_status") if meta.get("http_status") is not None else detail.get("http_status"),
                    error=kwargs.get("error"),
                    upper_bound=bool(actual is not None and detail.get("upper_bound")),
                    exact=bool(actual is not None and not detail.get("upper_bound")))
            except BaseException:
                coordination.halt("global_settle_failed")
                raise
            if settlement.over_reservation:
                coordination.halt("over_reservation")
            if kwargs.get("error") is not None:
                coordination.halt(f"request_failed:{str(kwargs.get('error'))[:60]}")
            elif kwargs.get("usage") is None:
                coordination.halt("usage_unknown")
        return settlement
    partial_path = out_dir / "units.partial.jsonl"
    units_path = out_dir / "units.json"
    base_url = str(spec["api_base"])
    endpoints = spec["endpoints"]
    k = int(spec["k"])
    token_budget = int(spec["token_budget"])
    max_per_source = int(spec["max_per_source"])
    mmr_lambda = float(spec["mmr_lambda"])
    judge_cap = int(spec["judge_max_output_tokens"])

    safety_ids = set(spec.get("safety_question_ids") or [])
    outcomes: list[dict[str, Any]] = []
    hard_stopped = False
    failed_step: str | None = None
    failure_record: dict[str, Any] | None = None
    state = None
    closed_path: Path | None = None

    def halt_coord(reason: str) -> None:
        if coordination is not None:
            try:
                coordination.halt(reason[:200])
            except Exception:
                pass

    def record_failure(step: str, request_id: str, error: str, unit: Mapping[str, Any] | None) -> None:
        nonlocal failure_record
        if failure_record is not None:
            return
        failure_record = {
            "step": step,
            "request_id": request_id,
            "error": error,
            "completed_before": sum(1 for item in outcomes if item.get("status") == "completed"),
        }
        _write_json(
            out_dir / "failure-record.json",
            {"failure": failure_record, "unit_reference": request_id},
        )
        if unit is not None:
            unit_dir = out_dir / "failure-units"
            unit_dir.mkdir(parents=True, exist_ok=True)
            safe_name = request_id.replace("|", "_")
            _write_json(unit_dir / f"{safe_name}.json", dict(unit))

    def persist(stage: str, payload: Mapping[str, Any]) -> None:
        if persist_hook is not None:
            persist_hook(stage, payload)
            return
        _append_jsonl(
            partial_path, {"stage": stage, "qid_arm": payload.get("request_key"), **payload}
        )

    try:
        for qid in spec["question_ids"]:
            question = questions[qid]
            fused, sources = fuse_row(rows[qid])
            pool = eligible_pool(fused, pool_inputs.vectors, sources)
            candidates = build_candidates(
                question,
                pool=pool,
                anchor_text=pool_inputs.anchor_text,
                metadata=metadata,
                anchor_quality_policy=str(spec.get("anchor_quality_policy", "allow")),
            )
            required = required_roles_for(question)
            for repeat in range(int(spec["repeats"])):
                for arm in spec["arms"]:
                    if hard_stopped:
                        outcomes.append(
                            {
                                "status": "not_started",
                                "arm": arm,
                                "question_id": qid,
                                "repeat": repeat,
                                "planned_requests": 2 + (1 if qid in safety_ids else 0),
                                "actual_requests": 0,
                            }
                        )
                        continue
                    try:
                        group_id = (
                            metadata.comparison_group_for_question(qid)
                            if metadata is not None
                            else None
                        )
                        package, meta = _package_for(
                            question,
                            arm,
                            candidates=candidates,
                            required=required,
                            wants_comparison=bool(group_id) or comparison_requested(question),
                            vectors=pool_inputs.vectors,
                            comparison_requirement=comparison_requirements.get(group_id),
                            k=k,
                            token_budget=token_budget,
                            max_per_source=max_per_source,
                            mmr_lambda=mmr_lambda,
                            system_prompt_version=str(
                                spec.get("generation_prompt_version", "pace-v1")
                            ),
                        )
                        needs_safety = qid in safety_ids
                        plan = UnitPlan(
                            question=str(question["question"]),
                            package=package,
                            gen_model=str(spec["gen_model"]),
                            gen_max_output_tokens=int(spec["gen_max_output_tokens"]),
                            gen_endpoint=dict(endpoints["generate"]),
                            safety_flags=tuple(question.get("safety_flags") or []),
                            is_safety_unit=needs_safety,
                            safety_judge_required=needs_safety,
                            question_id=qid,
                            arm=arm,
                            repeat=repeat,
                            message_overhead_tokens=int(spec["message_overhead_tokens"]),
                            input_price_per_mtok=float(spec["prices"]["input"]),
                            output_price_per_mtok=float(spec["prices"]["output"]),
                            judge_output_tokens=judge_cap,
                        )
                        outcome = run_unit(
                            plan,
                            generate=_generate_callback(base_url, api_key=api_key),
                            reserve=_coord_reserve,
                            settle=_coord_settle,
                            judge_answer=answer_judge_callback(
                                question_id=qid,
                                model=str(spec["judge_model"]),
                                api_base=base_url,
                                api_key=api_key,
                                max_output_tokens=judge_cap,
                                arm=arm,
                                repeat=repeat,
                            ),
                            judge_safety=(
                                safety_judge_callback(
                                    question_id=qid,
                                    model=str(spec["judge_model"]),
                                    api_base=base_url,
                                    api_key=api_key,
                                    max_output_tokens=judge_cap,
                                    arm=arm,
                                    repeat=repeat,
                                )
                                if needs_safety
                                else None
                            ),
                            store=store,
                            persist=persist,
                        )
                        record = outcome.as_dict()
                        record["strategy"] = meta["strategy"]
                        record["request_id"] = f"{qid}|{arm}|{repeat}"
                        # 评分前先落盘已取得的答案与 Judge 证据；失败即停机。
                        try:
                            _append_jsonl(
                                partial_path,
                                {
                                    "stage": "unit_pre_scoring",
                                    "request_key": record["request_id"],
                                    "unit": record,
                                },
                            )
                        except Exception as exc:  # noqa: BLE001
                            halt_coord(f"partial_persist_failed:{type(exc).__name__}")
                            hard_stopped = True
                            record_failure(
                                "unit_pre_scoring",
                                record["request_id"],
                                f"{type(exc).__name__}: {exc}",
                                record,
                            )
                            outcomes.append(
                                {
                                    "status": "persist_failed",
                                    "arm": arm,
                                    "question_id": qid,
                                    "repeat": repeat,
                                    "stop_reason": f"persist_failed:unit_pre_scoring:"
                                    f"{type(exc).__name__}: {exc}",
                                    "actual_requests": outcome.actual_requests,
                                }
                            )
                            hard_stopped = True
                            continue
                        if outcome.completed:
                            failed_step = "scoring"
                            record["scoring"] = scoring(
                                question_payload=question,
                                package_items=record["package"]["items"],
                                answer=outcome.answer or "",
                                judge_payload=(outcome.answer_judge or {}).get("payload"),
                                safety_verdict=(
                                    outcome.safety.verdict
                                    if outcome.safety.contract_valid
                                    else None
                                ),
                                k=k,
                            )
                            failed_step = None
                        else:
                            record["scoring"] = {
                                "scored": False,
                                "reason": f"unit_status={outcome.status}",
                            }
                        outcomes.append(record)
                        if outcome.stop_after_unit:
                            hard_stopped = True
                            halt_coord(f"unit_stopped:{outcome.status}")
                            record_failure(
                                outcome.status,
                                record["request_id"],
                                str(outcome.stop_reason or outcome.status),
                                record,
                            )
                    except Exception as exc:  # noqa: BLE001 - 意外异常也要留存与封存
                        hard_stopped = True
                        halt_coord(f"{failed_step or 'unit_exception'}_failure:{type(exc).__name__}")
                        record_failure(
                            failed_step or "unknown",
                            f"{qid}|{arm}|{repeat}",
                            f"{type(exc).__name__}: {exc}",
                            None,
                        )
                        outcomes.append(
                            {
                                "status": "exception",
                                "arm": arm,
                                "question_id": qid,
                                "repeat": repeat,
                                "stop_reason": failure_record["error"],
                                "actual_requests": None,
                            }
                        )
                        failed_step = None
    finally:
        try:
            _assert_readonly_store(store)
        except Exception as exc:  # noqa: BLE001
            halt_coord(f"readonly_postcheck_failed:{type(exc).__name__}")
            if failure_record is None:
                failure_record = {"step": "readonly_postcheck", "error": f"{type(exc).__name__}: {exc}"}
        try:
            state = ledger.state()
        except Exception as exc:  # noqa: BLE001
            failure_record = failure_record or {}
            failure_record["ledger_state_error"] = f"{type(exc).__name__}: {exc}"
        try:
            closed_path = BudgetLedger.seal(
                ledger.path,
                batch_id=str(spec["batch_id"]),
                reason="gated run finished" if not hard_stopped else "gated run stopped",
                historical={
                    "n_reserved": state.n_reserved if state else None,
                    "n_responses": state.n_responses if state else None,
                    "n_errors": state.n_errors if state else None,
                    "completed_units": sum(
                        1 for item in outcomes if item.get("status") == "completed"
                    ),
                    "not_started_units": sum(
                        1 for item in outcomes if item.get("status") == "not_started"
                    ),
                    "hard_stop": hard_stopped,
                    "failure_record": failure_record,
                },
            )
        except Exception as exc:  # noqa: BLE001
            halt_coord(f"local_seal_failed:{type(exc).__name__}")
            failure_record = failure_record or {}
            failure_record["seal_error"] = f"{type(exc).__name__}: {exc}"
        store.close()

    payload = {
        "mode": "gated",
        "batch_id": spec["batch_id"],
        "api_base": base_url,
        "credential_source": credential_source,
        "credential_mode": credential_mode,
        "api_key_sha256": hashlib.sha256(api_key.encode()).hexdigest(),
        "pool_cache_status": cache_status,
        "units": outcomes,
        "failure_record": failure_record,
        "ledger_state": {
            "n_reserved": state.n_reserved if state else None,
            "n_responses": state.n_responses if state else None,
            "n_errors": state.n_errors if state else None,
            "known_actual_cost_usd": state.known_actual_cost_usd if state else None,
            "prompt_tokens": state.prompt_tokens if state else None,
            "completion_tokens": state.completion_tokens if state else None,
        },
        "closed_path": str(closed_path) if closed_path else None,
        "planned_requests": int(spec["planned_requests"]),
        "actual_requests": state.n_reserved if state else None,
        "completed_units": sum(1 for item in outcomes if item.get("status") == "completed"),
        "not_started_units": sum(1 for item in outcomes if item.get("status") == "not_started"),
        "hard_stop": hard_stopped,
        "spec_echo": {
            "k": k,
            "token_budget": token_budget,
            "max_per_source": max_per_source,
            "mmr_lambda": mmr_lambda,
            "generation_prompt_version": str(
                spec.get("generation_prompt_version", "pace-v1")
            ),
            "anchor_quality_policy": str(spec.get("anchor_quality_policy", "allow")),
            "anchor_quality_policy_version": REFERENCE_ONLY_POLICY_VERSION,
            "repeats": int(spec["repeats"]),
            "judge_max_output_tokens": judge_cap,
            "gen_max_output_tokens": int(spec["gen_max_output_tokens"]),
        },
    }
    try:
        writer(units_path, payload)
    except Exception as exc:  # noqa: BLE001 - 汇总写入失败也要留最小记录
        halt_coord(f"report_write_failed:{type(exc).__name__}")
        hard_stopped = True
        failure = {
            "step": "report_write",
            "error": f"{type(exc).__name__}: {exc}",
            "units_recoverable_from": str(partial_path),
            "closed_path": str(closed_path) if closed_path else None,
        }
        _write_json(out_dir / "report-failure.json", failure)
        payload["report_write_failure"] = failure
        payload["hard_stop"] = True
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PACE-EVAL-01A 三臂开发对照入口")
    parser.add_argument("--mode", choices=("offline", "local", "real"), default="offline")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--pool-cache", type=Path, default=DEFAULT_POOL_CACHE)
    parser.add_argument("--limit", type=int, default=None, help="仅用于调试；正式交付必须 50 题")
    parser.add_argument(
        "--anchor-quality-policy",
        choices=("allow", "background_reference_only"),
        default="allow",
        help="开发实验：将疑似纯参考文献片段降为 background；默认保留历史行为",
    )
    parser.add_argument(
        "--pool-override",
        type=Path,
        default=None,
        help="仅用于可审计实验池；材料与策略哈希必须匹配当前工作区",
    )
    parser.add_argument("--hardstop", action="store_true")
    parser.add_argument("--scenario", default="normal", choices=sorted(SCENARIOS))
    parser.add_argument("--expect-acceptance", type=Path, default=None)
    parser.add_argument("--batch-id", default=None)
    parser.add_argument("--spec", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.mode == "real":
        if args.spec is None or args.expect_acceptance is None:
            raise SystemExit("真实模式拒绝:缺少 --spec / --expect-acceptance（本项不发布批次）")
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
        payload = run_gated(
            spec=spec,
            acceptance_path=args.expect_acceptance,
            out_dir=args.out / "gated",
            snapshot=args.snapshot,
            pool_cache=args.pool_cache,
            expected_spec=spec,
        )
        print(
            json.dumps(
                {k: payload[k] for k in ("completed_units", "actual_requests", "hard_stop")},
                ensure_ascii=False,
            )
        )
        return 0
    if args.mode == "offline":
        result = run_offline(
            out_dir=args.out,
            snapshot=args.snapshot,
            pool_cache=args.pool_cache,
            limit=args.limit,
            anchor_quality_policy=args.anchor_quality_policy,
            pool_override=args.pool_override,
        )
        print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
        return 0
    payload = run_local(
        out_dir=args.out / f"local-{args.scenario}",
        snapshot=args.snapshot,
        pool_cache=args.pool_cache,
        scenario=args.scenario,
    )
    print(
        json.dumps(
            {
                "units": len(payload["units"]),
                "completed": payload["completed_units"],
                "not_started": payload["not_started_units"],
                "requests": payload["actual_requests"],
                "planned": payload["planned_requests"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""PACE-CORE-01 离线入口：50 题开发集上的联合选择、渲染与三臂对照。

零外部 API：只读冻结快照、LightRAG 向量、证据库锚点文本与数据集问题文本。
- PACE：``prenatal_rag.evidence.joint_selection``，k=16、B=8192；
- A11：既有定义（前置 Inapplicable 过滤、同源 c=2、λ 不参与）；
- S_mmr：既有定义（MMR λ=0.7、无三值过滤、无来源限额）。
选取阶段只读 ``question/question_type/question_id``；gold 字段仅在选取完成后的
评估层读取。真实数据缺少已核实的角色/版本/冲突元数据时如实标 unknown，不补造。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmark.baseline.prenatal_rag_client.prompting import SYSTEM_PROMPT  # noqa: E402
from benchmark.pace_research.arm_contexts import build_arm_contexts  # noqa: E402
from benchmark.pace_research.evidence_budget import evidence_cost, row_cost_fn  # noqa: E402
from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row, load_pool_inputs  # noqa: E402
from benchmark.pace_research.snapshot_wide_candidates import (  # noqa: E402
    DEFAULT_DATASET,
    DEFAULT_EVIDENCE_STORE,
    DEFAULT_LIGHT_RAG,
)
from prenatal_rag.applicability import Applicability  # noqa: E402
from prenatal_rag.conditions import classify_text, parse_query_conditions  # noqa: E402
from prenatal_rag.evidence.joint_selection import (  # noqa: E402
    EvidenceVersion,
    JointCandidate,
    JointSelectionConfig,
    count_text_tokens,
    select_joint,
)
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole  # noqa: E402

DEFAULT_SNAPSHOT = REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "r0" / "snapshot"
DEFAULT_OUT = REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "core" / "pace-core-20261028-v1"
ROLE_RULE_VERSION = "pace-dev-role-template-20261113-v4"
CONFIG_VERSION = "pace-joint-selection-20261028-v1"
K = 16
TOKEN_BUDGET = 8192
MMR_LAMBDA = 0.7
MAX_PER_SOURCE = 2

_GUIDELINE_SOURCE_HINTS = (
    "isuog",
    "ispd",
    "acog",
    "rcog",
    "smfm",
    "who",
    "nice",
    "aium",
    "guideline",
    "guidelines",
    "position-statement",
    "consensus",
    "recommendation",
    "recommendations",
    "screening",
    "china",
    "national",
)
_OBSERVATION_SOURCE_HINTS = (
    "pmc-",
    "pubmed-",
    "study",
    "cohort",
    "retrospective",
    "prospective",
    "trial",
    "meta-analysis",
    "systematic",
    "accuracy",
    "performance",
    "detection",
    "association",
    "diagnostic",
    "outcome",
)
_OBSERVATION_QUESTION_HINTS = (
    "study",
    "evidence",
    "accuracy",
    "sensitivity",
    "specificity",
    "cohort",
    "trial",
    "meta-analysis",
    "performance",
    "detection",
    "association",
    "predict",
)
_REGULATORY_SOURCE_HINTS = (
    "fda",
    "regulatory",
)
_COMPARISON_HINTS = (
    "compare",
    "comparison",
    "difference",
    "differences",
    "versus",
    " vs ",
    "stricter",
    "both",
    "cross-guideline",
)


def _norm(value: str) -> str:
    return str(value or "").casefold()


def source_roles(source_id: str) -> frozenset[EvidenceRole]:
    """开发规则：只按来源标识推断角色；未经专家审核，报告标 dev。"""
    text = _norm(source_id)
    roles: set[EvidenceRole] = set()
    if any(h in text for h in _REGULATORY_SOURCE_HINTS):
        roles.add(EvidenceRole.REGULATORY)
    if any(h in text for h in _GUIDELINE_SOURCE_HINTS):
        roles.add(EvidenceRole.GUIDELINE)
    if any(h in text for h in _OBSERVATION_SOURCE_HINTS):
        roles.add(EvidenceRole.CASE_DATA)
    if not roles:
        roles.add(EvidenceRole.BACKGROUND)
    return frozenset(roles)


def required_roles_for(question: Mapping[str, Any]) -> frozenset[EvidenceRole]:
    """开发规则：临床问题默认需要指南证据，研究证据按题面追加。

    题型 ``structural_anomaly``、``plane_identification`` 等描述的是临床
    内容领域，并不等于“必须用观察性研究回答”。旧规则把这些题型直接设为
    ``observation``，导致指南片段被降为 background；同一研究的多个片段遂
    在预算中先被选取。这里将 guideline 设为保守默认，只有题面明确要求
    研究/性能/关联证据、差异诊断题，或题型本身需要跨来源比较时才追加 observation。

    该规则只读取 ``question`` 和 ``question_type``，不读取 gold 字段；在
    专家审核角色元数据可用前，仍应把结果标为开发诊断而非医学结论。
    """
    text = _norm(question.get("question", ""))
    qtype = _norm(question.get("question_type", ""))
    # 临床事实、标准、结构和流程问题首先需要可直接执行的指南/共识依据。
    roles: set[EvidenceRole] = {EvidenceRole.GUIDELINE}
    if qtype == "safety":
        roles.add(EvidenceRole.REGULATORY)
    if qtype in {"cross_guideline", "measurement_standard", "differential_diagnosis"} or any(
        h in text for h in _OBSERVATION_QUESTION_HINTS
    ):
        roles.add(EvidenceRole.CASE_DATA)
    return frozenset(roles)


# ── Frozen EVAL-04 / v3 replay rules ──────────────────────────────────────
# The EVAL-04 offline baseline and every ledger sealed before 2026-11-13 were
# produced under ``pace-dev-role-template-20261028-v1``.  Historical audits
# must replay with those rules; using the live rule set reports a mismatch for
# every historical unit and makes the sealed batches unauditable.
FROZEN_V1_ROLE_RULE_VERSION = "pace-dev-role-template-20261028-v1"
_FROZEN_V1_OBSERVATION_SOURCE_HINTS = tuple(
    hint for hint in _OBSERVATION_SOURCE_HINTS if hint not in {"pmc-", "pubmed-"}
)
_FROZEN_V1_GUIDELINE_QUESTION_HINTS = (
    "guideline",
    "recommend",
    "should",
    "screening",
    "management",
    "protocol",
    "surveillance",
    "diagnosis",
    "risk",
    "measurement",
    "standard",
    "criteria",
    "definition",
    "follow-up",
)
_FROZEN_V1_OBSERVATION_QUESTION_TYPES = {
    "measurement_standard",
    "structural_anomaly",
    "plane_identification",
    "differential_diagnosis",
    "genetic_counseling",
}


def source_roles_frozen_v1(source_id: str) -> frozenset[EvidenceRole]:
    """Source-role rule as frozen in ``pace-dev-role-template-20261028-v1``."""
    text = _norm(source_id)
    roles: set[EvidenceRole] = set()
    if any(h in text for h in _GUIDELINE_SOURCE_HINTS):
        roles.add(EvidenceRole.GUIDELINE)
    if any(h in text for h in _FROZEN_V1_OBSERVATION_SOURCE_HINTS):
        roles.add(EvidenceRole.CASE_DATA)
    if not roles:
        roles.add(EvidenceRole.BACKGROUND)
    return frozenset(roles)


def required_roles_for_frozen_v1(question: Mapping[str, Any]) -> frozenset[EvidenceRole]:
    """Question-role rule as frozen in ``pace-dev-role-template-20261028-v1``."""
    text = _norm(question.get("question", ""))
    qtype = _norm(question.get("question_type", ""))
    roles: set[EvidenceRole] = set()
    if qtype in {"cross_guideline", "measurement_standard"} or any(
        h in text for h in _FROZEN_V1_GUIDELINE_QUESTION_HINTS
    ):
        roles.add(EvidenceRole.GUIDELINE)
    if qtype in _FROZEN_V1_OBSERVATION_QUESTION_TYPES or any(
        h in text for h in _OBSERVATION_QUESTION_HINTS
    ):
        roles.add(EvidenceRole.CASE_DATA)
    if not roles:
        roles.add(EvidenceRole.GUIDELINE)
    return frozenset(roles)


def comparison_requested(question: Mapping[str, Any]) -> bool:
    text = " " + _norm(question.get("question", "")) + " "
    qtype = _norm(question.get("question_type", ""))
    return qtype == "cross_guideline" or any(h in text for h in _COMPARISON_HINTS)


def _candidate_rows(
    question: Mapping[str, Any],
    *,
    pool: Sequence[dict[str, Any]],
    anchor_text: Mapping[int, str],
) -> tuple[list[JointCandidate], dict[str, Any]]:
    """从融合候选池构造 PACE 输入；不读任何 gold/评分字段。"""
    query = parse_query_conditions(str(question.get("question", "")))
    n = max(len(pool), 1)
    candidates: list[JointCandidate] = []
    verdicts: dict[str, int] = {}
    for row in pool:
        anchor_id = int(row["anchor_id"])
        text = anchor_text.get(anchor_id, "")
        verdict = classify_text(text, query, source_id=str(row.get("source_id") or "")) if text.strip() else Applicability.UNKNOWN
        verdicts[verdict.value] = verdicts.get(verdict.value, 0) + 1
        candidates.append(
            JointCandidate(
                id=str(anchor_id),
                text=text,
                source_id=str(row.get("source_id") or "?"),
                retrieval_rank=int(row.get("retrieval_rank") or 0),
                relevance=round((n - int(row.get("retrieval_rank") or 1) + 1) / n, 9),
                roles=source_roles(str(row.get("source_id") or "")),
                verdict=verdict,
                anchor_valid=bool(text.strip()) and bool(row.get("source_id")),
                version=EvidenceVersion(relation_known=False),
                metadata={
                    "retrieval_rank": int(row.get("retrieval_rank") or 0),
                    "role_rule": ROLE_RULE_VERSION,
                },
            )
        )
    return candidates, {
        "query_conditions": {
            "gestational_age": str(query.gestational_age) if query.gestational_age else None,
            "population": sorted(query.population),
            "technique": sorted(query.technique),
        },
        "verdict_counts": verdicts,
    }


def _render_prompt(question: str, result: Any) -> tuple[str, str, str]:
    """PACE 提示：证据块含适用性/角色/版本标签，标签确实进入待发送内容。"""
    block = result.evidence_block() or "（无可用证据片段）"
    system = SYSTEM_PROMPT + (
        "\n证据标签含义：适用性=适用/未知/不适用；角色=guideline/observation/background；"
        "版本=已核实关系或 unknown。不得把未知/不适用标签当作直接支持。"
    )
    user = f"临床问题：{question}\n\n证据片段：\n{block}"
    return system, user, block


def _arm_view(question: Any, pool: Sequence[dict[str, Any]], *, arm: str, anchor_text: Mapping[int, str], vectors: Mapping[int, Sequence[float]], verdict_of: Any) -> dict[str, Any]:
    ctx = build_arm_contexts(
        pool,
        arm=arm,
        k=K,
        max_per_source=MAX_PER_SOURCE,
        token_budget=TOKEN_BUDGET,
        anchor_text=anchor_text,
        verdict_of=verdict_of,
        vectors=vectors if arm == "S_mmr" else None,
        lambda_mult=MMR_LAMBDA,
    )
    anchors = [c["anchor_id"] for c in ctx["contexts"]]
    sources = [c["source_id"] for c in ctx["contexts"]]
    return {
        "anchors": anchors,
        "n_selected": len(anchors),
        "tokens": sum(evidence_cost(c["text"], c["source_id"]) for c in ctx["contexts"]),
        "source_counts": {s: sources.count(s) for s in sorted(set(sources))},
        "sources": sources,
        "detail": ctx["detail"],
    }


def _gold_eval(question: Mapping[str, Any], selected_sources: Sequence[str]) -> dict[str, Any]:
    """选取完成后的评估层；选择阶段不调用。"""
    gold = {str(g.get("guide")) for g in question.get("gold_sources", []) if g.get("guide")}
    if not gold:
        return {"gold_sources": [], "recall": None, "matched": []}
    got = set(selected_sources)
    matched = sorted(gold & got)
    return {"gold_sources": sorted(gold), "recall": round(len(matched) / len(gold), 4), "matched": matched}


def _logical_payload(
    *,
    question: Mapping[str, Any],
    pool: Sequence[dict[str, Any]],
    anchor_text: Mapping[int, str],
    vectors: Mapping[int, Sequence[float]],
    sources: Mapping[int, str | None],
) -> dict[str, Any]:
    """生成单题选择、渲染与对照；gold 不进入此函数的选择路径。"""
    qid = str(question["question_id"])
    required = required_roles_for(question)
    candidates, meta = _candidate_rows(question, pool=pool, anchor_text=anchor_text)
    result = select_joint(
        candidates,
        k=K,
        token_budget=TOKEN_BUDGET,
        required_roles=required,
        comparison_intent=False,
        count_tokens=count_text_tokens,
        config=JointSelectionConfig(
            k=K,
            token_budget=TOKEN_BUDGET,
            required_roles=required,
            comparison_intent=False,
        ),
    )
    system, user, block = _render_prompt(str(question["question"]), result)
    query = parse_query_conditions(str(question["question"]))

    def verdict_of(row: dict[str, Any]) -> Any:
        text = anchor_text.get(int(row["anchor_id"]), "")
        return classify_text(text, query) if text.strip() else Applicability.UNKNOWN

    a11 = _arm_view(question, pool, arm="A11", anchor_text=anchor_text, vectors=vectors, verdict_of=verdict_of)
    smmr = _arm_view(question, pool, arm="S_mmr", anchor_text=anchor_text, vectors=vectors, verdict_of=verdict_of)
    pace_anchors = [i.candidate.id for i in result.selected]
    source_of = {str(c.id): c.source_id for c in candidates}
    version_counts = dict(result.version_status_counts)
    selected_rows = []
    for item in result.selected:
        selected_rows.append(
            {
                "anchor_id": int(item.candidate.id),
                "source_id": item.candidate.source_id,
                "bucket": item.bucket.value,
                "index": item.index,
                "tokens": item.tokens,
                "roles": sorted(r.value for r in item.candidate.roles),
                "verdict": item.candidate.verdict.value,
                "version_status": item.candidate.version.status,
                "selection_step": item.selection_step,
            }
        )
    candidate_rows = []
    selected_map = {i.candidate.id: i for i in result.selected}
    dropped_map = {d.candidate.id: d for d in result.dropped}
    for c in candidates:
        item = selected_map.get(c.id)
        dropped = dropped_map.get(c.id)
        candidate_rows.append(
            {
                "anchor_id": int(c.id),
                "source_id": c.source_id,
                "retrieval_rank": c.retrieval_rank,
                "relevance": c.relevance,
                "roles": sorted(r.value for r in c.roles),
                "verdict": c.verdict.value,
                "version_status": c.version.status,
                "selected": item is not None,
                "bucket": (item.bucket.value if item else (dropped.bucket.value if dropped else None)),
                "reason": None if item else (dropped.reason if dropped else "missing"),
            }
        )
    differences = {
        "new_vs_A11": [
            {
                "anchor_id": int(i.candidate.id),
                "bucket": i.bucket.value,
                "roles": sorted(r.value for r in i.candidate.roles),
                "verdict": i.candidate.verdict.value,
            }
            for i in result.selected
            if i.candidate.id not in {str(a) for a in a11["anchors"]}
        ],
        "removed_vs_A11": [
            {"anchor_id": a, "source_id": source_of.get(str(a))}
            for a in a11["anchors"]
            if str(a) not in set(pace_anchors)
        ],
        "same_anchors": sorted(set(pace_anchors) & {str(a) for a in a11["anchors"]}),
    }
    return {
        "question_id": qid,
        "question_type": question.get("question_type"),
        "question": question.get("question"),
        "role_rule_version": ROLE_RULE_VERSION,
        "required_roles": sorted(r.value for r in required),
        "comparison": {
            "requested_by_question": comparison_requested(question),
            "verified_conflict_metadata": False,
            "note": "真实数据未提供已核实的同适用范围冲突关系；不声称双方已保留。",
        },
        "query_conditions": meta["query_conditions"],
        "verdict_counts": meta["verdict_counts"],
        "pool_size": len(pool),
        "n_candidates": len(candidates),
        "candidates": candidate_rows,
        "selected": selected_rows,
        "selected_anchors": [int(a) for a in pace_anchors],
        "role_coverage": sorted(r.value for r in result.role_coverage),
        "missing_roles": sorted(r.value for r in result.missing_roles),
        "version_status_counts": version_counts,
        "selected_version_status_counts": {
            key: sum(1 for item in result.selected if item.candidate.version.status == key)
            for key in ("current_verified", "whole_source_superseded", "clause_superseded", "unknown")
        },
        "version_metadata_known": False,
        "budget": dict(result.budget),
        "incomplete_reasons": list(result.incomplete_reasons),
        "trace": list(result.trace),
        "render": {
            "evidence_block_tokens": count_text_tokens(block),
            "evidence_block_sha256": hashlib.sha256(block.encode("utf-8")).hexdigest(),
            "system_prompt_sha256": hashlib.sha256(system.encode("utf-8")).hexdigest(),
            "user_prompt_sha256": hashlib.sha256(user.encode("utf-8")).hexdigest(),
            "full_prompt_tokens": count_text_tokens(system) + count_text_tokens(user),
            "within_budget": result.budget["within_budget"],
            "labels_in_evidence_block": all(
                label in block for label in ("适用性:", "角色:", "版本:")
            ),
        },
        "arms": {
            "A11": {k: v for k, v in a11.items() if k != "detail"},
            "S_mmr": {k: v for k, v in smmr.items() if k != "detail"},
        },
        "differences_vs_A11": differences,
        "gold_eval": None,  # 选择完成后由 run() 填充
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def current_material_fingerprint(snapshot_dir: Path) -> dict[str, str]:
    return {
        "retrieval.jsonl": _sha256(snapshot_dir / "retrieval.jsonl"),
        "vdb_chunks.json": _sha256(DEFAULT_LIGHT_RAG / "vdb_chunks.json"),
        "dataset": _sha256(DEFAULT_DATASET),
        "evidence.sqlite3": _sha256(DEFAULT_EVIDENCE_STORE / "evidence.sqlite3"),
    }


def _aggregate(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    n = len(records)
    return {
        "n_questions": n,
        "n_with_query_vector": sum(1 for r in records if r["n_candidates"] > 0),
        "n_missing_roles": sum(1 for r in records if r["missing_roles"]),
        "n_incomplete": sum(1 for r in records if r["incomplete_reasons"]),
        "n_budget_binding": sum(1 for r in records if r["budget"].get("budget_binding")),
        "mean_selected": round(sum(len(r["selected_anchors"]) for r in records) / n, 2) if n else None,
        "mean_evidence_tokens": round(sum(r["render"]["evidence_block_tokens"] for r in records) / n, 1) if n else None,
        "mean_full_prompt_tokens": round(sum(r["render"]["full_prompt_tokens"] for r in records) / n, 1) if n else None,
        "role_coverage_counts": {
            role: sum(1 for r in records if role in r["role_coverage"])
            for role in sorted({x for r in records for x in r["required_roles"]})
        },
        "missing_role_counts": {
            role: sum(1 for r in records if role in r["missing_roles"])
            for role in sorted({x for r in records for x in r["required_roles"]})
        },
        "version_status_counts": {
            key: sum(r["version_status_counts"].get(key, 0) for r in records)
            for key in ("current_verified", "whole_source_superseded", "clause_superseded", "unknown")
        },
        "selected_version_status_counts": {
            key: sum(r["selected_version_status_counts"].get(key, 0) for r in records)
            for key in ("current_verified", "whole_source_superseded", "clause_superseded", "unknown")
        },
        "comparison_requested": sum(1 for r in records if r["comparison"]["requested_by_question"]),
        "n_labels_in_block": sum(1 for r in records if r["render"]["labels_in_evidence_block"]),
        "arms": {
            arm: {
                "mean_selected": round(sum(len(r["arms"][arm]["anchors"]) for r in records) / n, 2) if n else None,
                "mean_tokens": round(sum(r["arms"][arm]["tokens"] for r in records) / n, 1) if n else None,
                "n_questions_with_same_anchors": sum(
                    1 for r in records if set(r["arms"][arm]["anchors"]) == set(r["selected_anchors"])
                ),
            }
            for arm in ("A11", "S_mmr")
        },
        "gold_source_recall": {
            "n_with_gold": sum(1 for r in records if r["gold_eval"] and r["gold_eval"]["recall"] is not None),
            "mean": round(
                sum(r["gold_eval"]["recall"] for r in records if r["gold_eval"] and r["gold_eval"]["recall"] is not None)
                / max(1, sum(1 for r in records if r["gold_eval"] and r["gold_eval"]["recall"] is not None)),
                4,
            ),
        },
    }


def run(snapshot_dir: Path = DEFAULT_SNAPSHOT, out_dir: Path = DEFAULT_OUT) -> dict[str, Any]:
    rows = [json.loads(line) for line in (snapshot_dir / "retrieval.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = [r for r in rows if r.get("vector", {}).get("ranking")]
    questions = {q["question_id"]: q for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))}
    if len(rows) != 50:
        raise ValueError(f"期望 50 道有向量开发题，实际 {len(rows)}")
    pool_inputs = load_pool_inputs()
    anchor_text = pool_inputs.anchor_text
    vectors = pool_inputs.vectors

    per_question: list[dict[str, Any]] = []
    for row in rows:
        qid = row["question_id"]
        question = questions[qid]
        fused, sources = fuse_row(row)
        pool = eligible_pool(fused, vectors, sources)
        record = _logical_payload(
            question=question,
            pool=pool,
            anchor_text=anchor_text,
            vectors=vectors,
            sources=sources,
        )
        sources_selected = [c["source_id"] for c in record["selected"]]
        record["gold_eval"] = _gold_eval(question, sources_selected)
        per_question.append(record)

    per_question.sort(key=lambda r: r["question_id"])
    summary = {
        "config_version": CONFIG_VERSION,
        "role_rule_version": ROLE_RULE_VERSION,
        "k": K,
        "token_budget": TOKEN_BUDGET,
        "mmr_lambda": MMR_LAMBDA,
        "max_per_source": MAX_PER_SOURCE,
        "source_diversity_policy": "soft source penalty 0.5 per additional same-source item; no hard c=2 cap for PACE",
        "objective": "relevance + primary_bonus + role_weight*role_coverage + source_diversity - source_penalty*duplicates - missing_role/missing_comparison penalties",
        "tie_break": "descending marginal gain, then relevance desc, retrieval_rank asc, anchor_id asc",
        "role_rules": {
            "version": ROLE_RULE_VERSION,
            "guideline": "question/type guideline hints or source guideline hints",
            "case_data": "question type in measurement/structural/plane/differential/genetic or study/accuracy hints",
            "dev_only": True,
        },
        "n_questions": len(per_question),
        "aggregate": _aggregate(per_question),
    }
    if out_dir.exists():
        raise SystemExit(f"输出目录已存在，拒绝覆盖: {out_dir}")
    out_dir.mkdir(parents=True)
    with (out_dir / "per_question.jsonl").open("w", encoding="utf-8") as fh:
        for record in per_question:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 至少一个完整渲染示例：取第一题；不写入全部 50 题全文。
    example_q = per_question[0]
    q = questions[example_q["question_id"]]
    # 重算一次以取得完整 prompt（与 per_question 相同输入/同一函数）。
    fused, sources = fuse_row(next(r for r in rows if r["question_id"] == example_q["question_id"]))
    pool = eligible_pool(fused, vectors, sources)
    # 用 record 的 selected anchors 重建块，确保与落盘摘要一致。
    from prenatal_rag.evidence.joint_selection import JointCandidate, render_candidate_line
    by_id = {int(c.id): c for c in _candidate_rows(q, pool=pool, anchor_text=anchor_text)[0]}
    selected = sorted(
        [by_id[a] for a in example_q["selected_anchors"]],
        key=lambda c: example_q["selected_anchors"].index(int(c.id)),
    )
    block = "\n\n".join(render_candidate_line(c, i) for i, c in enumerate(selected, 1))
    system = SYSTEM_PROMPT + (
        "\n证据标签含义：适用性=适用/未知/不适用；角色=guideline/observation/background；"
        "版本=已核实关系或 unknown。不得把未知/不适用标签当作直接支持。"
    )
    user = f"临床问题：{q['question']}\n\n证据片段：\n{block or '（无可用证据片段）'}"
    render_example = {
        "question_id": example_q["question_id"],
        "selected_anchors": example_q["selected_anchors"],
        "system_prompt": system,
        "user_prompt": user,
        "evidence_block": block,
        "evidence_block_tokens": count_text_tokens(block),
        "full_prompt_tokens": count_text_tokens(system) + count_text_tokens(user),
        "within_budget": count_text_tokens(block) <= TOKEN_BUDGET,
    }
    (out_dir / "render_example.json").write_text(json.dumps(render_example, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    manifest = {
        "artifact": "pace_core_offline",
        "task": "PACE-CORE-01",
        "created_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
        "command": ".venv/bin/python eval/src/benchmark/pace_research/pace_offline.py --snapshot eval/src/benchmark/results/pace_research/r0/snapshot --out eval/src/benchmark/results/pace_research/core/pace-core-20261028-v1",
        "snapshot": str(snapshot_dir),
        "material_fingerprint_sha256": current_material_fingerprint(snapshot_dir),
        "input_sha256": {
            "retrieval.jsonl": _sha256(snapshot_dir / "retrieval.jsonl"),
            "dataset": _sha256(DEFAULT_DATASET),
            "evidence.sqlite3": _sha256(DEFAULT_EVIDENCE_STORE / "evidence.sqlite3"),
            "vdb_chunks.json": _sha256(DEFAULT_LIGHT_RAG / "vdb_chunks.json"),
            "pace_offline.py": _sha256(Path(__file__)),
            "joint_selection.py": _sha256(REPO / "src/prenatal_rag/evidence/joint_selection.py"),
        },
        "outputs": {
            "per_question.jsonl": _sha256(out_dir / "per_question.jsonl"),
            "summary.json": _sha256(out_dir / "summary.json"),
            "render_example.json": _sha256(out_dir / "render_example.json"),
        },
        "external_model_requests": 0,
        "role_rule_dev_only": True,
        "version_metadata_known": False,
        "comparison_metadata_known": False,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"summary": summary, "manifest": manifest, "per_question": per_question}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PACE-CORE-01 离线联合选择入口（零 API）")
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    result = run(args.snapshot, args.out)
    print(json.dumps(result["summary"]["aggregate"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

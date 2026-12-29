"""PACE-CORE-02 离线重跑：v2 联合选择 + 与 CORE-01 的差异报告（零外部 API）。

与 CORE-01 的差别只在选择契约与报告字段：

- 比较覆盖按 ``(group, side)`` 记；真实数据无已核实冲突关系 → 请求比较的题
  标 ``unknown_metadata``，不再误报完整；
- 目标/贪心/穷举共用同一 ``F``（``pace-joint-selection-20261029-v2``）；
- 新增逐题目标值、轨迹边际、比较覆盖、配置快照。

CORE-01 产物保持原样，不覆盖；本脚本只写新目录。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmark.pace_research.pace_offline import (  # noqa: E402
    ROLE_RULE_VERSION,
    comparison_requested,
    required_roles_for,
    source_roles,
)
from benchmark.pace_research.pool_cache import load_pool_inputs_cached  # noqa: E402
from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row  # noqa: E402
from benchmark.pace_research.snapshot_wide_candidates import DEFAULT_DATASET  # noqa: E402
from prenatal_rag.applicability import Applicability  # noqa: E402
from prenatal_rag.conditions import classify_text, parse_query_conditions  # noqa: E402
from prenatal_rag.evidence.joint_selection import (  # noqa: E402
    CONFIG_VERSION,
    EvidenceVersion,
    JointCandidate,
    JointSelectionConfig,
    brute_force_best,
    select_joint,
)
from prenatal_rag.evidence.pace_package import build_evidence_package  # noqa: E402
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole  # noqa: E402

DEFAULT_SNAPSHOT = REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "r0" / "snapshot"
DEFAULT_OUT = REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "core" / "pace-core02-20261029-v1"
DEFAULT_PREV = REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "core" / "pace-core-20261028-v1"
DEFAULT_CACHE = DEFAULT_OUT / "pool-cache.json"
K = 16
TOKEN_BUDGET = 8192


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _candidates(
    question: dict[str, Any],
    *,
    pool: list[dict[str, Any]],
    anchor_text: dict[int, str],
    comparison_intent: bool,
) -> list[JointCandidate]:
    query = parse_query_conditions(str(question.get("question", "")))
    n = max(len(pool), 1)
    rows: list[JointCandidate] = []
    for row in pool:
        anchor_id = int(row["anchor_id"])
        text = anchor_text.get(anchor_id, "")
        verdict = classify_text(text, query) if text.strip() else Applicability.UNKNOWN
        rows.append(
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
            )
        )
    return rows


def _config(
    required_roles: frozenset[EvidenceRole],
    comparison_intent: bool,
    *,
    k: int = K,
    token_budget: int = TOKEN_BUDGET,
) -> JointSelectionConfig:
    return JointSelectionConfig(
        k=k,
        token_budget=token_budget,
        required_roles=required_roles,
        comparison_intent=comparison_intent,
    )


def _gold_eval(question: dict[str, Any], sources: list[str]) -> dict[str, Any]:
    gold = {str(g.get("guide")) for g in question.get("gold_sources", []) if g.get("guide")}
    if not gold:
        return {"gold_sources": [], "recall": None, "matched": []}
    matched = sorted(gold & set(sources))
    return {"gold_sources": sorted(gold), "recall": round(len(matched) / len(gold), 4), "matched": matched}


def _record(
    question: dict[str, Any],
    *,
    pool: list[dict[str, Any]],
    anchor_text: dict[int, str],
    prev: dict[str, Any] | None,
) -> dict[str, Any]:
    qid = str(question["question_id"])
    required = required_roles_for(question)
    wants_comparison = comparison_requested(question)
    # 真实数据没有已核实的冲突关系：只保留“比较请求存在”，不反推预期双方。
    comparison = None
    candidates = _candidates(
        question, pool=pool, anchor_text=anchor_text, comparison_intent=wants_comparison
    )
    config = _config(required, wants_comparison)
    selection = select_joint(
        candidates,
        k=K,
        token_budget=TOKEN_BUDGET,
        required_roles=required,
        comparison_intent=wants_comparison,
        comparison=comparison,
        config=config,
    )
    package = build_evidence_package(selection, question=str(question["question"]))
    selected_sources = [item.source_id for item in package.items]
    prev_anchors = set(prev["selected_anchors"]) if prev else set()
    current_anchors = [int(item.anchor_id) for item in package.items]
    record = {
        "question_id": qid,
        "question_type": question.get("question_type"),
        "required_roles": sorted(role.value for role in required),
        "comparison_requested": wants_comparison,
        "comparison": package.comparison,
        "missing": package.missing,
        "config": package.config,
        "pool_size": len(pool),
        "n_candidates": len(candidates),
        "selected_anchors": current_anchors,
        "selected": [item.as_dict() for item in package.items],
        "objective": selection.objective,
        "trace": [dict(step) for step in selection.trace],
        "budget": dict(package.budget),
        "role_coverage": sorted(role.value for role in selection.role_coverage),
        "missing_roles": sorted(role.value for role in selection.missing_roles),
        "version_status_counts": dict(selection.version_status_counts),
        "incomplete_reasons": list(selection.incomplete_reasons),
        "render": {
            "evidence_block_tokens": package.evidence_block_tokens,
            "full_prompt_tokens": package.full_prompt_tokens,
            "within_budget": package.budget["within_budget"],
            "messages_sha256": package.messages_sha256,
        },
        "gold_eval": _gold_eval(question, selected_sources),
        "diff_vs_core01": {
            "added": sorted(set(current_anchors) - prev_anchors),
            "removed": sorted(prev_anchors - set(current_anchors)),
            "same_count": len(set(current_anchors) & prev_anchors),
            "objective_delta": None
            if prev is None
            else round(selection.objective - float(prev.get("objective") or 0.0), 9),
        },
    }
    return record


def _small_pool_gap(
    rows: list[dict[str, Any]],
    anchor_text: dict[int, str],
    questions: dict[str, Any],
) -> list[dict[str, Any]]:
    """四例小池：真实候选子集，报告贪心/穷举目标、可行域与 gap。

    前两例预算宽松（gap 可为 0）；后两例预算收紧，用于暴露启发式误差
    （gap 非零是允许的，如实报告，不声称全局最优）。
    """
    reports: list[dict[str, Any]] = []
    cases = (
        ("PU-L1-001", 3, TOKEN_BUDGET, "loose"),
        ("PU-L1-005", 4, TOKEN_BUDGET, "loose"),
        ("PU-L1-012", 5, 2000, "tight"),
        ("PU-L2-033", 5, 2000, "tight"),
    )
    for question_id, size, budget, regime in cases:
        row = next(r for r in rows if r["question_id"] == question_id)
        fused, sources = fuse_row(row)
        # 小池只按融合序取锚点，不需要向量，避免再跑一次向量政策。
        subset = [
            {"anchor_id": int(anchor), "source_id": sources.get(int(anchor)), "retrieval_rank": rank}
            for rank, anchor in enumerate(fused[:size], start=1)
        ]
        question = questions[question_id]
        candidates = _candidates(
            question, pool=subset, anchor_text=anchor_text, comparison_intent=False
        )
        required = required_roles_for(question)
        small_config = _config(required, False, k=2, token_budget=budget)
        greedy = select_joint(
            candidates,
            k=2,
            token_budget=budget,
            required_roles=required,
            config=small_config,
        )
        exact = brute_force_best(
            candidates,
            k=2,
            token_budget=budget,
            required_roles=required,
            config=small_config,
        )
        reports.append(
            {
                "question_id": question_id,
                "regime": regime,
                "token_budget": budget,
                "n_candidates": len(candidates),
                "k": 2,
                "greedy_ids": list(greedy.selected_ids),
                "greedy_objective": greedy.objective,
                "exact_ids": exact["ids"],
                "exact_objective": exact["objective"],
                "empty_objective": exact["empty_objective"],
                "n_feasible": exact["n_feasible"],
                "gap": round(exact["objective"] - greedy.objective, 9),
                "note": "启发式误差可非零；不声称全局最优",
            }
        )
    return reports


def run(
    snapshot: Path = DEFAULT_SNAPSHOT,
    out_dir: Path = DEFAULT_OUT,
    prev_dir: Path = DEFAULT_PREV,
    *,
    refresh_cache: bool = False,
) -> dict[str, Any]:
    rows = [
        json.loads(line)
        for line in (snapshot / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    rows = [row for row in rows if row.get("vector", {}).get("ranking")]
    if len(rows) != 50:
        raise ValueError(f"期望 50 道有向量开发题，实际 {len(rows)}")
    questions = {q["question_id"]: q for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))}
    prev_records = {}
    prev_path = prev_dir / "per_question.jsonl"
    if prev_path.exists():
        prev_records = {
            record["question_id"]: record
            for record in (
                json.loads(line)
                for line in prev_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            )
        }
    out_dir.mkdir(parents=True, exist_ok=True)
    pool_inputs, cache_status = load_pool_inputs_cached(DEFAULT_CACHE, refresh=refresh_cache)
    anchor_text = pool_inputs.anchor_text

    per_question: list[dict[str, Any]] = []
    for row in rows:
        qid = row["question_id"]
        fused, sources = fuse_row(row)
        pool = eligible_pool(fused, pool_inputs.vectors, sources)
        per_question.append(
            _record(
                questions[qid],
                pool=pool,
                anchor_text=anchor_text,
                prev=prev_records.get(qid),
            )
        )
    per_question.sort(key=lambda item: item["question_id"])

    gaps = _small_pool_gap(rows, anchor_text, questions)
    objective_deltas = [
        item["diff_vs_core01"]["objective_delta"]
        for item in per_question
        if item["diff_vs_core01"]["objective_delta"] is not None
    ]
    summary = {
        "artifact": "pace_core02_offline",
        "task": "PACE-CORE-02",
        "config_version": CONFIG_VERSION,
        "role_rule_version": ROLE_RULE_VERSION,
        "k": K,
        "token_budget": TOKEN_BUDGET,
        "pool_cache": cache_status,
        "n_questions": len(per_question),
        "aggregate": {
            "n_questions": len(per_question),
            "n_comparison_requested": sum(1 for r in per_question if r["comparison_requested"]),
            "comparison_status_counts": dict(
                Counter(r["comparison"]["status"] for r in per_question)
            ),
            "n_missing_roles": sum(1 for r in per_question if r["missing_roles"]),
            "n_incomplete": sum(1 for r in per_question if r["incomplete_reasons"]),
            "n_budget_binding": sum(1 for r in per_question if r["budget"]["budget_binding"]),
            "mean_selected": round(
                sum(len(r["selected_anchors"]) for r in per_question) / len(per_question), 2
            ),
            "mean_evidence_tokens": round(
                sum(r["render"]["evidence_block_tokens"] for r in per_question)
                / len(per_question),
                1,
            ),
            "max_evidence_tokens": max(r["render"]["evidence_block_tokens"] for r in per_question),
            "role_coverage_counts": dict(
                Counter(role for r in per_question for role in r["role_coverage"])
            ),
            "version_status_counts": dict(
                Counter(
                    status
                    for r in per_question
                    for status, count in r["version_status_counts"].items()
                    for _ in range(count)
                )
            ),
            "objective_sum": round(sum(r["objective"] for r in per_question), 6),
            "n_selection_changed_vs_core01": sum(
                1 for r in per_question if r["diff_vs_core01"]["added"] or r["diff_vs_core01"]["removed"]
            ),
            "mean_objective_delta_vs_core01": round(
                sum(objective_deltas) / len(objective_deltas), 6
            )
            if objective_deltas
            else None,
            "gold_source_recall_mean": round(
                sum(r["gold_eval"]["recall"] for r in per_question if r["gold_eval"]["recall"] is not None)
                / max(
                    1,
                    sum(1 for r in per_question if r["gold_eval"]["recall"] is not None),
                ),
                4,
            ),
        },
        "small_pool_gap": gaps,
        "notes": [
            "真实数据无已核实冲突关系：比较请求保留，覆盖状态为 unknown_metadata，不声称完成。",
            "版本关系全部 unknown；未做时点核验。",
            "角色为开发规则，非专家标注。",
            "差异是完整配置差，不能归因单一组件。",
        ],
    }

    (out_dir / "per_question.jsonl").write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in per_question) + "\n",
        encoding="utf-8",
    )
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "gap-report.json").write_text(
        json.dumps(gaps, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    manifest = {
        "artifact": "pace_core02_offline",
        "created_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
        "command": ".venv/bin/python eval/src/benchmark/pace_research/pace_core02_offline.py",
        "snapshot": str(snapshot),
        "previous": str(prev_dir),
        "pool_cache_status": cache_status,
        "material_fingerprint_sha256": {
            "retrieval.jsonl": _sha256(snapshot / "retrieval.jsonl"),
            "vdb_chunks.json": _sha256(
                REPO / "eval/src/benchmark/data/light_rag_unified62/rag_storage/light_rag_unified62/vdb_chunks.json"
            ),
            "dataset": _sha256(DEFAULT_DATASET),
            "evidence.sqlite3": _sha256(
                REPO / "eval/src/benchmark/data/evidence_store/evidence.sqlite3"
            ),
        },
        "code_sha256": {
            "src/prenatal_rag/evidence/joint_selection.py": _sha256(
                REPO / "src/prenatal_rag/evidence/joint_selection.py"
            ),
            "src/prenatal_rag/evidence/pace_package.py": _sha256(
                REPO / "src/prenatal_rag/evidence/pace_package.py"
            ),
            "src/prenatal_rag/citations/backref.py": _sha256(
                REPO / "src/prenatal_rag/citations/backref.py"
            ),
            "src/prenatal_rag/postcheck/version_safety.py": _sha256(
                REPO / "src/prenatal_rag/postcheck/version_safety.py"
            ),
            "eval/src/benchmark/pace_research/qa_unit.py": _sha256(
                REPO / "eval/src/benchmark/pace_research/qa_unit.py"
            ),
            "eval/src/benchmark/pace_research/pace_core02_offline.py": _sha256(Path(__file__)),
            "eval/src/benchmark/pace_research/pool_cache.py": _sha256(
                REPO / "eval/src/benchmark/pace_research/pool_cache.py"
            ),
        },
        "outputs": {
            "per_question.jsonl": _sha256(out_dir / "per_question.jsonl"),
            "summary.json": _sha256(out_dir / "summary.json"),
            "gap-report.json": _sha256(out_dir / "gap-report.json"),
        },
        "external_model_requests": 0,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {"summary": summary, "manifest": manifest}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PACE-CORE-02 50 题离线重跑")
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--prev", type=Path, default=DEFAULT_PREV)
    parser.add_argument("--refresh-cache", action="store_true")
    args = parser.parse_args(argv)
    result = run(args.snapshot, args.out, args.prev, refresh_cache=args.refresh_cache)
    print(json.dumps(result["summary"]["aggregate"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

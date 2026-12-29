"""R1 更正：用同一 v2 目标重算 CORE-01 / CORE-02 的目标差。

CORE-01 记录没有 ``objective`` 字段，CORE-02 曾把缺失基准当 0，导致“+19.195”
实际是当前均值。本模块按**相同候选属性、目标与配置**分别计算旧集合与新集合的
F，再报告差值；无法重构（锚点消失/材料漂移）时为 null 并写明原因。
原产物不修改，输出为版本化更正。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmark.pace_research.pace_eval import (  # noqa: E402
    DEFAULT_POOL_CACHE,
    DEFAULT_SNAPSHOT,
    K,
    TOKEN_BUDGET,
    build_candidates,
)
from benchmark.pace_research.pace_offline import (  # noqa: E402
    comparison_requested,
    required_roles_for,
)
from benchmark.pace_research.pool_cache import load_pool_inputs_cached  # noqa: E402
from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row  # noqa: E402
from benchmark.pace_research.snapshot_wide_candidates import DEFAULT_DATASET  # noqa: E402
from prenatal_rag.evidence.joint_selection import (  # noqa: E402
    CONFIG_VERSION,
    JointSelectionConfig,
    objective_value,
)

DEFAULT_CORE01 = REPO / "eval/src/benchmark/results/pace_research/core/pace-core-20261028-v1"
DEFAULT_CORE02 = REPO / "eval/src/benchmark/results/pace_research/core/pace-core02-20261029-v1"


def _load_records(path: Path) -> dict[str, dict[str, Any]]:
    return {
        row["question_id"]: row
        for row in (
            json.loads(line)
            for line in (path / "per_question.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    }


def reconcile(
    *,
    core01: Path = DEFAULT_CORE01,
    core02: Path = DEFAULT_CORE02,
    snapshot: Path = DEFAULT_SNAPSHOT,
    pool_cache: Path = DEFAULT_POOL_CACHE,
) -> dict[str, Any]:
    prev = _load_records(core01)
    cur = _load_records(core02)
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

    per_question: list[dict[str, Any]] = []
    for qid in sorted(cur):
        question = questions[qid]
        fused, sources = fuse_row(rows[qid])
        pool = eligible_pool(fused, vectors, sources)
        candidates = build_candidates(question, pool=pool, anchor_text=anchor_text)
        by_id = {candidate.id: candidate for candidate in candidates}
        required = required_roles_for(question)
        config = JointSelectionConfig(
            k=K,
            token_budget=TOKEN_BUDGET,
            required_roles=required,
            comparison_intent=comparison_requested(question),
        )
        old_ids = [str(a) for a in prev.get(qid, {}).get("selected_anchors", [])]
        new_ids = [str(a) for a in cur[qid]["selected_anchors"]]
        missing = [anchor for anchor in old_ids if anchor not in by_id]
        if not old_ids:
            old_value = None
            reason = "core01 记录缺少 selected_anchors"
        elif missing:
            old_value = None
            reason = f"旧锚点已不在当前候选池: {missing}"
        else:
            old_value = objective_value(old_ids, candidates=by_id, config=config)
            reason = None
        new_value = objective_value(new_ids, candidates=by_id, config=config)
        per_question.append(
            {
                "question_id": qid,
                "old_anchors": [int(a) for a in old_ids],
                "new_anchors": [int(a) for a in new_ids],
                "old_objective": old_value,
                "new_objective": new_value,
                "delta": None if old_value is None else round(new_value - old_value, 9),
                "delta_is_null_reason": reason,
                "core02_recorded_delta": cur[qid].get("diff_vs_core01", {}).get("objective_delta"),
            }
        )

    deltas = [item["delta"] for item in per_question if item["delta"] is not None]
    nulls = [item for item in per_question if item["delta"] is None]
    recorded = [item["core02_recorded_delta"] for item in per_question]
    return {
        "artifact": "r1_objective_correction",
        "version": 1,
        "created_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
        "supersedes": {
            "core02_field": "per_question[].diff_vs_core01.objective_delta",
            "core02_summary_field": "aggregate.mean_objective_delta_vs_core01",
            "core02_artifacts": [
                str(core02 / "per_question.jsonl"),
                str(core02 / "summary.json"),
            ],
            "reason": "CORE-02 把缺失的 CORE-01 目标基准当作 0，差值等于当前均值，不能作为改善证据。",
            "core02_artifacts_preserved": True,
        },
        "config_version": CONFIG_VERSION,
        "k": K,
        "token_budget": TOKEN_BUDGET,
        "pool_cache_status": cache_status,
        "n_questions": len(per_question),
        "mean_delta": round(sum(deltas) / len(deltas), 6) if deltas else None,
        "n_comparable": len(deltas),
        "n_null": len(nulls),
        "null_reasons": {item["question_id"]: item["delta_is_null_reason"] for item in nulls},
        "core02_recorded_mean_delta": round(
            sum(d for d in recorded if d is not None) / max(1, len(recorded)), 6
        ),
        "per_question": per_question,
        "note": "同 v2 候选属性/目标/配置下逐题重算；null 表示旧集合无法重构，不得置零。",
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="R1 目标差版本化更正")
    parser.add_argument("--core01", type=Path, default=DEFAULT_CORE01)
    parser.add_argument("--core02", type=Path, default=DEFAULT_CORE02)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    payload = reconcile(core01=args.core01, core02=args.core02)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "n": payload["n_questions"],
                "comparable": payload["n_comparable"],
                "null": payload["n_null"],
                "mean_delta": payload["mean_delta"],
                "core02_recorded": payload["core02_recorded_mean_delta"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

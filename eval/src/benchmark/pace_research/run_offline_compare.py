"""离线对照：A00 / A11 / S_mmr 在同一融合候选池上的检索层选取（零 LLM、零 embedding API）。

输入全部来自已冻结产物：
- 快照 ``retrieval.jsonl``：每题 bm25 / graph / vector 三路排名与 scored 元数据；
- LightRAG ``vdb_chunks.json``：chunk 向量（经 ``VectorIndex`` 读取，以 matrix 为准）；
- 真值层 evidence store:anchor 文本;桥接沿用 ``build_vdb_bridge_detail``(与快照构建同一函数)。

候选池（所有臂共用）：三路 RRF 融合后、且 anchor 具备向量的候选，保序。无向量候选
对所有臂一并剔除，并在输出中逐题计数，不做静默丢弃。

anchor 向量:由 ``vector_policy.build_anchor_vectors`` 给出(政策 ``mfv-policy-20261016-v1``):仅已核实映射的行参与聚合,
去重后等权平均再单位化;不再按两两余弦整锚点剔除。旧池只作对照,见报告 ``pool`` 字段。

臂：
- A00：过滤后置、无去冗余（现状基线，``select_arm``）；
- A11：过滤前置、同 source 限额去冗余（``select_arm``）；
- S_mmr：MMR，不过滤、无来源限额（``mmr_select``，λ 固定，不做调参）。

注意:三臂均受 k 与 token 预算约束;完整锚点超预算则跳过并继续后续候选。A00 / A11 为"不补位"语义,入选数可少于 k;S_mmr 同样可因预算少于 k。
报告入选数、字符数与实际 token(仅计入选锚点的证据块口径),三臂在同一预算下比较。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmark.pace_research.arm_contexts import ARMS_THREE, SMMR_ARM, build_arm_contexts  # noqa: E402
from benchmark.pace_research.evidence_budget import EVIDENCE_TOKEN_BUDGET, TOKENIZER, row_cost_fn  # noqa: E402
from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row, load_pool_inputs  # noqa: E402
from benchmark.pace_research.snapshot_wide_candidates import (  # noqa: E402
    DEFAULT_DATASET,
    DEFAULT_EVIDENCE_STORE,
    DEFAULT_LIGHT_RAG,
)
from benchmark.pace_research.vector_policy import POLICY_VERSION  # noqa: E402
from prenatal_rag.conditions import classify_text, parse_query_conditions  # noqa: E402

DEFAULT_SNAPSHOT = REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "r0" / "snapshot"
DEFAULT_OUT = REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "offline_compare" / "offline-compare.json"

MMR_LAMBDA = 0.7


def current_material_fingerprint(snapshot_dir: Path) -> dict[str, str]:
    """当前材料指纹(与 run() 报告中的 ``fingerprint_sha256`` 同口径);供漂移门禁复用。"""
    return {
        "retrieval.jsonl": _sha256(snapshot_dir / "retrieval.jsonl"),
        "vdb_chunks.json": _sha256(DEFAULT_LIGHT_RAG / "vdb_chunks.json"),
        "dataset": _sha256(DEFAULT_DATASET),
        "evidence.sqlite3": _sha256(DEFAULT_EVIDENCE_STORE / "evidence.sqlite3"),
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()



def _recall(anchors: Sequence[int], sources: Mapping[int, str | None], gold: set[str]) -> float | None:
    if not gold:
        return None
    srcs = {sources.get(a) for a in anchors}
    srcs.discard(None)
    return len(srcs & gold) / len(gold)


def _arm_contexts(
    pool: list[dict[str, Any]],
    vectors: Mapping[int, Sequence[float]],
    *,
    k: int,
    max_per_source: int,
    token_budget: int,
    anchor_text: Mapping[int, str],
    verdict_of: Callable[[dict[str, Any]], Any],
) -> dict[str, dict[str, Any]]:
    return {
        arm: build_arm_contexts(
            pool,
            arm=arm,
            k=k,
            max_per_source=max_per_source,
            token_budget=token_budget,
            anchor_text=anchor_text,
            verdict_of=verdict_of,
            vectors=vectors if arm == SMMR_ARM else None,
            lambda_mult=MMR_LAMBDA,
        )
        for arm in ARMS_THREE
    }


def run(snapshot_dir: Path, out_path: Path, k: int, max_per_source: int, token_budget: int) -> dict[str, Any]:
    if k <= 0:
        raise ValueError(f"k 必须为正整数，得到 {k}")

    retrieval_path = snapshot_dir / "retrieval.jsonl"
    rows = [json.loads(line) for line in retrieval_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    questions = {q["question_id"]: q for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))}

    pool_inputs = load_pool_inputs()
    anchor_text = pool_inputs.anchor_text
    vectors = pool_inputs.vectors
    legacy_vectors = pool_inputs.legacy_vectors
    pool_report = pool_inputs.pool_report
    vdb_path = DEFAULT_LIGHT_RAG / "vdb_chunks.json"

    arms = ARMS_THREE
    per_question: list[dict[str, Any]] = []
    for row in rows:
        qid = row["question_id"]
        question = questions.get(qid)
        if question is None:
            raise ValueError(f"快照题 {qid} 不在数据集中")
        fused, sources = fuse_row(row)
        cond = parse_query_conditions(question["question"])

        def verdict_of(r: dict[str, Any], _cond=cond) -> Any:
            return classify_text(anchor_text.get(r["anchor_id"], ""), _cond)

        cost_of = row_cost_fn(anchor_text)
        pool = eligible_pool(fused, vectors, sources)
        legacy_pool = eligible_pool(fused, legacy_vectors, sources)
        pool_by_id = {r["anchor_id"]: r for r in pool}
        ctx = _arm_contexts(
            pool,
            vectors,
            k=k,
            max_per_source=max_per_source,
            token_budget=token_budget,
            anchor_text=anchor_text,
            verdict_of=verdict_of,
        )
        ctx_legacy = _arm_contexts(
            legacy_pool,
            legacy_vectors,
            k=k,
            max_per_source=max_per_source,
            token_budget=token_budget,
            anchor_text=anchor_text,
            verdict_of=verdict_of,
        )
        picked = {arm: [c["anchor_id"] for c in ctx[arm]["contexts"]] for arm in arms}
        picked_legacy = {arm: [c["anchor_id"] for c in ctx_legacy[arm]["contexts"]] for arm in arms}
        for arm in arms:
            anchors = picked[arm]
            if len(anchors) > k or len(set(anchors)) != len(anchors):
                raise ValueError(f"{qid}: {arm} 入选数 {len(anchors)} 超过 k={k} 或重复")
            if sum(cost_of(pool_by_id[a]) for a in anchors) > token_budget:
                raise ValueError(f"{qid}: {arm} 实际 token 超过预算 {token_budget}")

        gold = {g["guide"] for g in question.get("gold_sources", []) if g.get("guide")}
        base = set(picked["A00"])
        arm_results: dict[str, Any] = {}
        for arm in arms:
            anchors = picked[arm]
            arm_results[arm] = {
                "anchors": anchors,
                "n_selected": len(anchors),
                "budget_slots_used": round(len(anchors) / k, 4),
                "chars": sum(len(anchor_text.get(a, "")) for a in anchors),
                "tokens": sum(cost_of(pool_by_id[a]) for a in anchors),
                "gold_source_recall": _recall(anchors, sources, gold),
                "new_vs_A00": len(set(anchors) - base),
                "legacy_pool": {
                    "gold_source_recall": _recall(picked_legacy[arm], sources, gold),
                    "added": sorted(set(anchors) - set(picked_legacy[arm])),
                    "removed": sorted(set(picked_legacy[arm]) - set(anchors)),
                },
            }

        per_question.append(
            {
                "question_id": qid,
                "has_query_vector": bool(row["vector"]["ranking"]),
                "fused_pool_size": len(fused),
                "eligible_pool_size": len(pool),
                "eligible_pool_size_legacy": len(legacy_pool),
                "pool_added": sorted({r["anchor_id"] for r in pool} - {r["anchor_id"] for r in legacy_pool}),
                "pool_removed": sorted({r["anchor_id"] for r in legacy_pool} - {r["anchor_id"] for r in pool}),
                "dropped_no_vector": len(fused) - len(pool),
                "budget_binding_by_arm": {
                    arm: any(d.get("reason") == "token_budget" for d in ctx[arm]["detail"]["dropped"])
                    for arm in arms
                },
                "gold_sources": sorted(gold),
                "arms": arm_results,
            }
        )

    def _aggregate(subset: list[dict[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {"n_questions": len(subset)}
        out["n_budget_binding_by_arm"] = {
            arm: sum(1 for q in subset if q["budget_binding_by_arm"][arm]) for arm in arms
        }
        for arm in arms:
            recalls = [q["arms"][arm]["gold_source_recall"] for q in subset if q["arms"][arm]["gold_source_recall"] is not None]
            out[arm] = {
                "n_with_gold": len(recalls),
                "mean_gold_source_recall": round(sum(recalls) / len(recalls), 4) if recalls else None,
                "mean_selected": round(sum(q["arms"][arm]["n_selected"] for q in subset) / len(subset), 2) if subset else None,
                "mean_budget_slots_used": round(sum(q["arms"][arm]["budget_slots_used"] for q in subset) / len(subset), 4) if subset else None,
                "mean_chars": round(sum(q["arms"][arm]["chars"] for q in subset) / len(subset), 1) if subset else None,
                "mean_tokens": round(sum(q["arms"][arm]["tokens"] for q in subset) / len(subset), 1) if subset else None,
                "mean_new_vs_A00": round(sum(q["arms"][arm]["new_vs_A00"] for q in subset) / len(subset), 2) if subset else None,
            }
        return out

    report = {
        "config": {
            "k": k,
            "max_per_source": max_per_source,
            "token_budget": token_budget,
            "tokenizer": TOKENIZER,
            "mmr_lambda": MMR_LAMBDA,
            "vector_policy": POLICY_VERSION,
            "snapshot": str(snapshot_dir),
        },
        "fingerprint_sha256": current_material_fingerprint(snapshot_dir),
        "pool": pool_report,
        "aggregate": {
            "all": _aggregate(per_question),
            "with_query_vector": _aggregate([q for q in per_question if q["has_query_vector"]]),
            "without_query_vector": _aggregate([q for q in per_question if not q["has_query_vector"]]),
        },
        "per_question": per_question,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if out_path.exists() and out_path.read_text(encoding="utf-8") != body:
        raise SystemExit(f"产物已存在且内容不同,拒绝静默覆盖: {out_path}(请使用新版本后缀)")
    out_path.write_text(body, encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="离线对照：A00 / A11 / S_mmr 检索层选取")
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--k", type=int, default=16)
    parser.add_argument("--max-per-source", type=int, default=2)
    parser.add_argument("--token-budget", type=int, default=EVIDENCE_TOKEN_BUDGET)
    args = parser.parse_args(argv)
    report = run(args.snapshot, args.out, args.k, args.max_per_source, args.token_budget)
    print(json.dumps(report["aggregate"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

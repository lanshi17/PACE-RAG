"""多行锚点归因与候选池影响分析（零 API）。

1. 多行锚点：同一 anchor 被多条 vdb 记录桥接。对每个锚点记录：
   - 行的 source（由 SOURCE_ID 头或 full_doc_id 前缀独立解析）是否与 anchor 所属 source 一致；
   - 行正文与 anchor 正文的最长公共子串占 anchor 长度的比例 anchor_cov；
   - 行两两最长公共子串占较短行的比例 pair_lcs_frac；
   - 桥接强度 match_chars（≤200 表示仅靠 chunk 前缀匹配）；
   - 行单位向量两两最小余弦 min_pairwise_cos；低于 AMBIGUITY_MIN_COS 的 anchor 被排除。
   kind：存在某对 pair_lcs_frac ≥ OVERLAP_THRESHOLD → same_source_overlapping_windows，否则 same_source_different_fragment。
2. 候选池影响：未限制池（fused 全部锚点）与限制池（仅保留有向量的锚点）各自跑 A00，
   比较入选集合。限制池 A00 与 offline-compare.json 逐题比对，作为复现校验。
"""

from __future__ import annotations

import collections
import difflib
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, cast

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from benchmark.pace_research.arm_selection import select_arm  # noqa: E402
from benchmark.pace_research.evidence_budget import EVIDENCE_TOKEN_BUDGET, row_cost_fn  # noqa: E402
from benchmark.pace_research.run_offline_compare import (  # noqa: E402
    DEFAULT_DATASET,
    DEFAULT_SNAPSHOT,
)
from benchmark.pace_research.pool_inputs import fuse_row  # noqa: E402
from benchmark.pace_research.snapshot_wide_candidates import (  # noqa: E402
    DEFAULT_EVIDENCE_STORE,
    DEFAULT_LIGHT_RAG,
    _norm,
    build_vdb_bridge_detail,
)
from prenatal_rag.conditions import classify_text, parse_query_conditions  # noqa: E402
from prenatal_rag.evidence_store import EvidenceStore  # noqa: E402
from prenatal_rag.retrieval import reciprocal_rank_fusion  # noqa: E402
from prenatal_rag.retrieval.vectors import VectorIndex  # noqa: E402

OFFLINE = REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "offline_compare"
OUT = OFFLINE / "attribution-20261014.json"
OFFLINE_COMPARE = OFFLINE / "offline-compare.json"
K = 16
MAX_PER_SOURCE = 2
OVERLAP_THRESHOLD = 0.5
PREFIX_ONLY_CHARS = 200


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _body(content: str) -> str:
    """与 build_vdb_bridge_detail 相同的正文归一化：去掉 3 行 SOURCE_ID 头（若有）。"""
    if content.startswith("SOURCE_ID:"):
        content = "\n".join(content.split("\n")[3:])
    return _norm(content.replace("## Page 1", " ").replace("## Page 2", " "))


def _row_source(record: dict[str, Any], sids: set[str]) -> str | None:
    """行所属 source：优先 SOURCE_ID 头，否则 full_doc_id 前缀；与桥接的 max-len 规则一致。"""
    content = str(record.get("content", ""))
    if content.startswith("SOURCE_ID:"):
        ident = content[len("SOURCE_ID:") : content.find("\n")].strip()
    else:
        ident = str(record.get("full_doc_id", ""))
    cands = [s for s in sids if ident.startswith(s) or s.startswith(ident)]
    return max(cands, key=len) if cands else None


# 旧池(历史对照):与 attribution-20261014.json 同口径,仅用于复现该产物;运行时池见 vector_policy。
AMBIGUITY_MIN_COS = 0.9


def _unit(vec: tuple[float, ...] | list[float]) -> list[float]:
    if not all(math.isfinite(x) for x in vec):
        raise ValueError("向量含非有限值")
    norm = math.sqrt(math.fsum(x * x for x in vec))
    if norm == 0.0:
        raise ValueError("零向量无法归一化")
    return [x / norm for x in vec]


def _dot(a: list[float], b: list[float]) -> float:
    return math.fsum(x * y for x, y in zip(a, b))


def legacy_anchor_vectors(
    key_to_anchor: dict[str, int], index: VectorIndex
) -> tuple[dict[int, list[float]], dict[str, Any]]:
    """anchor -> 单位向量；多行映射取均值，歧义 anchor 剔出（历史口径）。"""
    keys_by_anchor: dict[int, list[str]] = {}
    for key, anchor in key_to_anchor.items():
        keys_by_anchor.setdefault(anchor, []).append(key)

    vectors: dict[int, list[float]] = {}
    ambiguous: list[int] = []
    multi = 0
    for anchor, keys in keys_by_anchor.items():
        units = [_unit(index.vector(k)) for k in keys]
        if len(units) == 1:
            vectors[anchor] = units[0]
            continue
        multi += 1
        min_cos = min(
            _dot(units[i], units[j]) for i in range(len(units)) for j in range(i + 1, len(units))
        )
        if min_cos < AMBIGUITY_MIN_COS:
            ambiguous.append(anchor)
            continue
        mean = [math.fsum(col) / len(units) for col in zip(*units)]
        vectors[anchor] = _unit(mean)

    info = {
        "vdb_rows_mapped": len(key_to_anchor),
        "anchors_mapped": len(keys_by_anchor),
        "anchors_with_vector": len(vectors),
        "multi_row_anchors": multi,
        "excluded_ambiguous": sorted(ambiguous),
        "ambiguity_min_cos": AMBIGUITY_MIN_COS,
    }
    return vectors, info



def _lcs(a: str, b: str) -> int:
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return matcher.find_longest_match(0, len(a), 0, len(b)).size


def _multi_row_section(
    store: EvidenceStore,
    payload: dict[str, Any],
    index: VectorIndex,
    meta: dict[str, dict[str, Any]],
    key_to_anchor: dict[str, int],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    chunks = {c.anchor_id: c for c in store.iter_chunks()}
    sids = {c.source_id for c in chunks.values()}
    records = {r["__id__"]: r for r in payload["data"]}
    by_anchor: dict[int, list[str]] = collections.defaultdict(list)
    for key, anchor in key_to_anchor.items():
        by_anchor[anchor].append(key)

    out: list[dict[str, Any]] = []
    for anchor in sorted(a for a, ks in by_anchor.items() if len(ks) > 1):
        keys = by_anchor[anchor]
        chunk = chunks[anchor]
        anchor_text = _norm(chunk.text)
        bodies = [_body(str(records[k].get("content", ""))) for k in keys]
        units = [_unit(index.vector(k)) for k in keys]
        pair_lcs: list[float] = []
        min_cos = 1.0
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                denom = max(1, min(len(bodies[i]), len(bodies[j])))
                pair_lcs.append(round(_lcs(bodies[i], bodies[j]) / denom, 3))
                min_cos = min(min_cos, _dot(units[i], units[j]))
        out.append(
            {
                "anchor_id": anchor,
                "anchor_source": chunk.source_id,
                "n_rows": len(keys),
                "row_ids": keys,
                "row_sources": [_row_source(records[k], sids) for k in keys],
                "row_sources_match_anchor": all(_row_source(records[k], sids) == chunk.source_id for k in keys),
                "bridge_match_chars": [meta[k].get("match_chars") for k in keys],
                "bridge_prefix_only": [(meta[k].get("match_chars") or 0) <= PREFIX_ONLY_CHARS for k in keys],
                "anchor_len": len(anchor_text),
                "anchor_cov": [round(_lcs(anchor_text, b) / max(1, len(anchor_text)), 3) for b in bodies],
                "pair_lcs_frac": pair_lcs,
                "min_pairwise_cos": round(min_cos, 4),
                "excluded_by_ambiguity": min_cos < AMBIGUITY_MIN_COS,
                "kind": "same_source_overlapping_windows"
                if pair_lcs and max(pair_lcs) >= OVERLAP_THRESHOLD
                else "same_source_different_fragment",
            }
        )
    summary = {
        "n_multi_anchors": len(out),
        "n_multi_rows": sum(m["n_rows"] for m in out),
        "kind_counts": dict(collections.Counter(m["kind"] for m in out)),
        "n_excluded_by_ambiguity": sum(m["excluded_by_ambiguity"] for m in out),
        "n_all_rows_same_source": sum(m["row_sources_match_anchor"] for m in out),
        "n_rows_prefix_only": sum(sum(m["bridge_prefix_only"]) for m in out),
        "anchor_cov_min": min(min(m["anchor_cov"]) for m in out),
        "pair_lcs_max": max(max(m["pair_lcs_frac"]) for m in out),
    }
    return out, summary


def _pool_impact(store: EvidenceStore, vectors: dict[int, list[float]]) -> dict[str, Any]:
    anchor_text = {c.anchor_id: c.text for c in store.iter_chunks()}
    cost_of = row_cost_fn(anchor_text)
    rows = [
        json.loads(line)
        for line in (DEFAULT_SNAPSHOT / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    questions = {q["question_id"]: q for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))}
    stored = {q["question_id"]: q for q in json.loads(OFFLINE_COMPARE.read_text(encoding="utf-8"))["per_question"]}

    def pool_of(ids: list[int], sources: dict[int, str | None]) -> list[dict[str, Any]]:
        return [{"anchor_id": a, "source_id": sources.get(a), "retrieval_rank": i} for i, a in enumerate(ids, start=1)]

    per_q: list[dict[str, Any]] = []
    for row in rows:
        qid = row["question_id"]
        cond = parse_query_conditions(questions[qid]["question"])

        def verdict_of(r: dict[str, Any], _c: Any = cond) -> Any:
            return classify_text(anchor_text.get(r["anchor_id"], ""), _c)

        ranked = reciprocal_rank_fusion([row["bm25"]["ranking"], row["graph"]["ranking"], row["vector"]["ranking"]])
        fused = [int(cast(Any, a)) for a in ranked]
        sources = fuse_row(row)[1]
        restricted = [a for a in fused if a in vectors]
        a_full = [
            e["anchor_id"]
            for e in select_arm(pool_of(fused, sources), arm="A00", k=K, max_per_source=MAX_PER_SOURCE, token_budget=EVIDENCE_TOKEN_BUDGET, cost_of=cost_of, verdict_of=verdict_of)["kept"]
        ]
        a_restr = [
            e["anchor_id"]
            for e in select_arm(pool_of(restricted, sources), arm="A00", k=K, max_per_source=MAX_PER_SOURCE, token_budget=EVIDENCE_TOKEN_BUDGET, cost_of=cost_of, verdict_of=verdict_of)["kept"]
        ]
        per_q.append(
            {
                "question_id": qid,
                "has_query_vector": bool(row["vector"]["ranking"]),
                "full_pool": len(fused),
                "restricted_pool": len(restricted),
                "A00_full": a_full,
                "A00_restricted": a_restr,
                "A00_selection_changed": set(a_full) != set(a_restr),
                "reproduces_offline_compare": stored[qid]["arms"]["A00"]["anchors"] == a_restr,
            }
        )

    def agg(sub: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "n": len(sub),
            "n_selection_changed": sum(r["A00_selection_changed"] for r in sub),
            "n_reproduces_offline_compare": sum(r["reproduces_offline_compare"] for r in sub),
            "mean_full_pool": round(sum(r["full_pool"] for r in sub) / len(sub), 2),
            "mean_restricted_pool": round(sum(r["restricted_pool"] for r in sub) / len(sub), 2),
        }

    return {
        "all": agg(per_q),
        "with_query_vector": agg([r for r in per_q if r["has_query_vector"]]),
        "without_query_vector": agg([r for r in per_q if not r["has_query_vector"]]),
        "per_question": per_q,
    }


def main() -> int:
    store = EvidenceStore(DEFAULT_EVIDENCE_STORE)
    vdb_path = DEFAULT_LIGHT_RAG / "vdb_chunks.json"
    payload = json.loads(vdb_path.read_text(encoding="utf-8"))
    index = VectorIndex.from_vdb_json(vdb_path)
    key_to_anchor, meta = build_vdb_bridge_detail(store, payload)
    vectors, bridge_info = legacy_anchor_vectors(key_to_anchor, index)

    multi, multi_summary = _multi_row_section(store, payload, index, meta, key_to_anchor)
    impact = _pool_impact(store, vectors)
    artifact = {
        "source_script": "eval/src/benchmark/pace_research/attribute_multi_row_anchors.py",
        "inputs": {
            "vdb_chunks.json_sha256": _sha256(vdb_path),
            "retrieval.jsonl_sha256": _sha256(DEFAULT_SNAPSHOT / "retrieval.jsonl"),
            "offline-compare.json_sha256": _sha256(OFFLINE_COMPARE),
        },
        "params": {
            "k": K,
            "max_per_source": MAX_PER_SOURCE,
            "ambiguity_min_cos": AMBIGUITY_MIN_COS,
            "overlap_threshold": OVERLAP_THRESHOLD,
            "prefix_only_chars": PREFIX_ONLY_CHARS,
        },
        "bridge_info": bridge_info,
        "bridge_unmapped_rows": [k for k, m in meta.items() if m["bridge"] != "ok"],
        "multi_row_summary": multi_summary,
        "multi_row_anchors": multi,
        "pool_impact": {k: v for k, v in impact.items() if k != "per_question"},
        "pool_impact_per_question": impact["per_question"],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(artifact, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"multi_row_summary": multi_summary, "pool_impact": artifact["pool_impact"]}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

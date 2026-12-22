"""Gold-blind service candidate-depth sweep using cached query vectors."""

from __future__ import annotations

import hashlib
import json
import statistics
from pathlib import Path
from typing import Any

from benchmark.common.embeddings import decode_vector
from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from benchmark.pace_research.rrf_context_candidate import (
    DEFAULT_DATASET,
    DEFAULT_QUERY_VECTORS,
    DEFAULT_RESULTS,
    DEFAULT_STORE,
    DEFAULT_VDB,
)
from benchmark.report.bm25_vector_rrf_ablation import _paired_bootstrap
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import Bm25Index, OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest, search

DEFAULT_OUT = Path("docs/archive/2026-11-27/pace-service-candidate-depth-sweep.json")
DEPTHS = (8, 16, 32)


def run(
    *, out_path: Path = DEFAULT_OUT, depths: tuple[int, ...] = DEPTHS
) -> dict[str, Any]:
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    depths = tuple(dict.fromkeys(int(v) for v in depths))
    if not depths or any(v <= 0 for v in depths):
        raise ValueError("depths must be positive")
    cache = json.loads(DEFAULT_QUERY_VECTORS.read_text(encoding="utf-8"))
    questions = json.loads(DEFAULT_RESULTS.read_text(encoding="utf-8"))["results"]
    frozen: dict[str, dict[str, list[int]]] = {str(v): {} for v in depths}
    with EvidenceStore(DEFAULT_STORE, read_only=True) as store:
        chunks = tuple(store.iter_chunks())
        vectors = VectorIndex.from_vdb_json(DEFAULT_VDB)
        projection = json.loads(DEFAULT_VDB.read_text(encoding="utf-8"))["data"]
        projection_texts = {
            str(row["__id__"]): str(row.get("content", "")) for row in projection
        }
        text_path = DEFAULT_VDB.parent / "kv_store_text_chunks.json"
        if text_path.exists():
            projection_texts.update(
                {
                    str(k): str(v.get("content", "") if isinstance(v, dict) else v)
                    for k, v in json.loads(text_path.read_text()).items()
                }
            )
        bridge = OverlapBridge.build(projection_texts, store)
        bm25 = Bm25Index.from_store(store)
        for depth in depths:
            for row in questions:
                qid = str(row["question_id"])
                vector = decode_vector(cache["queries"][qid])
                response = search(
                    SearchRequest(
                        question=str(row["question"]), k=16, candidate_limit=depth
                    ),
                    store=store,
                    bm25=bm25,
                    bridge=bridge,
                    vectors=vectors,
                    embed_query=lambda _query, v=vector: v,
                    source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
                )
                frozen[str(depth)][qid] = [
                    int(item.anchor_id) for item in response.items
                ]
    # Gold is read only after every service depth has been frozen.
    gold = {
        str(row["question_id"]): row
        for row in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
    }
    summary: dict[str, Any] = {}
    for depth in depths:
        rows: list[dict[str, Any]] = []
        for qid, anchors in frozen[str(depth)].items():
            gold_row = gold[qid]
            evidence = [
                {
                    "text": next(c.text for c in chunks if int(c.anchor_id) == aid),
                    "source_id": next(
                        c.source_id for c in chunks if int(c.anchor_id) == aid
                    ),
                }
                for aid in anchors
            ]
            claims = [
                str(v)
                for v in gold_row.get("must_have_statements", [])
                if str(v).strip()
            ]
            overlaps = [
                float(lexical_coverage(claim, evidence)["matched_term_ratio"])
                for claim in claims
            ]
            sources = {
                str(v.get("guide") or v.get("source_id") or "")
                for v in gold_row.get("gold_sources", [])
                if isinstance(v, dict)
            } - {""}
            selected_sources = {str(v["source_id"]) for v in evidence}
            rows.append(
                {
                    "question_id": qid,
                    "macro_claim_overlap": statistics.fmean(overlaps)
                    if overlaps
                    else 0.0,
                    "gold_source_recall": len(sources & selected_sources) / len(sources)
                    if sources
                    else None,
                    "anchor_count": len(anchors),
                }
            )
        summary[str(depth)] = {
            "mean_macro_claim_overlap": round(
                statistics.fmean(v["macro_claim_overlap"] for v in rows), 4
            ),
            "mean_gold_source_recall": round(
                statistics.fmean(
                    v["gold_source_recall"]
                    for v in rows
                    if v["gold_source_recall"] is not None
                ),
                4,
            ),
            "mean_anchor_count": round(
                statistics.fmean(v["anchor_count"] for v in rows), 3
            ),
            "rows": rows,
        }
    baseline = summary[str(depths[0])]["rows"]
    for depth in depths[1:]:
        current = summary[str(depth)]["rows"]
        summary[str(depth)]["vs_top8_claim_overlap"] = _paired_bootstrap(
            [v["macro_claim_overlap"] for v in current],
            [v["macro_claim_overlap"] for v in baseline],
        )
    payload = {
        "artifact": "pace-service-candidate-depth-sweep",
        "status": "completed_no_requests",
        "depths": list(depths),
        "rrf_k": 60,
        "external_requests": 0,
        "gold_isolation": "All service searches for every depth were frozen before gold was read.",
        "inputs_sha256": {
            str(p): hashlib.sha256(Path(p).read_bytes()).hexdigest()
            for p in (DEFAULT_DATASET, DEFAULT_QUERY_VECTORS, DEFAULT_VDB)
        },
        "summary": summary,
        "limitations": [
            "Development-set gold-aware diagnostic; no holdout generalization.",
            "Lexical coverage and source recall are proxies, not answer quality or safety.",
            "Facet expansion is disabled; each depth uses the whole-question cached vector.",
        ],
    }
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))

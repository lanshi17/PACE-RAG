"""Replay the PACE service with cached whole-question vectors; no model requests."""

import hashlib
import json
import statistics
from pathlib import Path
from benchmark.common.embeddings import decode_vector
from benchmark.pace_research.rrf_context_candidate import (
    DEFAULT_STORE,
    DEFAULT_VDB,
    DEFAULT_QUERY_VECTORS,
    DEFAULT_RESULTS,
)
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import Bm25Index, OverlapBridge, VectorIndex
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.service import SearchRequest, search


def main() -> None:
    out = Path("docs/archive/2026-11-27/pace-service-single-query-replay.json")
    cache = json.loads(DEFAULT_QUERY_VECTORS.read_text())
    questions = json.loads(DEFAULT_RESULTS.read_text())["results"]
    comparison = json.loads(
        Path(
            "eval/src/benchmark/results/pace_research/context_candidates/20261125-bm25-vector-rrf-top8-context-v1.json"
        ).read_text()
    )
    base = {str(r["question_id"]): r for r in comparison["records"]}
    projection = json.loads(DEFAULT_VDB.read_text())["data"]
    texts = {str(r["__id__"]): str(r.get("content", "")) for r in projection}
    p = DEFAULT_VDB.parent / "kv_store_text_chunks.json"
    if p.exists():
        texts.update(
            {
                str(k): str(v.get("content", "") if isinstance(v, dict) else v)
                for k, v in json.loads(p.read_text()).items()
            }
        )
    with EvidenceStore(DEFAULT_STORE, read_only=True) as store:
        index = Bm25Index.from_store(store)
        vectors = VectorIndex.from_vdb_json(DEFAULT_VDB)
        bridge = OverlapBridge.build(texts, store)
        result = []
        for row in questions:
            qid = str(row["question_id"])
            question = str(row["question"])
            vec = decode_vector(cache["queries"][qid])
            if len(vec) != cache["dimensions"]:
                raise ValueError("cache dimension mismatch")
            response = search(
                SearchRequest(question=question, k=16, candidate_limit=8),
                store=store,
                bm25=index,
                bridge=bridge,
                vectors=vectors,
                embed_query=lambda q, v=vec: v,
                source_roles=lambda s: frozenset({EvidenceRole.GUIDELINE}),
            )
            anchors = [int(x.anchor_id) for x in response.items]
            old = list(
                dict.fromkeys(
                    int(x["anchor_id"])
                    for x in base[qid]["pace_selector"]["selected_fragments"]
                )
            )
            result.append(
                {
                    "question_id": qid,
                    "service_anchor_ids": anchors,
                    "offline_anchor_ids": old,
                    "shared_anchor_ids": sorted(set(anchors) & set(old)),
                    "service_count": len(anchors),
                    "offline_unique_count": len(old),
                    "service_coverage_status": response.coverage.as_dict(),
                    "trace": [
                        x
                        for x in response.trace
                        if x.get("stage") in ("query_recall", "query_rrf")
                    ],
                }
            )
            print(qid, len(anchors), len(set(anchors) & set(old)), flush=True)
    summary = {
        "questions": len(result),
        "identical_anchor_sets": sum(
            set(r["service_anchor_ids"]) == set(r["offline_anchor_ids"]) for r in result
        ),
        "mean_shared_anchors": round(
            statistics.fmean(len(r["shared_anchor_ids"]) for r in result), 3
        ),
        "mean_service_anchors": round(
            statistics.fmean(r["service_count"] for r in result), 3
        ),
        "mean_offline_unique_anchors": round(
            statistics.fmean(r["offline_unique_count"] for r in result), 3
        ),
    }
    payload = {
        "artifact": "pace-service-single-query-offline-replay",
        "status": "completed_no_requests",
        "external_requests": 0,
        "scope": "whole-question cached embedding only; facet expansion disabled; service uses development guideline roles; no gold fields",
        "cache_sha256": hashlib.sha256(DEFAULT_QUERY_VECTORS.read_bytes()).hexdigest(),
        "summary": summary,
        "rows": result,
        "limitations": [
            "This is not the full multi-facet online path and does not evaluate answer quality or semantic support.",
            "Offline comparator uses different fragmentation and role selection.",
        ],
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()

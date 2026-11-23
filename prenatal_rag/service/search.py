"""PACE knowledge-base search: three channels -> RRF -> selection -> package.

The service owns retrieval and evidence selection.  It does not plan
conversation turns, call a model, or know about ReMe workspace paths.

Inputs beyond the request are explicit, reusable resources: a BM25 index,
optional LightRAG graph/vector projections and their overlap bridge, an
embedding callback, reviewed metadata, and an optional development role rule.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from prenatal_rag.evidence.joint_selection import (
    JointSelectionConfig,
    count_text_tokens,
    select_joint,
)
from prenatal_rag.evidence.metadata import MetadataIndex
from prenatal_rag.evidence.pace_package import build_package_from_selection
from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.retrieval.bm25 import Bm25Index, tokenize
from prenatal_rag.retrieval.bridge import OverlapBridge
from prenatal_rag.retrieval.graph import LightRagChunkGraph
from prenatal_rag.retrieval.pipeline import (
    EmbeddingChannel,
    GraphChannel,
    condition_seed_anchors,
    parallel_recall,
)
from prenatal_rag.retrieval.rrf import reciprocal_rank_fusion, top_k
from prenatal_rag.retrieval.vectors import VectorIndex
from prenatal_rag.service.candidates import RoleResolver, build_joint_candidates
from prenatal_rag.service.contracts import Coverage, SearchRequest, SearchResponse

__all__ = ["search"]


def _sha256_payload(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _ranking_ids(ranked: Sequence[Any]) -> list[int]:
    return [int(item.chunk_id if hasattr(item, "chunk_id") else item) for item in ranked]


def _coverage(
    *,
    queries: Sequence[str],
    items: Sequence[Any],
    missing_roles: Sequence[str],
    incomplete_reasons: Sequence[str],
    comparison_missing: Sequence[str],
) -> Coverage:
    selected_tokens: set[str] = set()
    for item in items:
        selected_tokens.update(tokenize(item.text))
    facets = tuple(queries)
    uncovered = tuple(
        query
        for query in queries
        if not (set(tokenize(query)) & selected_tokens)
    )
    return Coverage(
        facets=facets,
        uncovered_facets=uncovered,
        missing_roles=tuple(missing_roles),
        incomplete_reasons=tuple(incomplete_reasons),
        comparison_missing=tuple(comparison_missing),
    )


def search(
    request: SearchRequest,
    *,
    store: EvidenceStore,
    bm25: Bm25Index | None = None,
    graph: LightRagChunkGraph | None = None,
    bridge: OverlapBridge | None = None,
    vectors: VectorIndex | None = None,
    embed_query: Callable[[str], Sequence[float]] | None = None,
    metadata: MetadataIndex | None = None,
    source_roles: RoleResolver | None = None,
    count_tokens: Callable[[str], int] = count_text_tokens,
) -> SearchResponse:
    """Run the PACE retrieval and selection pipeline for one request."""
    chunks = tuple(store.iter_chunks())
    if bm25 is None and "bm25" in request.channels:
        bm25 = Bm25Index.build(
            (chunk.anchor_id, chunk.source_id, chunk.text) for chunk in chunks
        )

    queries = request.all_queries()
    retrieval_trace: list[dict[str, Any]] = []
    per_query_rankings: list[list[int]] = []
    for query in queries:
        channel_rankings: list[list[int]] = []
        channel_counts: dict[str, int] = {}
        if "bm25" in request.channels and bm25 is not None:
            hits = bm25.search(query, k=request.candidate_limit)
            ids = _ranking_ids(hits)
            channel_rankings.append(ids)
            channel_counts["bm25"] = len(ids)
        if "graph" in request.channels:
            if graph is not None and bridge is not None:
                seeds = condition_seed_anchors(store, request.conditions)
                graph_rank = GraphChannel(graph=graph, bridge=bridge).rank(
                    seeds, k=request.candidate_limit
                )
                channel_rankings.append(graph_rank)
                channel_counts["graph"] = len(graph_rank)
            else:
                channel_counts["graph"] = 0
                retrieval_trace.append({"stage": "channel_skipped", "channel": "graph", "query": query})
        if "vector" in request.channels:
            if vectors is not None and bridge is not None and embed_query is not None:
                vector_rank = EmbeddingChannel(index=vectors, bridge=bridge).rank(
                    embed_query(query), k=request.candidate_limit
                )
                channel_rankings.append(vector_rank)
                channel_counts["vector"] = len(vector_rank)
            else:
                channel_counts["vector"] = 0
                retrieval_trace.append({"stage": "channel_skipped", "channel": "vector", "query": query})
        if len(channel_rankings) == 2:
            fused = parallel_recall(
                channel_rankings[0], channel_rankings[1], k=request.candidate_limit
            )
        elif len(channel_rankings) >= 3:
            fused = parallel_recall(
                channel_rankings[0],
                channel_rankings[1],
                k=request.candidate_limit,
                embedding_ranking=channel_rankings[2],
            )
        elif len(channel_rankings) == 1:
            fused = top_k(channel_rankings[0], request.candidate_limit)
        else:
            fused = []
        per_query_rankings.append([int(item) for item in fused])
        retrieval_trace.append(
            {
                "stage": "query_recall",
                "query": query,
                "channels": dict(channel_counts),
                "candidate_count": len(fused),
                "rrf_k": 60,
            }
        )

    if len(per_query_rankings) == 1:
        candidate_ids = list(per_query_rankings[0])
    else:
        candidate_ids = [
            int(item)
            for item in top_k(
                reciprocal_rank_fusion(per_query_rankings, k=60),
                request.candidate_limit,
            )
        ]
    retrieval_trace.append(
        {"stage": "query_rrf", "query_count": len(per_query_rankings), "candidate_count": len(candidate_ids)}
    )

    conditions_by_anchor = {
        anchor_id: store.conditions_for(anchor_id) for anchor_id in candidate_ids
    }
    candidates = build_joint_candidates(
        chunks=chunks,
        ranking=candidate_ids,
        conditions=request.conditions,
        conditions_by_anchor=conditions_by_anchor,
        metadata=metadata,
        source_roles=source_roles,
    )
    config = JointSelectionConfig(
        k=request.k,
        token_budget=request.token_budget,
        required_roles=request.required_roles,
        comparison_intent=request.comparison_intent,
    )
    selection = select_joint(
        candidates,
        k=request.k,
        token_budget=request.token_budget,
        required_roles=request.required_roles,
        comparison_intent=request.comparison_intent,
        comparison=request.comparison,
        count_tokens=count_tokens,
        config=config,
    )
    package = build_package_from_selection(
        question=request.question,
        selection=selection,
        token_budget=request.token_budget,
        count_tokens=count_tokens,
    )
    coverage = _coverage(
        queries=queries,
        items=package.items,
        missing_roles=tuple(sorted(role.value for role in selection.missing_roles)),
        incomplete_reasons=selection.incomplete_reasons,
        comparison_missing=tuple(f"{group}/{side}" for group, side in selection.comparison.missing),
    )
    trace = tuple(retrieval_trace + [dict(step) for step in package.trace])
    payload = {
        "schema_version": "pace-kb-v1",
        "question": request.question,
        "items": [item.as_dict() for item in package.items],
        "coverage": coverage.as_dict(),
        "budget": dict(package.budget),
        "trace": [dict(step) for step in trace],
    }
    return SearchResponse(
        question=request.question,
        items=package.items,
        coverage=coverage,
        budget=package.budget,
        trace=trace,
        fingerprint=_sha256_payload(payload),
        evidence_block=package.evidence_block,
    )

"""PACE knowledge-base search: BM25 + vector RRF -> selection -> package.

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

from prenatal_rag.conditions.phenopacket import resolve_query_conditions
from prenatal_rag.evidence.coverage_balance import (
    annotate_coverage_metadata,
    apply_optimization_profile,
    term_jaccard_similarity,
)
from prenatal_rag.evidence.joint_selection import (
    OPTIMIZATION_BASELINE,
    JointSelectionConfig,
    count_text_tokens,
    select_joint,
)
from prenatal_rag.evidence.metadata import MetadataIndex
from prenatal_rag.evidence.pace_package import build_package_from_selection
from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.retrieval.bm25 import Bm25Index
from prenatal_rag.retrieval.bridge import OverlapBridge
from prenatal_rag.retrieval.graph import LightRagChunkGraph
from prenatal_rag.retrieval.pipeline import (
    EmbeddingChannel,
    GraphChannel,
    bm25_vector_rrf,
    condition_seed_anchors,
)
from prenatal_rag.retrieval.rrf import RANKING_K, reciprocal_rank_fusion, top_k
from prenatal_rag.retrieval.vectors import VectorIndex
from prenatal_rag.service.candidates import (
    RoleResolver,
    build_joint_candidates,
    fragment_long_candidates,
)
from prenatal_rag.service.contracts import (
    SCHEMA_VERSION,
    Coverage,
    SearchRequest,
    SearchResponse,
)

__all__ = ["RetrievalConfigurationError", "search"]


class RetrievalConfigurationError(RuntimeError):
    """Raised when a required retrieval channel cannot be executed.

    The service fails closed instead of returning a result produced by a
    single retriever.  This makes a missing vector index or embedder visible
    to callers and keeps offline comparisons honest.
    """

    def __init__(self, missing_channels: Sequence[str]) -> None:
        self.missing_channels = tuple(dict.fromkeys(str(item) for item in missing_channels))
        self.trace = {
            "stage": "retrieval_configuration_error",
            "fusion_policy": "bm25_vector_rrf",
            "missing_channels": list(self.missing_channels),
            "rrf_k": RANKING_K,
        }
        super().__init__(
            "BM25 + vector RRF unavailable; missing required resources: "
            + ", ".join(self.missing_channels)
        )


def _sha256_payload(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _ranking_ids(ranked: Sequence[Any]) -> list[int]:
    return [int(item.chunk_id if hasattr(item, "chunk_id") else item) for item in ranked]


def _coerce_chunk_id(value: Any) -> int:
    """Normalize the generic RRF return type at the service boundary."""
    return int(value)


def _coverage(
    *,
    queries: Sequence[str],
    facet_evidence_indices: Mapping[str, Sequence[int]],
    missing_roles: Sequence[str],
    incomplete_reasons: Sequence[str],
    comparison_missing: Sequence[str],
) -> Coverage:
    facets = tuple(queries)
    uncovered = tuple(
        query
        for query in queries
        if not facet_evidence_indices.get(query)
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
    include_evidence_level: bool = True,
) -> SearchResponse:
    """Run PACE retrieval with mandatory BM25 + vector RRF.

    ``graph`` may add a third ranking signal, but only after the mandatory
    BM25/vector base fusion is available.  Missing required resources raise
    :class:`RetrievalConfigurationError`; there is no single-channel
    fallback.
    """
    chunks = tuple(store.iter_chunks())
    if bm25 is None and "bm25" in request.channels:
        bm25 = Bm25Index.build(
            (chunk.anchor_id, chunk.source_id, chunk.text) for chunk in chunks
        )

    missing_required: list[str] = []
    if bm25 is not None and not bm25.is_compatible(
        (chunk.anchor_id, chunk.source_id, chunk.text) for chunk in chunks
    ):
        missing_required.append("bm25_index_stale")
    if bridge is not None and not bridge.is_compatible(
        (chunk.anchor_id, chunk.source_id, chunk.text) for chunk in chunks
    ):
        missing_required.append("overlap_bridge_stale")
    if bridge is not None and not bridge.has_fingerprints:
        missing_required.append("overlap_bridge_unbound")
    if "bm25" not in request.channels:
        missing_required.append("bm25")
    if "vector" not in request.channels:
        missing_required.append("vector")
    if bm25 is None:
        missing_required.append("bm25_index")
    elif len(bm25) == 0:
        missing_required.append("bm25_index_empty")
    if vectors is None:
        missing_required.append("vector_index")
    elif len(vectors) == 0:
        missing_required.append("vector_index_empty")
    if bridge is None:
        missing_required.append("overlap_bridge")
    if embed_query is None:
        missing_required.append("embed_query")
    if missing_required:
        raise RetrievalConfigurationError(missing_required)

    # The configuration gate above is also the type-narrowing boundary: all
    # four mandatory BM25/vector resources are non-null beyond this point.
    assert bm25 is not None
    assert vectors is not None
    assert bridge is not None
    assert embed_query is not None

    queries = request.all_queries()
    conditions = resolve_query_conditions(
        request.conditions,
        request.patient.conditions if request.patient is not None else None,
    )
    valid_anchor_ids = {chunk.anchor_id for chunk in chunks}
    retrieval_trace: list[dict[str, Any]] = []
    per_query_rankings: list[list[int]] = []
    graph_fused = False
    for query in queries:
        channel_counts: dict[str, int] = {}
        # Required base channels.  Both rankings are computed before any
        # optional graph signal is considered.
        hits = bm25.search(query, k=request.candidate_limit, candidates=valid_anchor_ids)
        bm25_rank = _ranking_ids(hits)
        channel_counts["bm25"] = len(bm25_rank)
        query_vector = tuple(embed_query(query))
        if not any(component != 0 for component in query_vector):
            raise RetrievalConfigurationError(["query_embedding_zero"])
        vector_rank = EmbeddingChannel(index=vectors, bridge=bridge).rank(
            query_vector, k=request.candidate_limit, candidates=valid_anchor_ids
        )
        if not vector_rank:
            raise RetrievalConfigurationError(["vector_projection_no_usable_anchors"])
        channel_counts["vector"] = len(vector_rank)
        base_fused = bm25_vector_rrf(
            bm25_rank, vector_rank, k=request.candidate_limit, rrf_k=RANKING_K
        )

        graph_rank: list[int] | None = None
        if "graph" in request.channels:
            if graph is not None and bridge is not None:
                seeds = condition_seed_anchors(store, conditions)
                graph_rank = GraphChannel(graph=graph, bridge=bridge).rank(
                    seeds, k=request.candidate_limit
                )
                channel_counts["graph"] = len(graph_rank)
            else:
                channel_counts["graph"] = 0
                retrieval_trace.append({"stage": "channel_skipped", "channel": "graph", "query": query})
        if graph_rank is None:
            fused = base_fused
            fusion_policy = "bm25_vector_rrf"
        else:
            # The graph route is additive.  It is never used unless the
            # mandatory BM25/vector fusion above has already completed.
            fused = list(
                top_k(
                    reciprocal_rank_fusion([base_fused, graph_rank], k=RANKING_K),
                    request.candidate_limit,
                )
            )
            fusion_policy = "bm25_vector_rrf+graph"
            graph_fused = True
        per_query_rankings.append([_coerce_chunk_id(item) for item in fused])
        retrieval_trace.append(
            {
                "stage": "query_recall",
                "query": query,
                "channels": dict(channel_counts),
                # Deterministic diagnostics for retrieval-quality gates. These
                # are ranks/IDs only; no gold labels or model scores leak into
                # the service response.
                "channel_top_ids": {
                    "bm25": list(bm25_rank),
                    "vector": list(vector_rank),
                    "graph": list(graph_rank or []),
                },
                "channel_presence": {
                    "bm25": True,
                    "vector": True,
                    "graph": graph_rank is not None,
                },
                "candidate_count": len(fused),
                "fused_candidate_ids": list(fused),
                "base_fusion_count": len(base_fused),
                "fusion_policy": fusion_policy,
                "rrf_k": RANKING_K,
            }
        )

    facet_candidate_ids = {
        query: {str(anchor_id) for anchor_id in ranking}
        for query, ranking in zip(queries, per_query_rankings, strict=True)
    }
    facet_attribution_basis = "per_query_bm25_vector_rrf_candidates"
    facet_reserve_ids: list[int] = []
    if len(per_query_rankings) == 1:
        candidate_ids: list[int] = list(per_query_rankings[0])
    else:
        candidate_ids = [
            _coerce_chunk_id(item)
            for item in top_k(
                reciprocal_rank_fusion(per_query_rankings, k=RANKING_K),
                request.candidate_limit,
            )
        ]
        # Query-level RRF can erase a specialist passage that appears only in
        # one planned facet. Preserve two unseen candidates per facet as a
        # gold-blind coverage reserve; joint selection still enforces roles,
        # source diversity and the token budget downstream.
        for ranking in per_query_rankings:
            added = 0
            # Keep both the strongest and the deepest fused candidate. The
            # latter protects a facet-specific passage that is consistently
            # outranked by whole-question evidence but still survived the
            # per-facet RRF cutoff.
            reserve_order = list(dict.fromkeys([*ranking[:1], *ranking[-1:]]))
            for value in reserve_order:
                anchor_id = _coerce_chunk_id(value)
                if anchor_id in candidate_ids or anchor_id in facet_reserve_ids:
                    continue
                facet_reserve_ids.append(anchor_id)
                added += 1
                if added >= 2:
                    break
        # Insert reserves near the front of the selector ranking. Their RRF
        # scores remain untouched; this only prevents a facet-specific passage
        # from receiving a low retrieval_rank that makes it impossible for the
        # budgeted joint selector to consider.
        reserve_slot = min(len(candidate_ids), max(1, request.k // 3))
        candidate_ids = (
            candidate_ids[:reserve_slot]
            + facet_reserve_ids
            + candidate_ids[reserve_slot:]
        )
    retrieval_trace.append(
        {
            "stage": "query_rrf",
            "query_count": len(per_query_rankings),
            "candidate_count": len(candidate_ids),
            "candidate_ids": list(candidate_ids),
            "facet_reserve_count": len(facet_reserve_ids),
            "facet_reserve_per_query": 2,
            "fusion_policy": (
                "bm25_vector_rrf+graph" if graph_fused
                else "bm25_vector_rrf"
            ),
            "rrf_k": RANKING_K,
        }
    )

    conditions_by_anchor = {
        anchor_id: store.conditions_for(anchor_id) for anchor_id in candidate_ids
    }
    candidates = build_joint_candidates(
        chunks=chunks,
        ranking=candidate_ids,
        conditions=conditions,
        conditions_by_anchor=conditions_by_anchor,
        metadata=metadata,
        source_roles=source_roles,
        facet_reserve_ids=frozenset(facet_reserve_ids),
    )
    if request.fragment_threshold_tokens is not None:
        chunks_by_id = {int(chunk.anchor_id): chunk for chunk in chunks}
        candidates = fragment_long_candidates(
            candidates,
            chunks_by_id=chunks_by_id,
            threshold_tokens=request.fragment_threshold_tokens,
            max_fragment_tokens=request.fragment_max_tokens,
        )
        fragment_bm25 = Bm25Index.build(
            (index, candidate.source_id, candidate.text)
            for index, candidate in enumerate(candidates)
        )
        fragment_rankings = [list(range(len(candidates)))]
        facet_fragment_ids: dict[str, set[str]] = {}
        for query in queries:
            ranking = [
                int(hit.chunk_id)
                for hit in fragment_bm25.search(query, k=len(candidates))
            ]
            fragment_rankings.append(ranking)
            facet_fragment_ids[query] = {candidates[index].id for index in ranking}
        fragment_order = [
            _coerce_chunk_id(value)
            for value in top_k(
                reciprocal_rank_fusion(fragment_rankings, k=RANKING_K),
                len(candidates),
            )
        ]
        candidates = [candidates[index] for index in fragment_order]
        facet_candidate_ids = facet_fragment_ids
        facet_attribution_basis = "per_query_fragment_bm25_candidates"
        retrieval_trace.append(
            {
                "stage": "fragment_candidate_rerank",
                "fragment_threshold_tokens": request.fragment_threshold_tokens,
                "fragment_max_tokens": request.fragment_max_tokens,
                "input_anchor_candidate_count": len(candidate_ids),
                "fragment_candidate_count": len(candidates),
                "fusion_policy": "retrieved_anchor_rrf_order+facet_bm25_rrf",
                "rrf_k": RANKING_K,
            }
        )
    optimization_profile = request.optimization_profile
    if optimization_profile != OPTIMIZATION_BASELINE:
        # ``facet_candidate_ids`` maps each planned query to the fused anchor
        # or fragment IDs that survived retrieval.  It is gold-blind and is
        # used only to protect multi-facet coverage during packing.
        facet_membership = {
            index: facet_candidate_ids.get(query, frozenset())
            for index, query in enumerate(queries)
        }
        candidates = annotate_coverage_metadata(
            candidates,
            queries,
            facet_membership=facet_membership,
        )
    config = JointSelectionConfig(
        k=request.k,
        token_budget=request.token_budget,
        required_roles=request.required_roles,
        comparison_intent=request.comparison_intent,
        include_evidence_level=include_evidence_level,
    )
    config = apply_optimization_profile(config, optimization_profile)
    selection = select_joint(
        candidates,
        k=request.k,
        token_budget=request.token_budget,
        required_roles=request.required_roles,
        comparison_intent=request.comparison_intent,
        comparison=request.comparison,
        count_tokens=count_tokens,
        config=config,
        similarity=(
            term_jaccard_similarity
            if config.similarity_penalty > 0
            else None
        ),
    )
    package = build_package_from_selection(
        question=request.question,
        selection=selection,
        token_budget=request.token_budget,
        count_tokens=count_tokens,
    )
    facet_evidence_indices = {
        query: [
            item.index
            for item in package.items
            if (item.fragment_id or item.anchor_id) in candidate_keys
        ]
        for query, candidate_keys in facet_candidate_ids.items()
    }
    coverage = _coverage(
        queries=queries,
        facet_evidence_indices=facet_evidence_indices,
        missing_roles=tuple(sorted(role.value for role in selection.missing_roles)),
        incomplete_reasons=selection.incomplete_reasons,
        comparison_missing=tuple(f"{group}/{side}" for group, side in selection.comparison.missing),
    )
    retrieval_trace.append(
        {
            "stage": "facet_evidence_attribution",
            "basis": facet_attribution_basis,
            "definition": "selected evidence item was ranked for this query facet",
            "facet_evidence_indices": facet_evidence_indices,
        }
    )
    retrieval_trace.append(
        {
            "stage": "context_optimization_policy",
            "profile": optimization_profile,
            "coverage_weight": config.coverage_weight,
            "facet_coverage_weight": config.facet_coverage_weight,
            "token_cost_weight": config.token_cost_weight,
            "relevance_weight": config.relevance_weight,
            "similarity_penalty": config.similarity_penalty,
            "gold_isolation": "query text and candidate text only",
        }
    )
    trace = tuple(retrieval_trace + [dict(step) for step in package.trace])
    budget = {
        **package.budget,
        "required_roles": sorted(role.value for role in request.required_roles),
        "optimization_profile": optimization_profile,
    }
    payload = {
        "schema_version": SCHEMA_VERSION,
        "question": request.question,
        "items": [item.as_dict() for item in package.items],
        "coverage": coverage.as_dict(),
        "budget": budget,
        "trace": [dict(step) for step in trace],
    }
    return SearchResponse(
        question=request.question,
        items=package.items,
        coverage=coverage,
        budget=budget,
        trace=trace,
        fingerprint=_sha256_payload(payload),
        evidence_block=package.evidence_block,
        patient_context=(
            request.patient.as_dict()
            if request.patient is not None
            else None
        ),
    )

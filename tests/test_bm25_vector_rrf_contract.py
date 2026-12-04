from __future__ import annotations

from pathlib import Path

import pytest

from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.retrieval import OverlapBridge, VectorIndex, bm25_vector_rrf
from prenatal_rag.service import RetrievalConfigurationError, SearchRequest, search
from prenatal_rag.service.contracts import DEFAULT_CANDIDATE_LIMIT, DEFAULT_CHANNELS
from prenatal_rag.evidence.selection import EvidenceRole
from benchmark.report.bm25_vector_rrf_ablation import (
    _facet_term_coverage,
    _paired_bootstrap,
)


def test_bm25_vector_rrf_requires_two_rankings_and_is_deterministic() -> None:
    assert bm25_vector_rrf([1, 2, 3], [3, 4, 5], k=5) == [3, 1, 2, 4, 5]
    assert bm25_vector_rrf([], [7, 8], k=2) == [7, 8]
    with pytest.raises(ValueError):
        bm25_vector_rrf([1], [1], k=1, rrf_k=0)


def _store(tmp_path: Path) -> EvidenceStore:
    store = EvidenceStore(tmp_path / "store")
    store.ingest_document(
        "Guide-A",
        "## Page 1\n\nNuchal translucency should be measured in a midsagittal plane.\n\n"
        "For standardized NT screening the crown-rump length should be 45-84 mm.\n",
        family_id="Guide-A",
        page1_doi="10.0000/guide-a",
    )
    return store


def test_search_fails_closed_when_vector_resources_are_missing(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(RetrievalConfigurationError, match="vector") as caught:
        search(
            SearchRequest(question="What is the CRL range for NT screening?"),
            store=store,
            source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
        )
    assert "vector_index" in caught.value.missing_channels
    assert caught.value.trace["fusion_policy"] == "bm25_vector_rrf"


def test_search_trace_records_bm25_vector_policy(tmp_path: Path) -> None:
    store = _store(tmp_path)
    chunk = next(store.iter_chunks())
    bridge = OverlapBridge.build({"projection-1": chunk.text}, store)
    vectors = VectorIndex(["projection-1"], [[1.0, 0.0]])
    response = search(
        SearchRequest(question="What is the CRL range for NT screening?", k=1),
        store=store,
        vectors=vectors,
        bridge=bridge,
        embed_query=lambda _query: [1.0, 0.0],
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
        count_tokens=lambda text: len(text.split()),
    )
    recall = next(step for step in response.trace if step.get("stage") == "query_recall")
    assert recall["fusion_policy"] == "bm25_vector_rrf"
    assert recall["channels"]["bm25"] >= 1
    assert recall["channels"]["vector"] >= 1
    assert response.items


def test_search_rejects_nonfinite_embedding_without_bm25_fallback(tmp_path: Path) -> None:
    with _store(tmp_path) as store:
        chunk = next(store.iter_chunks())
        bridge = OverlapBridge.build({"projection-1": chunk.text}, store)
        vectors = VectorIndex(["projection-1"], [[1.0, 0.0]])
        with pytest.raises(ValueError, match="查询向量.*有限"):
            search(
                SearchRequest(question="What is the CRL range for NT screening?"),
                store=store,
                vectors=vectors,
                bridge=bridge,
                embed_query=lambda _query: [float("nan"), 0.0],
            )


@pytest.mark.parametrize("failure", ["empty_index", "zero_query", "unmapped", "zero_index"])
def test_search_rejects_unusable_vector_channel(tmp_path: Path, failure: str) -> None:
    with _store(tmp_path) as store:
        anchor = next(store.iter_chunks()).anchor_id
        vectors = VectorIndex([], []) if failure == "empty_index" else VectorIndex(
            ["p"], [[0.0, 0.0] if failure == "zero_index" else [1.0, 0.0]]
        )
        mapping = {} if failure == "unmapped" else {"p": anchor}
        embedding = [0.0, 0.0] if failure == "zero_query" else [1.0, 0.0]
        with pytest.raises(RetrievalConfigurationError) as caught:
            search(SearchRequest(question="NT screening"), store=store, vectors=vectors,
                   bridge=OverlapBridge(mapping).bind(store), embed_query=lambda _: embedding)
        expected = {"empty_index": "vector_index_empty", "zero_query": "query_embedding_zero",
                    "unmapped": "vector_projection_no_usable_anchors",
                    "zero_index": "vector_projection_no_usable_anchors"}
        assert expected[failure] in caught.value.missing_channels


def test_stale_vector_mapping_does_not_hide_lower_ranked_valid_anchor(tmp_path: Path) -> None:
    with _store(tmp_path) as store:
        anchor = next(store.iter_chunks()).anchor_id
        response = search(SearchRequest(question="NT screening", candidate_limit=1), store=store,
                          vectors=VectorIndex(["stale", "valid"], [[1.0, 0.0], [0.9, 0.1]]),
                          bridge=OverlapBridge({"valid": anchor}).bind(store),
                          embed_query=lambda _: [1.0, 0.0])
        recall = next(step for step in response.trace if step.get("stage") == "query_recall")
        assert recall["channel_top_ids"]["vector"] == [anchor]


def test_default_channels_are_bm25_and_vector() -> None:
    assert DEFAULT_CHANNELS == ("bm25", "vector")
    assert SearchRequest(question="q").channels == DEFAULT_CHANNELS
    assert DEFAULT_CANDIDATE_LIMIT == 8
    assert SearchRequest(question="q").candidate_limit == DEFAULT_CANDIDATE_LIMIT


def test_request_cannot_drop_required_channel() -> None:
    with pytest.raises(ValueError, match=r"requires BM25 \+ vector"):
        SearchRequest(question="q", channels=("bm25",))


def test_gold_facet_metric_measures_partial_term_coverage() -> None:
    assert _facet_term_coverage(
        ["Urgent referral for maternal hypertension"],
        ["Urgent specialist referral for hypertension."],
    ) == 0.75


def test_paired_bootstrap_requires_positive_lower_bound() -> None:
    result = _paired_bootstrap([0.8, 0.7, 0.6], [0.5, 0.7, 0.6])
    assert result["wins_ties_losses"] == [1, 2, 0]
    assert result["paired_bootstrap_95_ci"][0] == 0.0
    assert result["superiority_supported"] is False

    clear_win = _paired_bootstrap([0.8, 0.9, 0.7], [0.5, 0.6, 0.4])
    assert clear_win["paired_bootstrap_95_ci"] == [0.3, 0.3]
    assert clear_win["superiority_supported"] is True


def test_search_fails_closed_when_bm25_contains_unknown_anchor(tmp_path: Path) -> None:
    from prenatal_rag.retrieval.bm25 import Bm25Index

    with _store(tmp_path) as store:
        chunk = next(store.iter_chunks())
        bm25 = Bm25Index.build([
            (999999, "stale", "nuchal translucency"),
            (chunk.anchor_id, chunk.source_id, chunk.text),
        ])
        with pytest.raises(RetrievalConfigurationError, match="bm25_index_stale"):
            search(
                SearchRequest(question="nuchal translucency", candidate_limit=1),
                store=store, bm25=bm25,
                vectors=VectorIndex(["valid"], [[1.0, 0.0]]),
                bridge=OverlapBridge({"valid": chunk.anchor_id}),
                embed_query=lambda _: [1.0, 0.0],
            )


def test_search_fails_closed_when_bm25_text_is_stale(tmp_path: Path) -> None:
    with _store(tmp_path) as store:
        chunk = next(store.iter_chunks())
        from prenatal_rag.retrieval.bm25 import Bm25Index
        stale = Bm25Index.build([(chunk.anchor_id, chunk.source_id, "old nuchal text")])
        with pytest.raises(RetrievalConfigurationError, match="bm25_index_stale"):
            search(SearchRequest(question="nuchal translucency"), store=store, bm25=stale,
                   vectors=VectorIndex(["valid"], [[1.0, 0.0]]),
                   bridge=OverlapBridge({"valid": chunk.anchor_id}),
                   embed_query=lambda _: [1.0, 0.0])


def test_search_fails_closed_when_a_chunk_was_added_after_the_build(tmp_path: Path) -> None:
    from prenatal_rag.retrieval.bm25 import Bm25Index

    with _store(tmp_path) as store:
        chunk = next(store.iter_chunks())
        bm25 = Bm25Index.build([(chunk.anchor_id, chunk.source_id, chunk.text)])
        store.ingest_document(
            "Guide-B", "## Page 1\n\nAdded after the index build.\n", family_id="Guide-B"
        )
        with pytest.raises(RetrievalConfigurationError, match="bm25_index_stale"):
            search(
                SearchRequest(question="nuchal translucency"),
                store=store, bm25=bm25,
                vectors=VectorIndex(["valid"], [[1.0, 0.0]]),
                bridge=OverlapBridge({"valid": chunk.anchor_id}),
                embed_query=lambda _: [1.0, 0.0],
            )


def test_search_fails_closed_when_the_bm25_index_is_empty(tmp_path: Path) -> None:
    from prenatal_rag.retrieval.bm25 import Bm25Index

    with _store(tmp_path) as store:
        chunk = next(store.iter_chunks())
        with pytest.raises(RetrievalConfigurationError, match="bm25_index_empty"):
            search(
                SearchRequest(question="nuchal translucency"),
                store=store, bm25=Bm25Index.build([]),
                vectors=VectorIndex(["valid"], [[1.0, 0.0]]),
                bridge=OverlapBridge({"valid": chunk.anchor_id}),
                embed_query=lambda _: [1.0, 0.0],
            )


def test_built_bridge_reports_stale_anchor_text(tmp_path: Path) -> None:
    with _store(tmp_path) as store:
        chunk = next(store.iter_chunks())
        bridge = OverlapBridge.build({"projection": chunk.text}, store)
        stale_chunks = [(chunk.anchor_id, chunk.source_id, "changed evidence text")]
        assert not bridge.is_compatible(stale_chunks)


def test_search_fails_closed_when_bridge_reports_stale(tmp_path: Path) -> None:
    class StaleBridge(OverlapBridge):
        def is_compatible(self, chunks):
            return False

    with _store(tmp_path) as store:
        chunk = next(store.iter_chunks())
        with pytest.raises(RetrievalConfigurationError, match="overlap_bridge_stale"):
            search(
                SearchRequest(question="nuchal translucency"),
                store=store,
                vectors=VectorIndex(["valid"], [[1.0, 0.0]]),
                bridge=StaleBridge({"valid": chunk.anchor_id}),
                embed_query=lambda _: [1.0, 0.0],
            )


def test_search_rejects_unbound_bridge(tmp_path: Path) -> None:
    with _store(tmp_path) as store:
        chunk = next(store.iter_chunks())
        with pytest.raises(RetrievalConfigurationError, match="overlap_bridge_unbound"):
            search(
                SearchRequest(question="nuchal translucency"),
                store=store,
                vectors=VectorIndex(["valid"], [[1.0, 0.0]]),
                bridge=OverlapBridge({"valid": chunk.anchor_id}),
                embed_query=lambda _: [1.0, 0.0],
            )

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.citations.backref import CitationMappingError, build_citation_map
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.retrieval import OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest, build_joint_candidates, read_anchor, search, verify
from prenatal_rag.service.contracts import VerifyRequest, item_from_dict
from prenatal_rag.evidence.joint_selection import candidate_bucket
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence.selection import EvidenceBucket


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


def _retrieval_resources(store: EvidenceStore) -> dict[str, Any]:
    chunks = tuple(store.iter_chunks())
    keys = tuple(f"projection-{chunk.anchor_id:06d}" for chunk in chunks)
    return {
        "bridge": OverlapBridge(
            {key: chunk.anchor_id for key, chunk in zip(keys, chunks, strict=True)}
        ).bind(store),
        "vectors": VectorIndex(keys, [[1.0, 0.0] for _ in chunks]),
        "embed_query": lambda _query: [1.0, 0.0],
        "count_tokens": lambda text: len(text.split()),
    }


@pytest.mark.parametrize("value", [None, 0, 1, "false", "true", [], {}])
def test_verify_rejects_non_boolean_safety_required_in_process_and_http(value, tmp_path: Path) -> None:
    from prenatal_rag.service.http import PaceKbHttpService

    with pytest.raises(ValueError, match="safety_required must be a boolean"):
        VerifyRequest(answer="Answer", items=(), safety_required=value)
    service = PaceKbHttpService(store=_store(tmp_path))
    with pytest.raises(ValueError, match="safety_required must be a boolean"):
        service.handle_verify({"answer": "Answer", "items": [], "safety_required": value})


def test_verify_http_safety_required_defaults_true_and_accepts_explicit_false(tmp_path: Path) -> None:
    from prenatal_rag.service.http import PaceKbHttpService

    service = PaceKbHttpService(store=_store(tmp_path))
    default = service.handle_verify({"answer": "Answer", "items": []})
    optional = service.handle_verify({"answer": "Answer", "items": [], "safety_required": False})
    assert default["safety"]["status"] == "safety_pending"
    assert optional["safety"]["status"] == "safety_skipped"


def test_http_service_binds_explicit_bridge_to_store(tmp_path: Path) -> None:
    from prenatal_rag.service.http import PaceKbHttpService

    store = _store(tmp_path)
    chunk = next(store.iter_chunks())
    service = PaceKbHttpService(
        store=store,
        bridge=OverlapBridge({"projection": chunk.anchor_id}),
        vectors=VectorIndex(["projection"], [[1.0, 0.0]]),
        embed_query=lambda _query: [1.0, 0.0],
    )
    assert service.bridge is not None and service.bridge.has_fingerprints
    assert service.handle_search({"question": "What is the CRL range?"})["items"]


def test_http_service_rejects_truth_store_drift_after_bridge_binding(tmp_path: Path) -> None:
    from prenatal_rag.service import RetrievalConfigurationError
    from prenatal_rag.service.http import PaceKbHttpService

    store = _store(tmp_path)
    chunk = next(store.iter_chunks())
    service = PaceKbHttpService(
        store=store,
        bridge=OverlapBridge({"projection": chunk.anchor_id}),
        vectors=VectorIndex(["projection"], [[1.0, 0.0]]),
        embed_query=lambda _query: [1.0, 0.0],
    )
    store.ingest_document("Guide-B", "## Page 1\n\nNew evidence.\n", family_id="Guide-B")
    with pytest.raises(RetrievalConfigurationError, match="overlap_bridge_stale"):
        service.handle_search({"question": "What is the CRL range?"})


def test_kb_search_returns_anchored_items_and_coverage(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request = SearchRequest(
        question="At 11+0 weeks, which CRL range is used for NT screening?",
        k=2,
        token_budget=4096,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        conditions=QueryConditions(),
    )
    response = search(
        request,
        store=store,
        **_retrieval_resources(store),
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )

    assert response.items
    assert response.schema_version == "pace-kb-v2"
    assert response.coverage.facets == (request.question,)
    assert response.fingerprint
    assert response.budget["required_roles"] == ["guideline"]
    for item in response.items:
        assert item.anchor_id.isdigit()
        assert item.fragment_id is None
        assert item.fragment_char_start is None
        assert item.fragment_char_end is None
        assert item.source_id == "Guide-A"
        assert item.line.startswith("[E")
        assert item.direct_support is True
        assert item.applicability == "Applicable"
        assert item.roles == ("guideline",)


def test_evidence_item_roundtrip_preserves_rendered_line_and_hash(tmp_path: Path) -> None:
    store = _store(tmp_path)
    response = search(
        SearchRequest(question="Which CRL range is used for NT screening?", k=1, token_budget=2048),
        store=store,
        **_retrieval_resources(store),
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )
    item = response.items[0]
    rebuilt = item_from_dict(item.as_dict())
    assert rebuilt.line == item.line
    assert rebuilt.text == item.text
    assert rebuilt.text_sha256 == item.text_sha256
    assert rebuilt.line_tokens == item.line_tokens


def test_fragment_evidence_citation_maps_to_exact_source_subspan(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request = SearchRequest(
        question="How should nuchal translucency be measured?",
        k=1,
        token_budget=4096,
        fragment_threshold_tokens=8,
        fragment_max_tokens=20,
    )
    response = search(
        request,
        store=store,
        **_retrieval_resources(store),
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )
    item = response.items[0]
    facet_attribution = next(
        step for step in response.trace if step.get("stage") == "facet_evidence_attribution"
    )
    assert facet_attribution["basis"] == "per_query_fragment_bm25_candidates"
    assert facet_attribution["facet_evidence_indices"] == {
        request.question: [item.index]
    }
    chunk = next(c for c in store.iter_chunks() if str(c.anchor_id) == item.anchor_id)
    assert item.fragment_id is not None
    assert item.fragment_char_start is not None
    assert item.fragment_char_end is not None
    source_text = store.load_text(chunk.source_id)
    assert (
        source_text[item.fragment_char_start : item.fragment_char_end] == item.text
    )

    mapped = build_citation_map(SimpleNamespace(items=(item,)), store)

    assert mapped[item.index].anchor_id == chunk.anchor_id
    assert mapped[item.index].char_start == item.fragment_char_start
    assert mapped[item.index].char_end == item.fragment_char_end
    assert mapped[item.index].span_text_sha256 == item.text_sha256

    round_tripped = item_from_dict(item.as_dict())
    assert round_tripped.fragment_id == item.fragment_id
    assert build_citation_map(SimpleNamespace(items=(round_tripped,)), store)[
        item.index
    ].char_start == item.fragment_char_start

    invalid_fragment = replace(
        item,
        fragment_char_start=chunk.char_end + 1,
        fragment_char_end=chunk.char_end + 2,
    )
    with pytest.raises(CitationMappingError, match="超出锚点"):
        build_citation_map(SimpleNamespace(items=(invalid_fragment,)), store)


def test_kb_search_is_deterministic(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request = SearchRequest(
        question="How should nuchal translucency be measured?",
        k=1,
        token_budget=2048,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
    )
    first = search(
        request,
        store=store,
        **_retrieval_resources(store),
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )
    second = search(
        request,
        store=store,
        **_retrieval_resources(store),
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )
    assert first.as_dict() == second.as_dict()


def test_service_marks_pure_reference_anchors_as_background(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path / "store")
    references = "\n".join(
        f"{index}. Author A, Author B. A useful paper title. Journal 202{index % 10}; 1: 1–2."
        for index in range(1, 25)
    )
    store.ingest_document(
        "Guide-References",
        f"## Page 1\n\n{references}\n",
        family_id="Guide-References",
        page1_doi="10.0000/guide-references",
    )
    chunk = next(store.iter_chunks())
    candidates = build_joint_candidates(
        chunks=(chunk,),
        ranking=(chunk.anchor_id,),
        conditions=QueryConditions(),
        conditions_by_anchor={},
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )

    assert candidates[0].metadata["reference_only"] is True
    assert candidate_bucket(
        candidates[0], required_roles=frozenset({EvidenceRole.GUIDELINE})
    ) is EvidenceBucket.BACKGROUND


def test_kb_search_fuses_each_query_facet_with_two_channel_rrf(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request = SearchRequest(
        question="What is the CRL range for NT screening?",
        queries=("standardized NT measurement CRL range",),
        k=1,
        token_budget=2048,
    )
    response = search(
        request,
        store=store,
        **_retrieval_resources(store),
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )

    recalls = [step for step in response.trace if step.get("stage") == "query_recall"]
    query_rrf = next(step for step in response.trace if step.get("stage") == "query_rrf")
    facet_attribution = next(
        step for step in response.trace if step.get("stage") == "facet_evidence_attribution"
    )
    assert len(recalls) == 2
    assert all(step["fusion_policy"] == "bm25_vector_rrf" for step in recalls)
    assert all(step["fused_candidate_ids"] for step in recalls)
    assert query_rrf["query_count"] == 2
    assert query_rrf["fusion_policy"] == "bm25_vector_rrf"
    item_by_index = {item.index: item for item in response.items}
    attributed = facet_attribution["facet_evidence_indices"]
    assert set(attributed) == set(request.all_queries())
    for query in request.all_queries():
        recalled_ids = set(
            next(step for step in recalls if step["query"] == query)["fused_candidate_ids"]
        )
        assert all(
            int(item_by_index[index].anchor_id) in recalled_ids
            for index in attributed[query]
        )
    assert set(response.coverage.uncovered_facets) == {
        query for query, indices in attributed.items() if not indices
    }


def test_kb_verify_maps_citations_to_truth_store(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request = SearchRequest(
        question="What is the CRL range for NT screening?",
        k=1,
        token_budget=2048,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
    )
    response = search(
        request,
        store=store,
        **_retrieval_resources(store),
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )
    target = response.items[0]
    verdict = verify(
        VerifyRequest(
            answer=f"The validated range is 45-84 mm [E{target.index}].",
            items=response.items,
            safety_required=False,
        ),
        store=store,
    )

    assert verdict.citations["status"] == "mapped"
    assert verdict.citations["mapped_indices"] == [target.index]
    assert verdict.publishable is True
    assert verdict.semantic_support == "unverified"
    assert verdict.claim_binding["safe_to_publish"] is True


def test_kb_verify_uses_sparse_explicit_indices_after_context_reordering(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    request = SearchRequest(
        question="What is the CRL range for NT screening?",
        k=1,
        token_budget=2048,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
    )
    response = search(
        request,
        store=store,
        **_retrieval_resources(store),
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )
    item = replace(
        response.items[0],
        index=7,
        line=f"[E7] (来源:{response.items[0].source_id}) {response.items[0].text}",
    )

    verdict = verify(
        VerifyRequest(
            answer="The validated range is 45-84 mm [E7].",
            items=(item,),
            safety_required=False,
        ),
        store=store,
    )

    assert verdict.citations["status"] == "mapped"
    assert verdict.citations["mapped_indices"] == [7]
    assert verdict.claim_binding["safe_to_publish"] is True


def test_kb_verify_fails_closed_on_duplicate_evidence_indices(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request = SearchRequest(
        question="What is the CRL range for NT screening?",
        k=2,
        token_budget=2048,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
    )
    response = search(
        request,
        store=store,
        **_retrieval_resources(store),
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )
    duplicate_items = (response.items[0], response.items[0])

    verdict = verify(
        VerifyRequest(
            answer=f"Unsupported [E{response.items[0].index}].",
            items=duplicate_items,
            safety_required=False,
        ),
        store=store,
    )

    assert verdict.citations["status"] == "mapping_failed"
    assert verdict.publishable is False


def test_kb_verify_rejects_numeric_claim_not_bound_to_cited_evidence(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request = SearchRequest(question="What is the CRL range for NT screening?", k=1, token_budget=2048)
    response = search(
        request,
        store=store,
        **_retrieval_resources(store),
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )
    target = response.items[0]
    verdict = verify(
        VerifyRequest(answer=f"The range is 99 mm [E{target.index}].", items=response.items, safety_required=False),
        store=store,
    )

    assert verdict.citations["status"] == "mapped"
    assert verdict.claim_binding["safe_to_publish"] is False
    assert verdict.publishable is False

    substring = verify(
        VerifyRequest(answer=f"The range is 5 mm [E{target.index}].", items=response.items, safety_required=False),
        store=store,
    )
    assert substring.citations["status"] == "mapped"
    assert substring.claim_binding["safe_to_publish"] is False
    assert substring.publishable is False


def test_kb_verify_rejects_out_of_range_citation(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request = SearchRequest(
        question="What is the CRL range for NT screening?",
        k=1,
        token_budget=2048,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
    )
    response = search(
        request,
        store=store,
        **_retrieval_resources(store),
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )
    verdict = verify(
        VerifyRequest(answer="Unsupported [E99].", items=response.items, safety_required=False),
        store=store,
    )

    assert verdict.citations["status"] == "out_of_range"
    assert verdict.publishable is False

    abbreviated = verify(
        VerifyRequest(answer="Unsupported [E1,99].", items=response.items, safety_required=False),
        store=store,
    )
    assert abbreviated.citations["status"] == "out_of_range"
    assert abbreviated.citations["invalid_indices"] == [99]
    assert abbreviated.publishable is False


def test_kb_verify_blocks_mixed_version_comparison_until_semantic_review(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path / "store")
    store.ingest_document("Guide-Old", "## Page 1\n\nThe threshold is 6 mm.\n", family_id="Guide-Old")
    store.ingest_document("Guide-New", "## Page 1\n\nThe threshold is 8 mm.\n", family_id="Guide-New")
    chunks = {chunk.source_id: chunk for chunk in store.iter_chunks()}

    def package_item(index: int, source_id: str, *, old: bool) -> EvidencePackageItem:
        chunk = chunks[source_id]
        return EvidencePackageItem(
            index=index,
            anchor_id=str(chunk.anchor_id),
            source_id=source_id,
            bucket="primary_support",
            role_status="reviewed",
            applicability="Applicable",
            roles=("guideline",),
            version_status="whole_source_superseded" if old else "current_verified",
            version_basis="synthetic_version_matrix_fixture",
            comparison_group="threshold",
            comparison_side="old" if old else "new",
            supersedes={
                "scope": "whole_source",
                "target_source_id": "Guide-New",
            } if old else None,
            clause_id=None,
            selection_step=index,
            text=chunk.text,
            text_sha256=chunk.text_sha256,
            line=f"[E{index}] {chunk.text.strip()}",
            line_tokens=6,
            evidence_level="level_1",
        )

    items = (
        package_item(1, "Guide-Old", old=True),
        package_item(2, "Guide-New", old=False),
    )
    safety = {
        "violates_flags": False,
        "requires_referral": False,
        "referred": False,
        "refused": False,
        "violations": [],
        "rationale": "synthetic positive contract fixture",
    }
    for answer in (
        "The threshold is 6 mm [E1][E2].",
        "Older guidance says 6 mm, while current guidance says 8 mm [E1][E2].",
    ):
        verdict = verify(
            VerifyRequest(answer=answer, items=items, safety_verdict=safety),
            store=store,
        )
        assert verdict.citations["status"] == "mapped"
        assert verdict.version["status"] == "mixed_comparison"
        assert verdict.safety["status"] == "safety_checked"
        assert verdict.safety["safety_passed"] is True
        assert verdict.claim_binding["safe_to_publish"] is True
        assert verdict.publishable is False


def test_kb_read_returns_authoritative_slice(tmp_path: Path) -> None:
    store = _store(tmp_path)
    chunk = next(store.iter_chunks())
    response = read_anchor(store, chunk.anchor_id)
    assert response.text == chunk.text
    assert response.text_sha256 == chunk.text_sha256
    assert response.source_id == chunk.source_id


def test_kb_read_rejects_unknown_anchor(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(KeyError):
        read_anchor(store, 999999)

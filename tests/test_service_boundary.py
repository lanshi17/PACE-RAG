from __future__ import annotations

from pathlib import Path

import pytest

from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.service import SearchRequest, read_anchor, search, verify
from prenatal_rag.service.contracts import VerifyRequest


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
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )

    assert response.items
    assert response.coverage.facets == (request.question,)
    assert response.fingerprint
    for item in response.items:
        assert item.anchor_id.isdigit()
        assert item.source_id == "Guide-A"
        assert item.direct_support is True
        assert item.applicability == "Applicable"
        assert item.roles == ("guideline",)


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
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )
    second = search(
        request,
        store=store,
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )
    assert first.as_dict() == second.as_dict()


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
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )
    verdict = verify(
        VerifyRequest(answer="Unsupported [E99].", items=response.items, safety_required=False),
        store=store,
    )

    assert verdict.citations["status"] == "out_of_range"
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

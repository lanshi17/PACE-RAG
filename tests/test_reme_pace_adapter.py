from __future__ import annotations

import threading
from pathlib import Path

from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.service import SearchRequest
from prenatal_rag.service.http import PaceKbHttpService, serve
from reme_pace_adapter import ReMePlusPipeline, ReMePlusPipelineConfig, run_qa
from reme_pace_adapter.client import HttpPaceKbClient, InProcessPaceKbClient
from reme_pace_adapter.facets import fragments_from_reme_hits
from reme_pace_adapter.gate import verify_and_decide
from reme_pace_adapter.retrieval import PaceKbSearchBackend


def _client(tmp_path: Path) -> InProcessPaceKbClient:
    store = EvidenceStore(tmp_path / "store")
    store.ingest_document(
        "Guide-A",
        "## Page 1\n\nNuchal translucency should be measured in a midsagittal plane.\n\n"
        "For standardized NT screening the crown-rump length should be 45-84 mm.\n",
        family_id="Guide-A",
        page1_doi="10.0000/guide-a",
    )
    return InProcessPaceKbClient(
        store=store,
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )


def test_pace_kb_backend_produces_strict_anchor_hits(tmp_path: Path) -> None:
    client = _client(tmp_path)
    backend = PaceKbSearchBackend(client=client, conditions=QueryConditions())
    response = backend.search(query="What is the CRL range for NT screening?", limit=2)

    assert response.hits
    assert backend.source_manifest
    fragments = fragments_from_reme_hits(response.hits, backend.source_manifest)
    assert fragments
    assert all(fragment.source_id == "Guide-A" for fragment in fragments)
    assert all(fragment.metadata["anchor_id"] for fragment in fragments)


def test_in_process_client_and_gate_share_one_truth_store(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.search(
        SearchRequest(
            question="What is the CRL range for NT screening?",
            k=1,
            token_budget=2048,
            required_roles=frozenset({EvidenceRole.GUIDELINE}),
        )
    )
    item = response.items[0]
    decision = verify_and_decide(
        client,
        answer=f"The range is 45-84 mm [E{item.index}].",
        items=response.items,
        safety_required=False,
    )
    assert decision.published is True
    assert decision.verdict.citations["status"] == "mapped"


def test_reme_pipeline_preserves_pace_anchor_provenance(tmp_path: Path) -> None:
    backend = PaceKbSearchBackend(client=_client(tmp_path), conditions=QueryConditions())
    pipeline = ReMePlusPipeline(
        backend=backend,
        config=ReMePlusPipelineConfig(facet_search=True, search_limit=4, context_budget=4096),
    )
    result = pipeline.run("What is the CRL range for NT screening?")
    assert result.status in {"complete", "completed", "degraded"}
    assert result.native_fragments
    assert all(fragment.source_id == "Guide-A" for fragment in result.native_fragments)
    assert all(fragment.metadata.get("anchor_id") for fragment in result.native_fragments)


def test_run_qa_generates_then_verifies_through_pace(tmp_path: Path) -> None:
    client = _client(tmp_path)
    request = SearchRequest(
        question="What is the CRL range for NT screening?",
        k=1,
        token_budget=2048,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
    )

    def generate(system: str, user: str) -> str:
        assert "证据片段" in user
        assert system
        return "The validated CRL range is 45-84 mm [E1]."

    result = run_qa(client, request, generate=generate, safety_required=False)
    assert result.published is True
    assert result.decision.verdict.citations["status"] == "mapped"
    assert result.search.items


def test_http_adapter_roundtrip(tmp_path: Path) -> None:
    local = _client(tmp_path)
    service = PaceKbHttpService(store=local.store, source_roles=local.source_roles)
    server = serve(service, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    client = HttpPaceKbClient(f"http://127.0.0.1:{server.server_port}")
    try:
        request = SearchRequest(
            question="What is the CRL range for NT screening?",
            k=1,
            token_budget=2048,
            required_roles=frozenset({EvidenceRole.GUIDELINE}),
        )
        response = client.search(request)
        assert response.items
        item = response.items[0]
        decision = verify_and_decide(
            client,
            answer=f"The range is 45-84 mm [E{item.index}].",
            items=response.items,
            safety_required=False,
        )
        assert decision.published is True
        read_back = client.read(int(item.anchor_id))
        assert read_back.text == item.text
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()

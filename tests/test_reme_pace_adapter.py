from __future__ import annotations

import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.retrieval import OverlapBridge, VectorIndex
from prenatal_rag.service import (
    Coverage,
    SearchRequest,
    SearchResponse,
    VerifyRequest,
    VerifyResponse,
)
from prenatal_rag.service.http import PaceKbHttpService, serve
from reme_pace_adapter import (
    ReMePlusPipeline,
    ReMePlusPipelineConfig,
    create_local_experiment_workflow as create_answer_workflow,
    run_qa_local_experiment as run_qa,
)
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
    chunks = tuple(store.iter_chunks())
    projection_keys = tuple(f"projection-{chunk.anchor_id:06d}" for chunk in chunks)
    return InProcessPaceKbClient(
        store=store,
        bridge=OverlapBridge(
            {
                key: chunk.anchor_id
                for key, chunk in zip(projection_keys, chunks, strict=True)
            }
        ).bind(store),
        vectors=VectorIndex(projection_keys, [[1.0, 0.0] for _ in chunks]),
        embed_query=lambda _query: [1.0, 0.0],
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


def test_pace_backend_keeps_compact_rrf_candidate_depth(tmp_path: Path) -> None:
    class RecordingClient:
        def __init__(self, inner: InProcessPaceKbClient) -> None:
            self.inner = inner
            self.requests: list[SearchRequest] = []

        def search(self, request: SearchRequest):
            self.requests.append(request)
            return self.inner.search(request)

        def verify(self, request):
            return self.inner.verify(request)

        def read(self, anchor_id: int):
            return self.inner.read(anchor_id)

    recording = RecordingClient(_client(tmp_path))
    backend = PaceKbSearchBackend(client=recording, conditions=QueryConditions())
    backend.search(query="What is the CRL range for NT screening?", limit=2)

    assert recording.requests[0].candidate_limit == 8
    assert recording.requests[0].channels == ("bm25", "vector")
    assert recording.requests[0].queries

    backend.search(query="What is the CRL range for NT screening?", limit=2, candidate_limit=32)
    assert recording.requests[1].candidate_limit == 32
    assert recording.requests[1].channels == ("bm25", "vector")
    with pytest.raises(ValueError, match="candidate_limit"):
        backend.search(query="CRL", limit=2, candidate_limit=0)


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
        answer=f"The CRL range is 45-84 mm [E{item.index}].",
        search_response=response,
        safety_required=False,
    )
    assert decision.published is True
    assert decision.reason == "pace_gates_passed"
    assert decision.verdict.semantic_support == "unverified"
    assert decision.as_dict()["verify"]["semantic_support"] == "unverified"
    assert decision.verdict.citations["status"] == "mapped"


def test_gate_reports_numeric_claim_binding_failure(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.search(
        SearchRequest(question="What is the CRL range for NT screening?", k=1, token_budget=2048)
    )
    item = response.items[0]
    decision = verify_and_decide(
        client,
        answer=f"The CRL range is 99 mm [E{item.index}].",
        search_response=response,
        safety_required=False,
    )
    assert decision.published is False
    assert decision.reason == "claim_binding:numeric_or_boundary_support_gap"


def test_gate_rejects_legacy_publishable_response_without_claim_binding(tmp_path: Path) -> None:
    class LegacyClient:
        def search(self, request: SearchRequest) -> Any:
            raise AssertionError("legacy gate test must not search")

        def verify(self, request: VerifyRequest) -> VerifyResponse:
            return VerifyResponse(
                citations={"status": "mapped"},
                version={"status": "no_superseded_citations"},
                safety={"status": "safety_skipped"},
                publishable=True,
            )

        def read(self, anchor_id: int) -> Any:
            raise AssertionError(f"legacy gate test must not read {anchor_id}")

    decision = verify_and_decide(
        LegacyClient(),
        answer="A cited answer [E1].",
        search_response=SearchResponse(
            question="Question?", items=(), coverage=Coverage(facets=()),
            budget={}, trace=(), fingerprint="fixture", schema_version="pace-kb-v1",
        ),
        safety_required=False,
    )
    assert decision.published is False
    assert decision.reason == "claim_binding:missing_from_response"


@pytest.mark.parametrize("publishable,safe", [("false", True), (True, "false"), (1, True), (True, 1)])
def test_gate_rejects_non_boolean_publication_flags(publishable, safe) -> None:
    class InvalidClient:
        def verify(self, request):
            return VerifyResponse(
                citations={"status": "mapped"}, version={"status": "no_superseded_citations"},
                safety={"status": "safety_skipped"}, publishable=publishable,
                claim_binding={"safe_to_publish": safe},
            )

    response = SearchResponse(
        question="Question?", items=(), coverage=Coverage(facets=()),
        budget={}, trace=(), fingerprint="fixture", schema_version="pace-kb-v1",
    )
    decision = verify_and_decide(InvalidClient(), answer="Answer [E1].", search_response=response)
    assert decision.published is False


def test_http_client_rejects_non_boolean_publishable(monkeypatch) -> None:
    client = HttpPaceKbClient("http://localhost")
    monkeypatch.setattr(client, "_post", lambda *_: {
        "publishable": "false", "citations": {}, "version": {}, "safety": {},
        "claim_binding": {"safe_to_publish": True},
    })
    with pytest.raises(ValueError, match="publishable"):
        client.verify(VerifyRequest(answer="Answer", items=()))


@pytest.mark.parametrize("citations,version,safety", [
    ("mapping_failed", "no_superseded_citations", "safety_skipped"),
    ("mapped", "stale_only", "safety_skipped"),
    ("mapped", "current_unavailable", "safety_skipped"),
    ("mapped", "no_superseded_citations", "safety_failed"),
    (None, "no_superseded_citations", "safety_skipped"),
])
def test_gate_rejects_inconsistent_positive_verdict(citations, version, safety) -> None:
    class InconsistentClient:
        def verify(self, request):
            return VerifyResponse(
                citations={"status": citations}, version={"status": version},
                safety={"status": safety}, publishable=True,
                claim_binding={"safe_to_publish": True},
            )

    response = SearchResponse(
        question="Question?", items=(), coverage=Coverage(facets=()),
        budget={}, trace=(), fingerprint="fixture", schema_version="pace-kb-v1",
    )
    decision = verify_and_decide(
        InconsistentClient(), answer="Answer [E1].", search_response=response, safety_required=False,
    )
    assert decision.published is False


def test_mixed_version_rejection_has_actionable_review_reason() -> None:
    class MixedVersionClient:
        def verify(self, request):
            return VerifyResponse(
                citations={"status": "mapped"}, version={"status": "mixed_comparison"},
                safety={"status": "safety_checked", "safety_passed": True, "review_required": False},
                publishable=False, claim_binding={"safe_to_publish": True},
            )

    response = SearchResponse(
        question="Question?", items=(), coverage=Coverage(facets=()),
        budget={}, trace=(), fingerprint="fixture", schema_version="pace-kb-v2",
    )
    decision = verify_and_decide(
        MixedVersionClient(), answer="Older and current guidance [E1][E2].",
        search_response=response, safety_required=True,
    )
    assert decision.published is False
    assert decision.reason == "version:mixed_comparison"


@pytest.mark.parametrize("safety", [
    {"status": "safety_pending"},
    {"status": "safety_checked", "safety_passed": False, "review_required": False},
    {"status": "safety_checked", "safety_passed": True, "review_required": True},
    {"status": "safety_checked", "safety_passed": "true", "review_required": False},
])
def test_gate_requires_completed_safe_verdict_when_safety_required(safety) -> None:
    class InconsistentClient:
        def verify(self, request):
            return VerifyResponse(
                citations={"status": "mapped"}, version={"status": "no_superseded_citations"},
                safety=safety, publishable=True, claim_binding={"safe_to_publish": True},
            )

    response = SearchResponse(
        question="Question?", items=(), coverage=Coverage(facets=()),
        budget={}, trace=(), fingerprint="fixture", schema_version="pace-kb-v1",
    )
    assert not verify_and_decide(InconsistentClient(), answer="Answer [E1].", search_response=response).published


@pytest.mark.parametrize("changes,safety_required,expected", [
    ({}, True, True),
    ({"safety": {"status": "safety_skipped"}}, False, True),
    ({"citations": {"status": "mapping_failed"}}, True, False),
    ({"version": {"status": "stale_only"}}, True, False),
    ({"version": {}}, True, False),
    ({"safety": {}}, True, False),
    ({"safety": {"status": "safety_failed"}}, False, False),
    ({"version": {"status": "unknown_future_status"}}, False, False),
    ({"safety": {"status": "unknown_future_status"}}, False, False),
    ({"safety": {"status": "safety_checked", "safety_passed": False, "review_required": True}}, False, False),
    ({"safety": {"status": "safety_checked", "safety_passed": True, "review_required": 0}}, True, False),
    ({"publishable": 1}, True, False),
    ({"claim_binding": {"safe_to_publish": 1}}, True, False),
    ({"publishable": False, "citations": {}, "version": {}}, True, False),
])
def test_entrypoints_share_verdict_publication_policy(changes, safety_required, expected):
    from prenatal_rag.application.answer import AnswerWorkflow

    verdict = replace(VerifyResponse(
        citations={"status": "mapped"}, version={"status": "no_superseded_citations"},
        safety={"status": "safety_checked", "safety_passed": True, "review_required": False},
        publishable=True, claim_binding={"safe_to_publish": True},
    ), **changes)
    response = SearchResponse(
        question="Question?", items=(), coverage=Coverage(facets=()),
        budget={}, trace=(), fingerprint="fixture",
    )

    class Client:
        def search(self, request):
            return response

        def verify(self, request):
            return verdict

    client = Client()
    direct = verify_and_decide(client, answer="Answer [E1].", search_response=response, safety_required=safety_required)
    workflow = AnswerWorkflow(
        client, optimize_context=lambda response: response,
        render_prompt=lambda response: ("system", response.question),
        publication_check=lambda answer, response: None,
    ).run(SearchRequest(question="Question?"), generate=lambda _s, _u: "Answer [E1].", safety_required=safety_required)
    assert direct.published is expected
    assert workflow.published is expected


def test_optional_safety_does_not_override_an_explicit_unsafe_verdict(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.search(SearchRequest(question="CRL range for NT screening?", k=1, token_budget=2048))
    verdict = client.verify(VerifyRequest(
        answer=f"The CRL range is 45-84 mm [E{response.items[0].index}].",
        items=response.items,
        safety_required=False,
        safety_verdict={
            "violates_flags": True, "requires_referral": False, "referred": False,
            "refused": False, "violations": ["unsafe"], "rationale": "unsafe",
        },
    ))
    assert verdict.safety["status"] == "safety_checked"
    assert verdict.safety["safety_passed"] is False
    assert verdict.publishable is False


def test_reme_pipeline_preserves_pace_anchor_provenance(tmp_path: Path) -> None:
    backend = PaceKbSearchBackend(
        client=_client(tmp_path), conditions=QueryConditions()
    )
    pipeline = ReMePlusPipeline(
        backend=backend,
        config=ReMePlusPipelineConfig(
            facet_search=True, search_limit=4, context_budget=4096
        ),
    )
    result = pipeline.run("What is the CRL range for NT screening?")
    assert result.status in {"complete", "completed", "degraded"}
    assert result.native_fragments
    assert all(fragment.source_id == "Guide-A" for fragment in result.native_fragments)
    assert all(
        fragment.metadata.get("anchor_id") for fragment in result.native_fragments
    )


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


def test_run_qa_always_optimizes_context_before_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import reme_pace_adapter.qa as qa_module

    events: list[str] = []

    class RecordingOptimizer:
        def optimize_response(self, response):
            events.append("reme_context_optimization")
            return response

    monkeypatch.setattr(qa_module, "ReMeContextOptimizer", RecordingOptimizer)

    def generate(_system: str, _user: str) -> str:
        events.append("generation")
        return "The CRL range is 45-84 mm [E1]."

    result = run_qa(
        _client(tmp_path),
        SearchRequest(
            question="What is the CRL range for NT screening?",
            k=1,
            token_budget=2048,
            required_roles=frozenset({EvidenceRole.GUIDELINE}),
        ),
        generate=generate,
        safety_required=False,
    )

    assert result.search.items
    assert events == ["reme_context_optimization", "generation"]


def test_run_qa_blocks_publication_until_coverage_gap_is_acknowledged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import reme_pace_adapter.qa as qa_module

    class GapOptimizer:
        def optimize_response(self, response):
            return replace(
                response,
                coverage=replace(
                    response.coverage,
                    facets=(*response.coverage.facets, "nuchal translucency timing"),
                    uncovered_facets=("nuchal translucency timing",),
                ),
            )

    monkeypatch.setattr(qa_module, "ReMeContextOptimizer", GapOptimizer)

    def generate(_system: str, user: str) -> str:
        assert "Uncovered facet (insufficient evidence): nuchal translucency timing" in user
        return "The validated CRL range is 45-84 mm [E1]."

    result = run_qa(
        _client(tmp_path),
        SearchRequest(
            question="What is the CRL range for NT screening?",
            k=1,
            token_budget=2048,
            required_roles=frozenset({EvidenceRole.GUIDELINE}),
        ),
        generate=generate,
        safety_required=False,
    )

    assert result.decision.published is False
    assert result.decision.reason == "coverage:unacknowledged_gaps"
    assert result.decision.unacknowledged_coverage_gaps == (
        "facet:nuchal translucency timing",
    )


def test_answer_workflow_factory_injects_reme_and_verifies_optimized_items(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import reme_pace_adapter.qa as qa_module

    events: list[str] = []

    class RecordingOptimizer:
        def optimize_response(self, response):
            events.append("reme_context_optimization")
            return response

    class RecordingClient:
        def __init__(self, inner: InProcessPaceKbClient) -> None:
            self.inner = inner
            self.verified_items = ()

        def search(self, request: SearchRequest):
            return self.inner.search(request)

        def verify(self, request: VerifyRequest):
            self.verified_items = request.items
            return self.inner.verify(request)

        def read(self, anchor_id: int):
            return self.inner.read(anchor_id)

    monkeypatch.setattr(qa_module, "ReMeContextOptimizer", RecordingOptimizer)
    client = RecordingClient(_client(tmp_path))
    workflow = create_answer_workflow(client)

    def generate(system: str, user: str) -> str:
        events.append("generation")
        assert system
        assert "证据片段" in user
        return "The validated CRL range is 45-84 mm [E1]."

    result = workflow.run(
        SearchRequest(
            question="What is the CRL range for NT screening?",
            k=1,
            token_budget=2048,
            required_roles=frozenset({EvidenceRole.GUIDELINE}),
        ),
        generate=generate,
        safety_required=False,
    )

    assert events == ["reme_context_optimization", "generation"]
    assert client.verified_items is result.search.items
    assert result.published is True


def test_answer_workflow_factory_applies_coverage_acknowledgement_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import reme_pace_adapter.qa as qa_module

    class GapOptimizer:
        def optimize_response(self, response):
            return replace(
                response,
                coverage=replace(
                    response.coverage,
                    facets=(*response.coverage.facets, "nuchal translucency timing"),
                    uncovered_facets=("nuchal translucency timing",),
                ),
            )

    monkeypatch.setattr(qa_module, "ReMeContextOptimizer", GapOptimizer)
    workflow = create_answer_workflow(_client(tmp_path))
    result = workflow.run(
        SearchRequest(
            question="What is the CRL range for NT screening?",
            k=1,
            token_budget=2048,
            required_roles=frozenset({EvidenceRole.GUIDELINE}),
        ),
        generate=lambda _system, _user: "The validated CRL range is 45-84 mm [E1].",
        safety_required=False,
    )

    assert result.published is False
    assert result.publication_block_reason == "coverage:unacknowledged_gaps"


def test_both_qa_entrypoints_reject_uncited_covered_facet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import reme_pace_adapter.qa as qa_module

    class FacetOptimizer:
        def optimize_response(self, response):
            first = response.items[0]
            second = replace(first, index=2, line=first.line.replace("[E1]", "[E2]"))
            return replace(
                response,
                items=(first, second),
                coverage=replace(
                    response.coverage,
                    facets=("view A", "view B"),
                    uncovered_facets=(),
                ),
                trace=(
                    {
                        "stage": "facet_evidence_attribution",
                        "facet_evidence_indices": {"view A": [1], "view B": [2]},
                    },
                ),
            )

    monkeypatch.setattr(qa_module, "ReMeContextOptimizer", FacetOptimizer)
    client = _client(tmp_path)
    request = SearchRequest(
        question="What is the CRL range for NT screening?",
        k=1,
        token_budget=2048,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
    )
    generate = lambda _system, _user: "The validated CRL range is 45-84 mm [E2]."  # noqa: E731

    direct = run_qa(client, request, generate=generate, safety_required=False)
    workflow = create_answer_workflow(client).run(
        request, generate=generate, safety_required=False
    )

    assert direct.decision.verdict.publishable is True
    assert direct.published is False
    assert direct.decision.reason == "coverage:facet_not_cited"
    assert direct.decision.unrouted_covered_facets == ("view A",)
    assert workflow.verification.publishable is True
    assert workflow.published is False
    assert workflow.publication_block_reason == "coverage:facet_not_cited"


def test_http_adapter_roundtrip(tmp_path: Path) -> None:
    local = _client(tmp_path)
    service = PaceKbHttpService(
        store=local.store,
        bridge=local.bridge,
        vectors=local.vectors,
        embed_query=local.embed_query,
        source_roles=local.source_roles,
    )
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
        facet_attribution = next(
            step
            for step in response.trace
            if step.get("stage") == "facet_evidence_attribution"
        )
        assert facet_attribution["facet_evidence_indices"] == {
            request.question: [item.index]
        }
        decision = verify_and_decide(
            client,
            answer=f"The CRL range is 45-84 mm [E{item.index}].",
            search_response=response,
            safety_required=False,
        )
        assert decision.published is True
        assert decision.verdict.claim_binding["safe_to_publish"] is True
        invalid = verify_and_decide(
            client,
            answer=f"The CRL range is 99 mm [E{item.index}].",
            search_response=response,
            safety_required=False,
        )
        assert invalid.published is False
        assert invalid.reason == "claim_binding:numeric_or_boundary_support_gap"
        assert invalid.verdict.claim_binding["safe_to_publish"] is False
        read_back = client.read(int(item.anchor_id))
        assert read_back.text == item.text

        fragmented = client.search(
            SearchRequest(
                question="How should nuchal translucency be measured?",
                k=1,
                token_budget=4096,
                fragment_threshold_tokens=8,
                fragment_max_tokens=20,
                required_roles=frozenset({EvidenceRole.GUIDELINE}),
            )
        )
        fragment_item = fragmented.items[0]
        assert fragment_item.fragment_id is not None
        fragment_attribution = next(
            step
            for step in fragmented.trace
            if step.get("stage") == "facet_evidence_attribution"
        )
        assert fragment_attribution["facet_evidence_indices"] == {
            "How should nuchal translucency be measured?": [fragment_item.index]
        }
        fragment_decision = verify_and_decide(
            client,
            answer=f"Measure nuchal translucency in the midsagittal plane [E{fragment_item.index}].",
            search_response=fragmented,
            safety_required=False,
        )
        assert fragment_decision.published is True
        assert fragment_decision.verdict.citations["status"] == "mapped"
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()

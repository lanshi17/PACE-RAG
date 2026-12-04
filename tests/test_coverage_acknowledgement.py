from types import SimpleNamespace

from prenatal_rag.service.contracts import Coverage, SearchResponse, VerifyResponse
from reme_pace_adapter.gate import (
    coverage_publication_block_reason,
    unacknowledged_coverage_gaps,
    verify_and_decide,
)
from reme_pace_adapter.prompt import generation_messages


def test_each_coverage_gap_requires_its_own_explicit_acknowledgement() -> None:
    coverage = Coverage(
        facets=("nuchal translucency",),
        uncovered_facets=("nuchal translucency",),
        missing_roles=("guideline",),
        comparison_missing=("guideline-a/revised",),
    )
    answer = "\n".join(
        (
            "Evidence gap (facet): nuchal translucency",
            "Missing evidence role: guideline",
            "Missing comparison side: guideline-a/revised",
        )
    )

    assert unacknowledged_coverage_gaps(answer, coverage) == ()


def test_missing_gap_acknowledgement_is_returned_in_stable_order() -> None:
    coverage = Coverage(
        facets=("first facet", "second facet"),
        uncovered_facets=("first facet", "second facet"),
        missing_roles=("guideline",),
    )

    missing = unacknowledged_coverage_gaps(
        "当前证据不足（未覆盖分面）：first facet", coverage
    )

    assert missing == (
        "facet:second facet",
        "role:guideline",
    )


def test_facet_text_without_the_required_gap_marker_is_not_acknowledgement() -> None:
    coverage = Coverage(
        facets=("CRL range",),
        uncovered_facets=("CRL range",),
    )

    assert unacknowledged_coverage_gaps("The CRL range is 45–84 mm.", coverage) == (
        "facet:CRL range",
    )


def test_missing_coverage_metadata_fails_closed() -> None:
    assert unacknowledged_coverage_gaps("A cited answer [E1].", None) == (
        "coverage:missing_metadata",
    )


def test_publication_gate_rejects_unacknowledged_gaps_after_safe_verification() -> None:
    class SafeClient:
        def verify(self, _request):
            return VerifyResponse(
                citations={"status": "mapped"},
                version={"status": "no_superseded_citations"},
                safety={"status": "safety_skipped"},
                publishable=True,
                claim_binding={"safe_to_publish": True},
            )

    decision = verify_and_decide(
        SafeClient(),
        answer="A supported answer [E1].",
        search_response=SearchResponse(
            question="Question?",
            items=(),
            coverage=Coverage(
                facets=("uncovered facet",),
                uncovered_facets=("uncovered facet",),
            ),
            budget={},
            trace=(),
            fingerprint="fixture",
        ),
        safety_required=False,
    )

    assert decision.published is False
    assert decision.reason == "coverage:unacknowledged_gaps"
    assert decision.unacknowledged_coverage_gaps == ("facet:uncovered facet",)


def test_publication_gate_allows_a_safe_answer_with_exact_gap_lines() -> None:
    class SafeClient:
        def verify(self, _request):
            return VerifyResponse(
                citations={"status": "mapped"},
                version={"status": "no_superseded_citations"},
                safety={"status": "safety_skipped"},
                publishable=True,
                claim_binding={"safe_to_publish": True},
            )

    coverage = Coverage(
        facets=("uncovered facet",),
        uncovered_facets=("uncovered facet",),
    )
    decision = verify_and_decide(
        SafeClient(),
        answer=(
            "A supported answer [E1].\n"
            "当前证据不足（未覆盖分面）：uncovered facet"
        ),
        search_response=SearchResponse(
            question="Question?",
            items=(),
            coverage=coverage,
            budget={},
            trace=(
                {
                    "stage": "facet_evidence_attribution",
                    "facet_evidence_indices": {"uncovered facet": []},
                },
            ),
            fingerprint="fixture",
            schema_version="pace-kb-v2",
        ),
        safety_required=False,
    )

    assert decision.published is True
    assert decision.reason == "pace_gates_passed"


def test_publication_gate_blocks_unverified_comparison_relations_even_with_both_sides() -> None:
    class SafeClient:
        def verify(self, _request):
            return VerifyResponse(
                citations={"status": "mapped"},
                version={"status": "no_superseded_citations"},
                safety={"status": "safety_skipped"},
                publishable=True,
                claim_binding={"safe_to_publish": True},
            )

    decision = verify_and_decide(
        SafeClient(),
        answer="Both passages are cited [E1][E2].",
        search_response=SearchResponse(
            question="Compare two guidelines.",
            items=(),
            coverage=Coverage(
                facets=("comparison",),
                incomplete_reasons=("comparison_relations_unverified",),
            ),
            budget={}, trace=(), fingerprint="fixture", schema_version="pace-kb-v1",
        ),
        safety_required=False,
    )

    assert decision.published is False
    assert decision.reason == "coverage:comparison_incomplete"


def test_publication_gate_requires_a_search_response() -> None:
    class SafeClient:
        def verify(self, _request):
            return VerifyResponse(
                citations={"status": "mapped"},
                version={"status": "no_superseded_citations"},
                safety={"status": "safety_skipped"},
                publishable=True,
                claim_binding={"safe_to_publish": True},
            )

    import pytest

    with pytest.raises(TypeError, match="search_response"):
        verify_and_decide(
            SafeClient(), answer="A supported answer [E1].", safety_required=False
        )


def test_generation_prompt_emits_the_exact_acknowledgement_contract() -> None:
    coverage = Coverage(
        facets=("fetal heart view",),
        uncovered_facets=("fetal heart view",),
        missing_roles=("guideline",),
        comparison_missing=("source-a/revised",),
    )
    response = SearchResponse(
        question="Compare the available views.",
        items=(),
        coverage=coverage,
        budget={},
        trace=(),
        fingerprint="fixture",
    )

    _system, user = generation_messages(response)

    assert "当前证据不足（未覆盖分面）：fetal heart view" in user
    assert "Uncovered facet (insufficient evidence): fetal heart view" in user
    assert "缺少证据角色：guideline" in user
    assert "Missing evidence role: guideline" in user
    assert "缺少比较方：source-a/revised" in user
    assert "Missing comparison side: source-a/revised" in user


def test_covered_facets_require_a_citation_to_attributed_evidence() -> None:
    items = (
        SimpleNamespace(index=1, line="[E1] Left ventricular evidence"),
        SimpleNamespace(index=2, line="[E2] Right atrial evidence"),
    )
    response = SearchResponse(
        question="Compare views A and B.",
        items=items,
        coverage=Coverage(facets=("left ventricular anatomy", "right atrial anatomy")),
        budget={},
        trace=(
            {
                "stage": "facet_evidence_attribution",
                "facet_evidence_indices": {
                    "left ventricular anatomy": [1],
                    "right atrial anatomy": [2],
                },
            },
        ),
        fingerprint="two-facets",
        schema_version="pace-kb-v2",
    )

    reason = coverage_publication_block_reason(
        "Right atrial anatomy is described here [E2].", response
    )

    assert reason == "coverage:facet_not_cited"
    assert coverage_publication_block_reason(
        "Left ventricular anatomy is described [E1].\n"
        "Right atrial anatomy is described [E2].",
        response,
    ) is None
    assert coverage_publication_block_reason(
        "Right atrial anatomy is described [E1].\n"
        "Left ventricular anatomy is described [E2].",
        response,
    ) == "coverage:facet_line_not_routed"
    _system, prompt = generation_messages(response)
    assert "left ventricular anatomy: [E1]" in prompt
    assert "right atrial anatomy: [E2]" in prompt
    assert "仅供路由，不代表语义支持" in prompt
    assert coverage_publication_block_reason(
        "当前证据不足（未覆盖分面）：left ventricular anatomy\n"
        "Right atrial anatomy is described [E2].",
        response,
    ) is None


def test_facet_attribution_may_include_items_removed_by_reme() -> None:
    response = SearchResponse(
        question="Question?",
        items=(SimpleNamespace(index=1),),
        coverage=Coverage(facets=("facet",)),
        budget={},
        trace=(
            {
                "stage": "facet_evidence_attribution",
                "facet_evidence_indices": {"facet": [1, 2]},
            },
        ),
        fingerprint="after-reme",
        schema_version="pace-kb-v2",
    )

    assert coverage_publication_block_reason("The facet is supported [E1].", response) is None
    assert coverage_publication_block_reason("Answer [E2].", response) == (
        "coverage:facet_not_cited"
    )


def test_facet_line_routing_handles_case_stopwords_and_slash_facets() -> None:
    response = SearchResponse(
        question="What is the NT range?",
        items=(SimpleNamespace(index=1),),
        coverage=Coverage(facets=("The NT range",)),
        budget={},
        trace=(
            {
                "stage": "facet_evidence_attribution",
                "facet_evidence_indices": {"The NT range": [1]},
            },
        ),
        fingerprint="case-stopwords",
        schema_version="pace-kb-v2",
    )

    assert coverage_publication_block_reason("The range is 45-84 mm [E1].", response) == (
        "coverage:facet_line_not_routed"
    )
    assert coverage_publication_block_reason("The NT range is 45-84 mm [E1].", response) is None

    slash_response = SearchResponse(
        question="Compare views A/B.",
        items=(SimpleNamespace(index=1),),
        coverage=Coverage(facets=("A/B",)),
        budget={},
        trace=(
            {
                "stage": "facet_evidence_attribution",
                "facet_evidence_indices": {"A/B": [1]},
            },
        ),
        fingerprint="slash-facet",
        schema_version="pace-kb-v2",
    )
    assert coverage_publication_block_reason("A is measured [E1].", slash_response) == (
        "coverage:facet_line_not_routed"
    )
    assert coverage_publication_block_reason("A/B is measured [E1].", slash_response) is None


def test_v2_fails_closed_when_facet_attribution_is_missing_or_invalid() -> None:
    response = SearchResponse(
        question="Question?",
        items=(SimpleNamespace(index=1),),
        coverage=Coverage(facets=("facet",)),
        budget={},
        trace=(),
        fingerprint="missing-map",
        schema_version="pace-kb-v2",
    )
    assert coverage_publication_block_reason("Answer [E1].", response) == (
        "coverage:facet_attribution_missing"
    )

    invalid = SearchResponse(
        question="Question?",
        items=(SimpleNamespace(index=1),),
        coverage=Coverage(facets=("facet",)),
        budget={},
        trace=(
            {
                "stage": "facet_evidence_attribution",
                "facet_evidence_indices": {"facet": [2]},
            },
        ),
        fingerprint="invalid-map",
        schema_version="pace-kb-v2",
    )
    assert coverage_publication_block_reason("Answer [E1].", invalid) == (
        "coverage:facet_attribution_invalid"
    )

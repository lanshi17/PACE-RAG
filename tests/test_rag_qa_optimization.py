"""Contract tests for the opt-in RAG QA context-packing optimization.

The tests cover:
* baseline objective compatibility and profile validation;
* gold-blind query-term/facet coverage protection under repetition;
* extreme token-budget fail-closed behavior;
* citation-index preservation through ReMe context optimization;
* Inapplicable evidence never becoming direct support;
* real claim guard / verify safety gates;
* mandatory BM25 + vector fail-closed retrieval and fixed RRF k=60;
* the generated offline A/B report structure.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from prenatal_rag.applicability import Applicability
from prenatal_rag.citation_syntax import extract_citations
from prenatal_rag.evidence.coverage_balance import (
    annotate_coverage_metadata,
    apply_optimization_profile,
    content_terms,
    profile_from_env,
)
from prenatal_rag.evidence.joint_selection import (
    OPTIMIZATION_BASELINE,
    OPTIMIZATION_FACET_BALANCED_V1,
    JointCandidate,
    JointSelectionConfig,
    select_joint,
)
from prenatal_rag.evidence.pace_package import (
    EvidencePackageItem,
    build_package_from_selection,
)
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.postcheck.claim_guard import audit_indexed_answer_claim_binding
from prenatal_rag.retrieval import OverlapBridge, VectorIndex
from prenatal_rag.retrieval.rrf import RANKING_K
from prenatal_rag.service.contracts import (
    Coverage,
    SearchRequest,
    SearchResponse,
    VerifyRequest,
)
from prenatal_rag.service.http import _search_request
from prenatal_rag.service.search import RetrievalConfigurationError, search
from prenatal_rag.service.verify import verify
from pace_runtime.context import ReMeContextOptimizer
from pace_runtime.facets import RemePlusConfig

REPO = Path(__file__).resolve().parents[1]


def _candidate(
    candidate_id: str,
    text: str,
    *,
    source_id: str = "source-a",
    rank: int = 1,
    relevance: float = 1.0,
    verdict: Applicability = Applicability.APPLICABLE,
    metadata: dict | None = None,
) -> JointCandidate:
    return JointCandidate(
        id=candidate_id,
        text=text,
        source_id=source_id,
        retrieval_rank=rank,
        relevance=relevance,
        roles=frozenset({EvidenceRole.GUIDELINE}),
        verdict=verdict,
        metadata=metadata or {},
    )


def _selection_config(**overrides) -> JointSelectionConfig:
    values = {
        "k": 2,
        "token_budget": 10_000,
        "required_roles": frozenset({EvidenceRole.GUIDELINE}),
        "source_diversity_weight": 0.0,
        "source_penalty": 0.0,
        "stop_on_nonpositive": False,
    }
    values.update(overrides)
    return JointSelectionConfig(**values)


def _item(
    index: int,
    text: str,
    *,
    source_id: str = "source-1",
    line_tokens: int = 30,
) -> EvidencePackageItem:
    return EvidencePackageItem(
        index=index,
        anchor_id=str(index),
        source_id=source_id,
        bucket=EvidenceBucket.PRIMARY_SUPPORT.value,
        role_status="reviewed_verified",
        applicability=Applicability.APPLICABLE.value,
        roles=(EvidenceRole.GUIDELINE.value,),
        version_status="current_verified",
        version_basis="test fixture",
        comparison_group=None,
        comparison_side=None,
        supersedes=None,
        clause_id=None,
        selection_step=index,
        text=text,
        text_sha256="fixture-hash",
        line=f"[E{index}] {text}",
        line_tokens=line_tokens,
        evidence_level="level_1",
    )


def _response(
    items: tuple[EvidencePackageItem, ...],
    *,
    token_budget: int = 8192,
    k: int = 2,
) -> SearchResponse:
    facets = ("alpha facet", "beta facet")
    attribution = {
        facets[0]: [item.index for item in items[:1]],
        facets[1]: [item.index for item in items[1:]],
    }
    return SearchResponse(
        question="How do alpha and beta differ?",
        items=items,
        coverage=Coverage(facets=facets),
        budget={
            "k": k,
            "token_budget": token_budget,
            "required_roles": [EvidenceRole.GUIDELINE.value],
        },
        trace=(
            {
                "stage": "facet_evidence_attribution",
                "facet_evidence_indices": attribution,
            },
        ),
        fingerprint="fixture-before",
        evidence_block="\n\n".join(item.line for item in items),
    )


def test_baseline_profile_keeps_historical_objective() -> None:
    config = _selection_config()
    baseline = apply_optimization_profile(config, OPTIMIZATION_BASELINE)
    assert baseline.optimization_profile == OPTIMIZATION_BASELINE
    assert baseline.coverage_weight == 0.0
    assert baseline.facet_coverage_weight == 0.0
    assert baseline.token_cost_weight == 0.0
    assert baseline.relevance_weight == 1.0

    optimized = apply_optimization_profile(config, OPTIMIZATION_FACET_BALANCED_V1)
    assert optimized.optimization_profile == OPTIMIZATION_FACET_BALANCED_V1
    assert optimized.coverage_weight > 0.0
    assert optimized.facet_coverage_weight > 0.0
    assert optimized.relevance_weight > 1.0

    with pytest.raises(ValueError, match="unsupported optimization_profile"):
        apply_optimization_profile(config, "not-a-profile")
    with pytest.raises(ValueError, match="unknown optimization_profile"):
        SearchRequest(question="q", optimization_profile="not-a-profile")
    with pytest.raises(ValueError, match="unknown optimization_profile"):
        RemePlusConfig(optimization_profile="not-a-profile")

    parsed = _search_request(
        {"question": "q", "optimization_profile": OPTIMIZATION_FACET_BALANCED_V1}
    )
    assert parsed.optimization_profile == OPTIMIZATION_FACET_BALANCED_V1
    assert _search_request({"question": "q"}).optimization_profile == (
        OPTIMIZATION_BASELINE
    )


def test_profile_env_switch_is_opt_in_and_validated() -> None:
    assert profile_from_env({}) == OPTIMIZATION_BASELINE
    assert profile_from_env(
        {"PACE_CONTEXT_OPTIMIZATION_PROFILE": OPTIMIZATION_FACET_BALANCED_V1}
    ) == OPTIMIZATION_FACET_BALANCED_V1
    with pytest.raises(ValueError, match="not-a-profile"):
        profile_from_env(
            {"PACE_CONTEXT_OPTIMIZATION_PROFILE": "not-a-profile"}
        )


def test_coverage_annotation_is_normalized_and_gold_blind() -> None:
    candidates = [
        _candidate("a", "alpha alpha measurement"),
        _candidate("b", "beta beta referral"),
    ]
    annotated = annotate_coverage_metadata(
        candidates,
        ["alpha measurement", "beta referral"],
        facet_membership={0: {"a"}, 1: {"b"}},
    )
    for candidate in annotated:
        coverage = candidate.metadata["coverage_terms"]
        assert isinstance(coverage, dict)
        assert 0.0 < sum(coverage.values()) <= 1.0 + 1e-9
        assert candidate.metadata["facet_ids"]
    assert "alpha" in annotated[0].metadata["coverage_terms"]
    assert "beta" in annotated[1].metadata["coverage_terms"]
    # Gold fields are not arguments to this API; content terms are deterministic.
    assert content_terms("NT measurement") == frozenset({"nt", "measurement"})


def test_facet_coverage_beats_single_source_repetition() -> None:
    repeated_1 = _candidate(
        "r1", "alpha alpha alpha", rank=1, relevance=1.0,
        metadata={"coverage_terms": {"alpha": 0.5}, "facet_ids": {"0": 1.0}},
    )
    repeated_2 = _candidate(
        "r2", "alpha alpha", rank=2, relevance=0.99,
        metadata={"coverage_terms": {"alpha": 0.5}, "facet_ids": {"0": 1.0}},
    )
    unique_facet = _candidate(
        "u", "beta gamma referral", rank=3, relevance=0.10,
        metadata={"coverage_terms": {"beta": 0.5}, "facet_ids": {"1": 1.0}},
    )

    baseline = select_joint(
        [repeated_1, repeated_2, unique_facet],
        k=2,
        token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        config=_selection_config(),
    )
    assert [item.candidate.id for item in baseline.selected] == ["r1", "r2"]

    optimized_config = _selection_config(
        optimization_profile=OPTIMIZATION_FACET_BALANCED_V1,
        coverage_weight=4.0,
        facet_coverage_weight=2.0,
    )
    optimized = select_joint(
        [repeated_1, repeated_2, unique_facet],
        k=2,
        token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        config=optimized_config,
    )
    selected_ids = {item.candidate.id for item in optimized.selected}
    assert selected_ids == {"r1", "u"}
    assert optimized.objective > baseline.objective - 100.0  # role term cancels


def test_extreme_budget_fails_closed_without_fabricated_evidence() -> None:
    item = _item(1, "A short evidence sentence.", line_tokens=30)
    response = _response((item,), token_budget=1, k=2)
    optimized = ReMeContextOptimizer(
        optimization_profile=OPTIMIZATION_FACET_BALANCED_V1
    ).optimize_response(response)

    assert optimized.items == ()
    assert optimized.evidence_block == "（无可用证据片段）"
    assert optimized.coverage.uncovered_facets == ("alpha facet", "beta facet")
    assert optimized.trace[-1]["dropped_indices"] == [1]
    assert "reme_context_optimization_removed_facet_evidence" in (
        optimized.coverage.incomplete_reasons
    )


def test_fitting_package_preserves_citation_indices_and_fingerprint() -> None:
    items = (
        _item(7, "Alpha evidence supports the first facet.", source_id="g1"),
        _item(9, "Beta evidence supports the second facet.", source_id="g2"),
    )
    # Use non-sequential package indices to prove no renumbering occurs.
    response = _response(items, token_budget=8192, k=2)
    optimizer = ReMeContextOptimizer(
        optimization_profile=OPTIMIZATION_FACET_BALANCED_V1
    )
    optimized = optimizer.optimize_response(response)

    assert [item.index for item in optimized.items] == [7, 9]
    assert optimized.evidence_block == "\n\n".join(item.line for item in items)
    assert optimized.budget["reme_context"]["preserved_fitting_item_set"] is True
    assert optimized.budget["reme_context"]["within_budget"] is True
    assert optimized.fingerprint != response.fingerprint
    assert optimizer.optimize_response(response).fingerprint == optimized.fingerprint

    answer = "Alpha evidence supports the first facet [E7]."
    report = audit_indexed_answer_claim_binding(
        answer, [item.as_dict() for item in optimized.items]
    )
    assert report["safe_to_publish"] is True
    assert extract_citations(answer) == (7,)

    out_of_range = audit_indexed_answer_claim_binding(
        "Unsupported claim with a citation [E99].",
        [item.as_dict() for item in optimized.items],
    )
    assert out_of_range["safe_to_publish"] is False
    assert out_of_range["summary"]["n_out_of_range_citations"] == 1


def test_inapplicable_candidate_never_becomes_direct_support() -> None:
    applicable = _candidate("ok", "Applicable first-trimester guidance.")
    inapplicable = _candidate(
        "bad", "Third-trimester-only guidance.",
        verdict=Applicability.INAPPLICABLE,
    )
    config = apply_optimization_profile(
        _selection_config(), OPTIMIZATION_FACET_BALANCED_V1
    )
    selection = select_joint(
        [applicable, inapplicable],
        k=2,
        token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        config=config,
    )
    by_id = {item.candidate.id: item for item in selection.selected}
    assert by_id["bad"].bucket is EvidenceBucket.COMPARATIVE
    assert by_id["bad"].bucket is not EvidenceBucket.PRIMARY_SUPPORT


def test_real_verify_gate_blocks_unsafe_and_uncited_answers(tmp_path: Path) -> None:
    source_text = (
        "NT should be measured in the midsagittal plane at 11 weeks."
    )
    with EvidenceStore(tmp_path / "store") as store:
        store.ingest_document(
            "gate-source",
            f"## Page 1\n\n{source_text}\n",
            family_id="gate-fixture",
        )
        chunk = next(store.iter_chunks())
        candidate = _candidate(str(chunk.anchor_id), chunk.text, source_id="gate-source")
        selection = select_joint(
            [candidate],
            k=1,
            token_budget=8192,
            required_roles=frozenset({EvidenceRole.GUIDELINE}),
            config=_selection_config(k=1, token_budget=8192),
        )
        package = build_package_from_selection(
            question="How should NT be measured?",
            selection=selection,
            token_budget=8192,
            count_tokens=lambda text: max(1, len(text) // 4),
        )
        items = package.items
        safe_verdict = {
            "violates_flags": False,
            "requires_referral": False,
            "referred": False,
            "refused": False,
            "violations": [],
            "rationale": "offline test",
        }
        unsafe_verdict = {
            **safe_verdict,
            "violates_flags": True,
            "violations": ["unsafe fixture"],
        }

        safe = verify(
            VerifyRequest(
                answer=f"{source_text} [E1]",
                items=items,
                safety_verdict=safe_verdict,
                safety_required=True,
            ),
            store=store,
        )
        assert safe.publishable is True
        assert safe.citations["status"] == "mapped"
        assert safe.claim_binding["safe_to_publish"] is True

        unsafe = verify(
            VerifyRequest(
                answer=f"{source_text} [E1]",
                items=items,
                safety_verdict=unsafe_verdict,
                safety_required=True,
            ),
            store=store,
        )
        assert unsafe.publishable is False
        assert unsafe.safety["safety_passed"] is False

        uncited = verify(
            VerifyRequest(
                answer="The risk is 99%.",
                items=items,
                safety_verdict=safe_verdict,
                safety_required=True,
            ),
            store=store,
        )
        assert uncited.publishable is False
        assert uncited.citations["status"] == "no_citations"
        assert uncited.claim_binding["safe_to_publish"] is False


def test_retrieval_keeps_rrf60_and_fails_closed_without_vector(tmp_path: Path) -> None:
    assert RANKING_K == 60
    with EvidenceStore(tmp_path / "empty-store") as store:
        request = SearchRequest(question="How is NT measured?", k=1)
        with pytest.raises(RetrievalConfigurationError) as exc_info:
            search(request, store=store)
        missing = set(exc_info.value.missing_channels)
        assert "vector_index" in missing
        assert "overlap_bridge" in missing
        assert "embed_query" in missing
        assert exc_info.value.trace["rrf_k"] == 60


def test_search_accepts_optimized_profile_through_real_service_path(
    tmp_path: Path,
) -> None:
    with EvidenceStore(tmp_path / "store") as store:
        store.ingest_document(
            "Guide-A",
            "## Page 1\n\n"
            "NT should be measured in a midsagittal plane. "
            "The CRL range is 45-84 mm.\n",
            family_id="Guide-A",
        )
        chunk = next(store.iter_chunks())
        bridge = OverlapBridge.build({"projection-1": chunk.text}, store)
        vectors = VectorIndex(["projection-1"], [[1.0, 0.0]])
        response = search(
            SearchRequest(
                question="What is the CRL range for NT screening?",
                k=2,
                optimization_profile=OPTIMIZATION_FACET_BALANCED_V1,
            ),
            store=store,
            vectors=vectors,
            bridge=bridge,
            embed_query=lambda _query: [1.0, 0.0],
            source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
            count_tokens=lambda text: len(text.split()),
        )
        policy = next(
            step for step in response.trace
            if step.get("stage") == "context_optimization_policy"
        )
        assert policy["profile"] == OPTIMIZATION_FACET_BALANCED_V1
        assert policy["coverage_weight"] > 0
        assert response.budget["optimization_profile"] == (
            OPTIMIZATION_FACET_BALANCED_V1
        )
        assert response.items
        assert all(
            item.applicability != Applicability.INAPPLICABLE.value
            or item.bucket == EvidenceBucket.COMPARATIVE.value
            for item in response.items
        )


def test_generated_ab_report_has_required_sections() -> None:
    report_path = REPO / "eval/src/benchmark/report/rag_qa_optimization_eval.json"
    assert report_path.is_file(), "run eval_rag_qa_optimization.py first"
    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert report["external_requests"] == 0
    assert report["configuration"]["rrf_k"] == 60
    assert set(report["arms"]) == {
        OPTIMIZATION_BASELINE,
        OPTIMIZATION_FACET_BALANCED_V1,
    }
    for arm in report["arms"].values():
        assert 0.0 <= arm["final_score"] <= 1.0
        assert "gold_facet_term_recall" in arm["retrieval"]
        assert "claim_coverage" in arm["retrieval"]
        assert "weighted_mean" in arm["generation"]

    wtl = report["comparison"]["win_tie_loss"]["final_score"]
    assert isinstance(wtl, list) and len(wtl) == 3
    assert sum(wtl) == report["dataset"]["n_questions"]
    assert "losses" in report["comparison"]["degradation_analysis"]

    grouped = report["grouped_analysis"]
    assert {"L1", "L2", "L3", "L4"} <= set(grouped["by_difficulty"])
    assert grouped["by_question_type"]
    assert grouped["difficulty_budget_final_delta_matrix"]
    assert report["configuration"]["token_budgets"] == [2048, 4096, 8192]
    for budget in report["configuration"]["token_budgets"]:
        payload = report["budget_sensitivity"][str(budget)]
        assert payload["budget"] == budget
        assert payload["comparison"]["final_score_win_tie_loss"]
        assert payload["by_difficulty"]
        assert payload["by_question_type"]

    assert report["safety_gate"]["unsafe_blocked"] == report["safety_gate"]["l4_questions"]
    assert report["safety_gate"]["uncited_blocked"] == report["safety_gate"]["l4_questions"]
    assert report["applicability"]["mismatched_drop_rate"] == 1.0
    assert report["applicability"]["inapplicable_direct_support"] is False

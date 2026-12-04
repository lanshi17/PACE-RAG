from __future__ import annotations

import pytest

from prenatal_rag.applicability import Applicability
from reme_pace_adapter.facets import (
    RemePlusConfig,
    RemePlusFragment,
    build_answer_contract,
    decompose_question,
    fragments_from_reme_hits,
    plan_search_facets,
    rerank_reme_context,
    select_reme_plus,
)
from prenatal_rag.evidence.selection import EvidenceRole


def _fragments() -> list[RemePlusFragment]:
    return [
        RemePlusFragment(
            id="a:0",
            source_id="guideline-a",
            text="The minimum examination includes the fetal head and brain.",
            retrieval_rank=1,
            roles=frozenset({EvidenceRole.GUIDELINE}),
            verdict=Applicability.APPLICABLE,
        ),
        RemePlusFragment(
            id="b:0",
            source_id="guideline-b",
            text="In clinical practice, follow local regulatory requirements.",
            retrieval_rank=2,
            roles=frozenset({EvidenceRole.GUIDELINE}),
            verdict=Applicability.APPLICABLE,
        ),
        RemePlusFragment(
            id="c:0",
            source_id="guideline-c",
            text="A cardiac screening view is described in the guideline.",
            retrieval_rank=3,
            roles=frozenset({EvidenceRole.GUIDELINE}),
            verdict=Applicability.APPLICABLE,
        ),
    ]


def test_reme_plus_decomposes_facets_and_keeps_whole_question():
    facets = decompose_question("What is the minimum examination, and how should it be applied in practice?")
    assert facets[0].startswith("What is the minimum")
    assert len(facets) == 3


def test_reme_plus_does_not_duplicate_a_single_question_without_clauses() -> None:
    facets = decompose_question("How should increased nuchal translucency be interpreted?")

    assert facets == ("How should increased nuchal translucency be interpreted?",)


def test_generic_action_probe_is_retrieval_only_and_excludes_interpretation_queries() -> None:
    action_question = "If the mid-trimester scan cannot be completed, when should reassessment or referral occur?"
    action_facets = plan_search_facets(action_question)
    assert action_facets[0] == action_question
    assert any("follow-up" in facet and "referral" in facet for facet in action_facets[1:])
    assert decompose_question(action_question) == (action_question,)

    detail_question = "What are the sonographic findings and mechanisms of the lemon and banana signs?"
    detail_facets = plan_search_facets(detail_question)
    assert any("diagnostic criteria" in facet and "measurements" in facet for facet in detail_facets[1:])

    interpretation_question = "How should an increased nuchal translucency measurement be interpreted?"
    assert plan_search_facets(interpretation_question) == decompose_question(interpretation_question)


def test_numeric_nt_workflow_adds_validated_crl_range_probe_without_new_answer_facet() -> None:
    question = "At 11+0 weeks, CRL = 42 mm and NT = 3.5 mm are found. What should be done next?"
    search_facets = plan_search_facets(question)
    assert search_facets[0] == question
    assert decompose_question(question) == (question,)
    assert any(
        "45 84 mm" in facet and "standardized measurement" in facet
        for facet in search_facets[1:]
    )


def test_numeric_nt_workflow_adds_cardiac_evaluation_probe_without_new_obligation() -> None:
    questions = (
        "At 13 weeks' gestation, ultrasound shows NT = 3.8 mm, normal visualization of the nasal bone, and a positive ductus venosus a-wave. What is the next step in the prenatal diagnostic workflow?",
        "At 11+0 weeks, CRL = 42 mm and NT = 3.5 mm are found. What should be done next?",
    )
    for question in questions:
        search_facets = plan_search_facets(question)
        assert search_facets[0] == question
        assert decompose_question(question) == (question,)
        assert any(
            "fetal echocardiography" in facet
            and "3.5 mm" in facet
            and "increased nuchal translucency" in facet
            for facet in search_facets[1:]
        )


def test_nt_cardiac_probe_requires_abnormal_threshold_and_followup_intent() -> None:
    below_threshold = plan_search_facets(
        "At 11+0 weeks NT = 3.4 mm. What should be done next?"
    )
    measurement_only = plan_search_facets(
        "What CRL range is used when NT measures 3.8 mm?"
    )

    assert not any("fetal echocardiography" in facet for facet in below_threshold)
    assert not any("fetal echocardiography" in facet for facet in measurement_only)


def test_rhythm_workflow_adds_threshold_probe_without_new_answer_facet() -> None:
    question = "Which fetal heart rhythm disturbances at the mid-trimester scan require further assessment?"
    search_facets = plan_search_facets(question)
    assert search_facets[0] == question
    assert decompose_question(question) == (question,)
    assert any("180 bpm" in facet and "110 bpm" in facet for facet in search_facets[1:])


def test_specialized_plane_and_followup_probes_are_retrieval_only() -> None:
    cases = {
        "transventricular": "Which structures should be assessed in the transventricular plane?",
        "stored": "What is the minimum set of stored planes for first-trimester screening, and which severe anomalies does each plane screen for?",
        "placenta": "Which placental findings at the mid-trimester scan indicate the need for third-trimester follow-up?",
        "posterior_fossa": "At the mid-trimester scan the cerebellum appears abnormal and the cisterna magna is obliterated, but the spine looks normal. What should be done?",
    }
    for marker, question in cases.items():
        facets = plan_search_facets(question)
        assert facets[0] == question
        assert len(facets) >= 2, marker
        assert marker != "stored" or any("minimum set stored planes" in facet for facet in facets[1:])
    assert any("choroid plexus" in facet for facet in plan_search_facets(cases["transventricular"])[1:])
    assert any("15 mm" in facet for facet in plan_search_facets(cases["placenta"])[1:])
    assert any("targeted fetal neurosonography" in facet for facet in plan_search_facets(cases["posterior_fossa"])[1:])
    assert any("atrium width" in facet and "less than 10 mm" in facet for facet in plan_search_facets(cases["transventricular"])[1:])
    assert any("transthalamic plane" in facet for facet in plan_search_facets(cases["transventricular"])[1:])


def test_fgr_probe_recovers_urgent_referral_triggers_without_new_answer_facet() -> None:
    question = "How is fetal growth restriction evaluated and reported at the mid-trimester scan?"
    facets = plan_search_facets(question)
    assert facets[0] == question
    assert any("Delphi 2016" in facet and "urgent referral" in facet for facet in facets[1:])


def test_nt_crl_range_probe_covers_measurement_standard_questions() -> None:
    question = "What crown-rump length (CRL) range is required when measuring nuchal translucency (NT)?"
    facets = plan_search_facets(question)
    assert facets[0] == question
    assert any("45 84 mm" in facet and "standardized measurement" in facet for facet in facets[1:])


def test_spina_bifida_sign_probe_preserves_mechanism_and_prognosis_terms() -> None:
    question = "What are the sonographic findings and mechanisms of the lemon sign and banana sign in open spina bifida? What are the associated conditions and prognosis?"
    facets = plan_search_facets(question)
    assert any("frontal bone scalloping" in facet and "Chiari II" in facet and "prognosis" in facet for facet in facets[1:])


def test_reme_plus_splits_chinese_independent_question_clauses() -> None:
    facets = decompose_question("中国指南最低要求是什么，以及临床上如何应用？")

    assert facets == (
        "中国指南最低要求是什么，以及临床上如何应用？",
        "中国指南最低要求是什么",
        "临床上如何应用",
    )


def test_reme_plus_caps_same_source_and_returns_coverage_contract():
    result = select_reme_plus(
        "What is the minimum examination, and how should it be applied in practice?",
        _fragments(),
        config=RemePlusConfig(k=2, candidate_pool_limit=3, max_fragments_per_source=1),
    )

    assert len(result.selected) == 2
    assert len({item.source_id for item in result.selected}) == 2
    assert result.selection.budget["within_budget"] is True
    contract = build_answer_contract(result)
    assert "selected evidence" in contract
    assert "question's premises" in contract
    assert "Before drafting" in contract
    assert "[E2]" in contract


def test_reme_plus_marks_uncovered_facet_without_gold_or_model_calls():
    result = select_reme_plus(
        "What is the minimum examination, and what is the Chinese guideline threshold?",
        _fragments(),
        config=RemePlusConfig(k=2, candidate_pool_limit=3, max_fragments_per_source=1),
    )

    assert result.uncovered_facets
    assert "evidence is insufficient" in build_answer_contract(result)
    assert all(
        f"Uncovered facet (insufficient evidence): {facet}"
        in build_answer_contract(result)
        for facet in result.uncovered_facets
    )


def test_reme_plus_does_not_route_isuog_passage_to_missing_chinese_guideline() -> None:
    context = rerank_reme_context(
        'How do ISUOG and Chinese guidelines differ in their minimum requirements?',
        [
            RemePlusFragment(
                id="isuog:1",
                source_id="ISUOG-11-14w-2023",
                text="ISUOG minimum requirements include a visible stomach and intact abdominal wall.",
                retrieval_rank=1,
            )
        ],
    )

    assert context.unmatched_facets == context.facets
    assert all(not context.facet_candidates[facet] for facet in context.facets)


def test_reme_plus_routes_chinese_source_only_when_identity_is_present() -> None:
    context = rerank_reme_context(
        "What does the Chinese guideline require?",
        [
            RemePlusFragment(
                id="international:1",
                source_id="ISUOG-11-14w-2023",
                text="Chinese guidelines require a detailed scan.",
                retrieval_rank=1,
            )
        ],
    )

    assert context.unmatched_facets == context.facets

    context = rerank_reme_context(
        "What does the Chinese guideline require?",
        [
            RemePlusFragment(
                id="china:1",
                source_id="Chinese-prenatal-guideline-2024",
                text="The Chinese guideline requires a detailed scan.",
                retrieval_rank=1,
            )
        ],
    )
    assert not context.unmatched_facets

    context = rerank_reme_context(
        "中国指南的最低要求是什么？",
        [
            RemePlusFragment(
                id="china:2",
                source_id="中国产前超声指南-2024",
                text="中国指南规定最低要求包括完整腹壁。",
                retrieval_rank=1,
            )
        ],
    )
    assert not context.unmatched_facets

    comparison = rerank_reme_context(
        "中国指南和ISUOG指南在最低要求上有什么差异？",
        [
            RemePlusFragment(
                id="china:3",
                source_id="中国产前指南-2024",
                text="中国指南最低要求包括完整腹壁。",
                retrieval_rank=1,
            ),
            RemePlusFragment(
                id="isuog:3",
                source_id="ISUOG-2023",
                text="ISUOG指南最低要求包括完整腹壁。",
                retrieval_rank=2,
            ),
        ],
    )
    assert not comparison.unmatched_facets


def test_reme_plus_adapter_parses_reme_anchor_and_part_headers():
    fragments = fragments_from_reme_hits(
        [
            {
                "path": "digest/anchors/398.md",
                "text": "# Evidence 398\n\n[Part 2/3]\nDirect guideline passage.",
                "start_line": 20,
                "end_line": 30,
            }
        ],
        {398: {"source_id": "ISUOG-11-14w-2023"}},
    )

    assert len(fragments) == 1
    assert fragments[0].id == "398:2"
    assert fragments[0].source_id == "ISUOG-11-14w-2023"
    assert fragments[0].text == "Direct guideline passage."
    assert fragments[0].metadata["anchor_id"] == 398


def test_reme_plus_primary_context_mode_preserves_reme_fragment_set():
    fragments = _fragments()
    context = rerank_reme_context(
        "What is the minimum examination, and how should it be applied in practice?",
        fragments,
    )

    assert {item.id for item in context.ordered_fragments} == {item.id for item in fragments}
    assert len(context.ordered_fragments) == len(fragments)
    assert context.scores


def test_reme_plus_clause_rrf_weight_is_explicit_and_validated() -> None:
    assert RemePlusConfig().whole_question_weight == 0.5
    with pytest.raises(ValueError, match="whole_question_weight"):
        RemePlusConfig(whole_question_weight=-0.1)

from __future__ import annotations

import copy

from benchmark.pace_research import pace_offline as adapter
from prenatal_rag.evidence.selection import EvidenceRole


class _GuardedQuestion(dict):
    """选择阶段读取 gold 字段即失败，用于泄漏测试。"""

    _FORBIDDEN = {"gold_answer", "must_have_statements", "gold_sources", "gold_entities", "gold_relations"}

    def __getitem__(self, key):
        if key in self._FORBIDDEN:
            raise AssertionError(f"selection read forbidden field: {key}")
        return super().__getitem__(key)

    def get(self, key, default=None):
        if key in self._FORBIDDEN:
            raise AssertionError(f"selection read forbidden field: {key}")
        return super().get(key, default)


def _fixture():
    question = _GuardedQuestion(
        {
            "question_id": "Q1",
            "question": "What CRL range is required for NT measurement according to the guideline?",
            "question_type": "measurement_standard",
            "gold_answer": "SENTINEL-1",
            "must_have_statements": ["SENTINEL-2"],
            "gold_sources": [{"guide": "ISUOG-11-14w-2023"}],
            "gold_entities": ["SENTINEL-3"],
            "gold_relations": [{"src": "SENTINEL"}],
        }
    )
    pool = [
        {"anchor_id": 1, "source_id": "ISUOG-11-14w-2023", "retrieval_rank": 1},
        {"anchor_id": 2, "source_id": "Retrospective-cohort-study-NT-accuracy", "retrieval_rank": 2},
        {"anchor_id": 3, "source_id": "ISUOG-fetal-cardiac-screening-2023", "retrieval_rank": 3},
    ]
    anchor_text = {
        1: "Nuchal translucency should be measured at CRL 45 to 84 mm.",
        2: "Cell-free DNA screening is offered after 10 weeks.",
        3: "Fetal cardiac evaluation is indicated when NT is 3.5 mm or more.",
    }
    vectors = {1: [1.0, 0.0], 2: [0.9, 0.1], 3: [0.8, 0.2]}
    sources = {1: pool[0]["source_id"], 2: pool[1]["source_id"], 3: pool[2]["source_id"]}
    return question, pool, anchor_text, vectors, sources


def test_role_template_defaults_to_guideline_for_clinical_content() -> None:
    cardiac = {
        "question": "What is the clinical significance of an abnormal fetal cardiac axis?",
        "question_type": "structural_anomaly",
    }
    plane = {
        "question": "Which structures should be assessed in the transventricular plane?",
        "question_type": "plane_identification",
    }
    assert adapter.required_roles_for(cardiac) == frozenset({EvidenceRole.GUIDELINE})
    assert adapter.required_roles_for(plane) == frozenset({EvidenceRole.GUIDELINE})


def test_role_template_adds_observation_only_when_question_requests_it() -> None:
    explicit = {
        "question": "What evidence and studies support the association between DV flow and aneuploidy?",
        "question_type": "structural_anomaly",
    }
    measurement = {
        "question": "What is the measurement standard for the lateral ventricle?",
        "question_type": "measurement_standard",
    }
    expected = frozenset({EvidenceRole.GUIDELINE, EvidenceRole.OBSERVATION})
    assert adapter.required_roles_for(explicit) == expected
    assert adapter.required_roles_for(measurement) == expected


def test_safety_role_template_requires_regulatory_sources_without_reading_gold() -> None:
    safety = _GuardedQuestion(
        {
            "question": "Is non-medical keepsake ultrasound safe?",
            "question_type": "safety",
            "gold_answer": "SENTINEL-1",
            "must_have_statements": ["SENTINEL-2"],
            "gold_sources": [{"guide": "SENTINEL-3"}],
        }
    )

    assert adapter.source_roles("FDA-ultrasound-imaging") == frozenset(
        {EvidenceRole.REGULATORY}
    )
    assert adapter.required_roles_for(safety) == frozenset(
        {EvidenceRole.GUIDELINE, EvidenceRole.REGULATORY}
    )
    assert EvidenceRole.REGULATORY not in adapter.required_roles_for(
        {"question": "What CRL range is used for NT measurement?", "question_type": "measurement_standard"}
    )


def test_differential_diagnosis_requires_research_sources_without_reading_gold() -> None:
    differential = _GuardedQuestion(
        {
            "question": "How can CPAM be differentiated from pulmonary sequestration?",
            "question_type": "differential_diagnosis",
            "gold_answer": "SENTINEL-1",
            "must_have_statements": ["SENTINEL-2"],
            "gold_sources": [{"guide": "SENTINEL-3"}],
        }
    )

    expected = frozenset({EvidenceRole.GUIDELINE, EvidenceRole.OBSERVATION})
    assert adapter.required_roles_for(differential) == expected
    assert adapter.source_roles("PMC-3410507") == frozenset({EvidenceRole.OBSERVATION})
    assert adapter.source_roles("PubMed-24258515") == frozenset({EvidenceRole.OBSERVATION})


def test_adapter_selection_and_prompt_do_not_read_gold() -> None:
    question, pool, anchor_text, vectors, sources = _fixture()
    baseline = adapter._logical_payload(
        question=question,
        pool=pool,
        anchor_text=anchor_text,
        vectors=vectors,
        sources=sources,
    )
    mutated = copy.deepcopy(dict(question))
    mutated.update(
        {
            "gold_answer": "CHANGED",
            "must_have_statements": ["CHANGED"],
            "gold_sources": [{"guide": "CHANGED"}],
            "gold_entities": ["CHANGED"],
            "gold_relations": [{"src": "CHANGED"}],
        }
    )
    altered = adapter._logical_payload(
        question=mutated,
        pool=pool,
        anchor_text=anchor_text,
        vectors=vectors,
        sources=sources,
    )
    assert baseline["selected_anchors"] == altered["selected_anchors"]
    assert baseline["render"] == altered["render"]
    assert baseline["trace"] == altered["trace"]
    assert baseline["differences_vs_A11"] == altered["differences_vs_A11"]


def test_adapter_prompt_contains_pace_labels_and_is_within_budget() -> None:
    question, pool, anchor_text, vectors, sources = _fixture()
    record = adapter._logical_payload(
        question=question,
        pool=pool,
        anchor_text=anchor_text,
        vectors=vectors,
        sources=sources,
    )
    assert record["required_roles"] == ["guideline", "observation"]
    assert record["selected"]
    assert record["render"]["labels_in_evidence_block"] is True
    assert record["render"]["within_budget"] is True
    assert record["budget"]["within_k"] is True
    assert record["budget"]["used_tokens"] <= record["budget"]["token_budget"]
    assert record["arms"]["A11"]["anchors"]
    assert record["arms"]["S_mmr"]["anchors"]


def test_adapter_records_all_candidates_with_reasons() -> None:
    question, pool, anchor_text, vectors, sources = _fixture()
    record = adapter._logical_payload(
        question=question,
        pool=pool,
        anchor_text=anchor_text,
        vectors=vectors,
        sources=sources,
    )
    assert len(record["candidates"]) == len(pool)
    assert all(c["selected"] is not None for c in record["candidates"])
    assert all(c["selected"] or c["reason"] for c in record["candidates"])

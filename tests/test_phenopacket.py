"""GA4GH Phenopacket Schema v2 患者上下文与 PACE 条件投影测试。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from prenatal_rag.application.prompt import generation_messages
from prenatal_rag.conditions import (
    GaWindow,
    PHENOPACKET_SPEC_URL,
    PHENOPACKET_STANDARD,
    PhenopacketValidationError,
    QueryConditions,
    load_phenopacket,
    parse_phenopacket,
    resolve_query_conditions,
)
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.retrieval import OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest, search
from prenatal_rag.service.http import (
    PHENOPACKET_TOP_LEVEL_FIELDS,
    PaceKbHttpService,
)


def _phenopacket(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": "case-001",
        "subject": {
            "id": "fetus-1",
            "timeAtLastEncounter": {
                "gestationalAge": {"weeks": 11, "days": 3},
            },
            "sex": "FEMALE",
        },
        "phenotypicFeatures": [
            {
                "type": {
                    "id": "HP:0010880",
                    "label": "Increased nuchal translucency",
                }
            }
        ],
        "diseases": [
            {
                "term": {
                    "id": "MONDO:0000001",
                    "label": "Singleton pregnancy",
                }
            }
        ],
        "metaData": {
            "created": "2026-12-24T00:00:00Z",
            "createdBy": "pace-test",
            "resources": [
                {
                    "id": "hp",
                    "name": "Human Phenotype Ontology",
                    "namespacePrefix": "HP",
                    "url": "http://purl.obolibrary.org/obo/hp.owl",
                    "version": "2024-01-01",
                }
            ],
            "phenopacketSchemaVersion": "2.0.0",
        },
    }
    payload.update(overrides)
    return payload


def _store(tmp_path: Path) -> EvidenceStore:
    store = EvidenceStore(tmp_path / "store")
    store.ingest_document(
        "Guide-A",
        "## Page 1\n\n"
        "Singleton pregnancies should be screened at 11+0 to 13+6 weeks.\n",
        family_id="Guide-A",
        page1_doi="10.0000/guide-a",
    )
    store.build_condition_index()
    return store


def _resources(store: EvidenceStore) -> dict[str, Any]:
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


def test_parse_phenopacket_projects_ga_population_and_audit_mappings() -> None:
    context = parse_phenopacket(_phenopacket())

    assert context.schema_version == "2.0.0"
    assert context.phenopacket_id == "case-001"
    assert context.sex == "FEMALE"
    assert context.gestational_age_weeks == 11
    assert context.gestational_age_days == 3
    assert context.total_gestational_days() == 80
    assert context.conditions.gestational_age == GaWindow.closed(80, 80)
    assert context.conditions.population == frozenset({"singleton", "increased_nt"})
    assert context.conditions.technique == frozenset()
    mappings = {(item.axis, item.value) for item in context.mappings}
    assert ("gestational_age", "80:80") in mappings
    assert ("population", "singleton") in mappings
    assert ("population", "increased_nt") in mappings

    payload = context.as_dict()
    assert payload["standard"] == PHENOPACKET_STANDARD
    assert payload["spec_url"] == PHENOPACKET_SPEC_URL
    assert payload["gestational_age"] == {"weeks": 11, "days": 3}
    assert payload["gestational_age_total_days"] == 80
    assert payload["conditions"]["gestational_age"] == "80:80"
    assert payload["diseases"][0]["label"] == "Singleton pregnancy"


def test_parse_phenopacket_maps_only_strong_constraint_technique_terms() -> None:
    payload = _phenopacket(
        diseases=[
            {
                "term": {
                    "id": "MONDO:0000001",
                    "label": "cfDNA screening in dichorionic twins",
                }
            }
        ],
        phenotypicFeatures=[],
    )
    context = parse_phenopacket(payload)

    assert context.conditions.technique == frozenset({"cfdna_screen"})
    assert context.conditions.population == frozenset({"dichorionic", "twin"})


def test_excluded_terms_do_not_contribute_conditions() -> None:
    payload = _phenopacket(
        diseases=[
            {
                "term": {"id": "MONDO:0000001", "label": "twin pregnancy"},
                "excluded": True,
            }
        ],
        phenotypicFeatures=[],
    )
    context = parse_phenopacket(payload)

    assert context.conditions.population == frozenset()
    assert context.conditions.gestational_age == GaWindow.closed(80, 80)


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        (_phenopacket(metaData=None), "metaData"),
        (
            _phenopacket(
                metaData={
                    **_phenopacket()["metaData"],
                    "phenopacketSchemaVersion": "1.0.0",
                }
            ),
            "metaData.phenopacketSchemaVersion",
        ),
        (_phenopacket(id="  "), "id"),
        (_phenopacket(notAField="bad"), "phenopacket"),
        (_phenopacket(measurements=[{"bogus": 1}]), "phenopacket"),
    ],
)
def test_invalid_phenopackets_fail_closed(
    payload: dict[str, Any], field: str
) -> None:
    with pytest.raises(PhenopacketValidationError) as exc:
        parse_phenopacket(payload)
    assert exc.value.field == field


def test_invalid_gestational_age_and_missing_term_id_fail_closed() -> None:
    bad_ga = _phenopacket()
    bad_ga["subject"]["timeAtLastEncounter"]["gestationalAge"] = {
        "weeks": 11,
        "days": 7,
    }
    with pytest.raises(PhenopacketValidationError, match="0..6 days"):
        parse_phenopacket(bad_ga)

    missing_term = _phenopacket(
        diseases=[{"term": {"label": "Twin pregnancy"}}],
        phenotypicFeatures=[],
    )
    with pytest.raises(PhenopacketValidationError, match="term.id"):
        parse_phenopacket(missing_term)

    not_json = "{not json"
    with pytest.raises(PhenopacketValidationError, match="JSON"):
        parse_phenopacket(not_json)


def test_explicit_conditions_override_patient_context_per_axis() -> None:
    patient = parse_phenopacket(
        _phenopacket(
            diseases=[
                {
                    "term": {
                        "id": "MONDO:0000001",
                        "label": "cfDNA screening in twin pregnancy",
                    }
                }
            ],
            phenotypicFeatures=[],
        )
    ).conditions
    explicit = QueryConditions(
        gestational_age=GaWindow.closed(140, 140),
        population=frozenset({"singleton"}),
    )

    merged = resolve_query_conditions(explicit, patient)

    assert merged.gestational_age == GaWindow.closed(140, 140)
    assert merged.population == frozenset({"singleton"})
    assert merged.technique == frozenset({"cfdna_screen"})


def test_search_request_merges_phenopacket_standard_fields_at_top_level(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    packet = _phenopacket()
    patient = parse_phenopacket(packet)
    request = SearchRequest(
        question="When should singleton pregnancies be screened?",
        k=1,
        token_budget=2048,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        patient=patient,
    )
    assert request.patient is patient
    assert request.patient.conditions.gestational_age == GaWindow.closed(80, 80)
    wire = request.as_dict()
    assert wire["id"] == "case-001"
    assert wire["metaData"]["phenopacketSchemaVersion"] == "2.0.0"
    assert "phenopacket" not in wire
    assert "patient" not in wire
    assert "patient_context" not in wire

    response = search(
        request,
        store=store,
        **_resources(store),
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )

    assert response.items
    assert response.items[0].applicability == "Applicable"
    # Kept internally for prompt applicability notes, never a response field.
    assert response.patient_context is not None
    assert response.patient_context["phenopacket_id"] == "case-001"
    serialized = response.as_dict()
    assert "patient_context" not in serialized
    assert "phenopacket" not in serialized
    system, user = generation_messages(response)
    assert "患者上下文" in user
    assert "不是证据" in user
    assert "GA4GH Phenopacket v2" in system


def test_explicit_conditions_take_precedence_in_service_search(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    request = SearchRequest(
        question="When should singleton pregnancies be screened?",
        k=1,
        token_budget=2048,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        conditions=QueryConditions(population=frozenset({"twin"})),
        patient=parse_phenopacket(_phenopacket()),
    )
    response = search(
        request,
        store=store,
        **_resources(store),
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )

    assert not response.items or all(
        item.applicability != "Applicable" for item in response.items
    )


def test_http_service_accepts_and_rejects_phenopacket(tmp_path: Path) -> None:
    store = _store(tmp_path)
    chunk = next(store.iter_chunks())
    service = PaceKbHttpService(
        store=store,
        bridge=OverlapBridge({"projection": chunk.anchor_id}),
        vectors=VectorIndex(["projection"], [[1.0, 0.0]]),
        embed_query=lambda _query: [1.0, 0.0],
    )
    packet = _phenopacket()
    payload = {
        **packet,
        "question": "When should singleton pregnancies be screened?",
        "k": 1,
        "token_budget": 2048,
    }
    result = service.handle_search(payload)

    assert "patient_context" not in result
    assert "phenopacket" not in result
    assert result["items"]
    assert result["items"][0]["applicability"] == "Applicable"

    invalid = {
        **payload,
        "metaData": {
            **packet["metaData"],
            "phenopacketSchemaVersion": "1.0.0",
        },
    }
    with pytest.raises(PhenopacketValidationError):
        service.handle_search(invalid)

    nested = {
        "question": "q",
        "phenopacket": packet,
        "k": 1,
        "token_budget": 2048,
    }
    with pytest.raises(ValueError, match="top level"):
        service.handle_search(nested)


def test_load_phenopacket_from_file_reconstructs_top_level_request_fields(
    tmp_path: Path,
) -> None:
    import json

    path = tmp_path / "case.json"
    path.write_text(json.dumps(_phenopacket()), encoding="utf-8")
    patient = load_phenopacket(path)
    assert patient.phenopacket_id == "case-001"
    with pytest.raises(PhenopacketValidationError):
        load_phenopacket(tmp_path / "missing.json")

    wire = SearchRequest(question="q", patient=patient).as_dict()
    assert wire["subject"]["timeAtLastEncounter"]["gestationalAge"] == {
        "weeks": 11,
        "days": 3,
    }
    assert "phenopacket" not in wire
    assert "patient" not in wire


def test_http_top_level_fields_match_official_phenopacket_v2_descriptor() -> None:
    from phenopackets import Phenopacket

    official = tuple(
        field.json_name for field in Phenopacket.DESCRIPTOR.fields
    )
    assert PHENOPACKET_TOP_LEVEL_FIELDS == official


def test_http_accepts_all_official_top_level_fields_and_aliases(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    chunk = next(store.iter_chunks())
    service = PaceKbHttpService(
        store=store,
        bridge=OverlapBridge({"projection": chunk.anchor_id}),
        vectors=VectorIndex(["projection"], [[1.0, 0.0]]),
        embed_query=lambda _query: [1.0, 0.0],
    )
    packet = _phenopacket(
        measurements=[{}],
        biosamples=[{"id": "sample-1"}],
        interpretations=[{"id": "interp-1"}],
        medicalActions=[{}],
        files=[{"uri": "file://example"}],
    )
    result = service.handle_search(
        {
            **packet,
            "question": "When should singleton pregnancies be screened?",
            "k": 1,
            "token_budget": 2048,
        }
    )
    assert result["items"]
    assert "patient_context" not in result

    alias_payload = {
        "question": "When should singleton pregnancies be screened?",
        "k": 1,
        "token_budget": 2048,
        "id": "case-alias",
        "subject": packet["subject"],
        "phenotypic_features": packet["phenotypicFeatures"],
        "diseases": packet["diseases"],
        "meta_data": packet["metaData"],
    }
    assert service.handle_search(alias_payload)["items"]

    with pytest.raises(ValueError, match="unknown request fields"):
        service.handle_search(
            {
                "question": "q",
                "k": 1,
                "token_budget": 2048,
                "phenotypicFeature": packet["phenotypicFeatures"],
            }
        )
    with pytest.raises(ValueError, match="duplicate"):
        service.handle_search(
            {
                "question": "q",
                "k": 1,
                "token_budget": 2048,
                **packet,
                "meta_data": packet["metaData"],
            }
        )

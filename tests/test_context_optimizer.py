import hashlib
import json

import pytest

from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole
from prenatal_rag.service.contracts import Coverage, SearchResponse
from reme_pace_adapter.context import ContextWindowRequest, ReMeContextOptimizer
from reme_pace_adapter.facets import RemePlusFragment


def test_reme_optimizer_preserves_selected_fragment_identity() -> None:
    fragments = (
        RemePlusFragment(id="a", text="NT is measured in the midsagittal plane.", source_id="g1"),
        RemePlusFragment(id="b", text="The nasal bone is an ultrasound marker.", source_id="g2"),
    )
    request = ContextWindowRequest(question="How is NT measured?", fragments=fragments)
    result = ReMeContextOptimizer().optimize(request)
    assert {item.id for item in result.selected} <= {"a", "b"}
    assert result.question == request.question


def test_optimize_response_uses_requested_roles_and_recomputes_coverage() -> None:
    response = SearchResponse(
        question="How do nasal bone and regulatory protocols differ?",
        items=(
            _item(1, "Nasal bone is assessed in the first trimester.", EvidenceRole.GUIDELINE),
            _item(2, "Regulatory protocol requires explicit safety documentation.", EvidenceRole.REGULATORY),
        ),
        coverage=Coverage(facets=("nasal bone", "regulatory protocol")),
        budget={"k": 1, "token_budget": 8192, "required_roles": ["regulatory"]},
        trace=(),
        fingerprint="before-optimization",
        schema_version="pace-kb-v1",
    )

    optimized = ReMeContextOptimizer().optimize_response(response)

    assert [item.index for item in optimized.items] == [2]
    assert optimized.coverage.uncovered_facets == ("nasal bone",)
    assert optimized.coverage.missing_roles == ()
    assert optimized.fingerprint != response.fingerprint
    assert (
        ReMeContextOptimizer().optimize_response(response).fingerprint
        == optimized.fingerprint
    )
    fingerprint_payload = {
        "schema_version": optimized.schema_version,
        "question": optimized.question,
        "items": [item.as_dict() for item in optimized.items],
        "coverage": optimized.coverage.as_dict(),
        "budget": dict(optimized.budget),
        "trace": [dict(step) for step in optimized.trace],
    }
    expected_fingerprint = hashlib.sha256(
        json.dumps(
            fingerprint_payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    assert optimized.fingerprint == expected_fingerprint
    assert optimized.budget["reme_context"]["within_budget"] is True
    assert optimized.trace[-1]["coverage_changes"]["newly_uncovered_facets"] == ["nasal bone"]


def test_optimize_response_fails_closed_when_no_evidence_fits_budget() -> None:
    response = SearchResponse(
        question="What does nasal bone indicate?",
        items=(
            _item(
                1,
                "Nasal bone is assessed as an ultrasound marker in the first trimester.",
                EvidenceRole.GUIDELINE,
            ),
        ),
        coverage=Coverage(facets=("nasal bone",)),
        budget={
            "k": 1,
            "token_budget": 1,
            "required_roles": [EvidenceRole.GUIDELINE.value],
        },
        trace=(
            {
                "stage": "facet_evidence_attribution",
                "facet_evidence_indices": {"nasal bone": [1]},
            },
        ),
        fingerprint="before-optimization",
    )

    optimized = ReMeContextOptimizer().optimize_response(response)

    assert optimized.items == ()
    assert optimized.coverage.uncovered_facets == ("nasal bone",)
    assert "reme_context_optimization_removed_facet_evidence" in optimized.coverage.incomplete_reasons
    assert optimized.evidence_block == "（无可用证据片段）"
    assert optimized.trace[-1]["dropped_indices"] == [1]


def test_optimize_response_rejects_missing_rendered_line() -> None:
    response = SearchResponse(
        question="What is measured?",
        items=(_item(1, "Evidence", EvidenceRole.GUIDELINE),),
        coverage=Coverage(facets=("measurement",)),
        budget={"k": 1, "token_budget": 8192, "required_roles": ["guideline"]},
        trace=(), fingerprint="fixture",
    )
    from dataclasses import replace

    with pytest.raises(ValueError, match="rendered line"):
        ReMeContextOptimizer().optimize_response(replace(response, items=(replace(response.items[0], line=""),)))


def test_coverage_uses_facet_evidence_attribution_not_any_token_overlap() -> None:
    response = SearchResponse(
        question="How is the nasal bone marker used?",
        items=(
            _item(
                1,
                "Nasal bone is a marker. The unrelated background mentions protocol.",
                EvidenceRole.GUIDELINE,
            ),
            _item(
                2,
                "Regulatory protocol defines the official assessment.",
                EvidenceRole.GUIDELINE,
            ),
        ),
        coverage=Coverage(facets=("nasal bone", "regulatory protocol")),
        budget={
            "k": 1,
            "token_budget": 8192,
            "required_roles": [EvidenceRole.GUIDELINE.value],
        },
        trace=(
            {
                "stage": "facet_evidence_attribution",
                "facet_evidence_indices": {
                    "nasal bone": [1],
                    "regulatory protocol": [2],
                },
            },
        ),
        fingerprint="before-optimization",
    )

    optimized = ReMeContextOptimizer().optimize_response(response)

    assert [item.index for item in optimized.items] == [1]
    assert optimized.coverage.uncovered_facets == ("regulatory protocol",)
    assert (
        optimized.trace[-1]["coverage_changes"]["facet_coverage_basis"]
        == "facet_evidence_attribution"
    )
    assert optimized.trace[-1]["coverage_changes"]["newly_uncovered_facets"] == [
        "regulatory protocol"
    ]


def test_v2_without_facet_attribution_fails_closed() -> None:
    response = SearchResponse(
        question="How is the nasal bone marker used?",
        items=(
            _item(
                1,
                "Nasal bone is a marker. The unrelated background mentions protocol.",
                EvidenceRole.GUIDELINE,
            ),
        ),
        coverage=Coverage(facets=("nasal bone", "regulatory protocol")),
        budget={
            "k": 1,
            "token_budget": 8192,
            "required_roles": [EvidenceRole.GUIDELINE.value],
        },
        trace=(),
        fingerprint="v2-without-attribution",
    )

    optimized = ReMeContextOptimizer().optimize_response(response)

    assert optimized.coverage.uncovered_facets == (
        "nasal bone",
        "regulatory protocol",
    )
    assert "reme_context_optimization_facet_attribution_missing" in (
        optimized.coverage.incomplete_reasons
    )
    assert (
        optimized.trace[-1]["coverage_changes"]["facet_coverage_basis"]
        == "missing_facet_attribution_fail_closed"
    )


def test_empty_v2_response_without_attribution_fails_closed_and_is_traced() -> None:
    response = SearchResponse(
        question="What is the nasal bone marker?",
        items=(),
        coverage=Coverage(facets=("nasal bone marker",)),
        budget={"k": 1, "token_budget": 4096},
        trace=(),
        fingerprint="empty-v2-without-attribution",
    )

    optimized = ReMeContextOptimizer().optimize_response(response)

    assert optimized.coverage.uncovered_facets == ("nasal bone marker",)
    assert "reme_context_optimization_facet_attribution_missing" in (
        optimized.coverage.incomplete_reasons
    )
    assert optimized.trace[-1]["stage"] == "context_optimization"
    assert (
        optimized.trace[-1]["coverage_changes"]["facet_coverage_basis"]
        == "missing_facet_attribution_fail_closed"
    )
    assert optimized.budget["reme_context"]["input_empty"] is True
    assert optimized.fingerprint != response.fingerprint


def test_empty_v2_response_with_empty_attribution_keeps_service_gap() -> None:
    response = SearchResponse(
        question="What is the nasal bone marker?",
        items=(),
        coverage=Coverage(
            facets=("nasal bone marker",),
            uncovered_facets=("nasal bone marker",),
        ),
        budget={"k": 1, "token_budget": 4096},
        trace=(
            {
                "stage": "facet_evidence_attribution",
                "facet_evidence_indices": {"nasal bone marker": []},
            },
        ),
        fingerprint="empty-v2-with-attribution",
        evidence_block="stale text that has no matching evidence item",
    )

    optimized = ReMeContextOptimizer().optimize_response(response)

    assert optimized.coverage.uncovered_facets == ("nasal bone marker",)
    assert optimized.trace[-1]["coverage_changes"]["facet_coverage_basis"] == (
        "facet_evidence_attribution"
    )
    assert "reme_context_optimization_facet_attribution_missing" not in (
        optimized.coverage.incomplete_reasons
    )
    assert optimized.budget["reme_context"]["input_empty"] is True
    assert optimized.evidence_block == "（无可用证据片段）"


def _item(index: int, text: str, role: EvidenceRole) -> EvidencePackageItem:
    return EvidencePackageItem(
        index=index,
        anchor_id=str(index),
        source_id=f"source-{index}",
        bucket=EvidenceBucket.PRIMARY_SUPPORT.value,
        role_status="reviewed_verified",
        applicability=Applicability.APPLICABLE.value,
        roles=(role.value,),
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
        line_tokens=30,
        evidence_level="level_1" if role is EvidenceRole.GUIDELINE else None,
    )


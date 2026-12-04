"""PACE knowledge-base verification: citations, versions, safety.

The service returns a verdict; it never rewrites the answer.  Semantic support
remains ``unverified`` even when every citation resolves to a truth-store
anchor.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, cast

from prenatal_rag.citations.backref import (
    build_citation_map,
    validate_answer_citations,
)
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.postcheck.version_safety import (
    classify_safety_verdict,
    safety_rule_signals,
    version_postcheck,
)
from prenatal_rag.postcheck.claim_guard import audit_indexed_answer_claim_binding
from prenatal_rag.service.contracts import VerifyRequest, VerifyResponse

__all__ = ["verify"]


@dataclass(frozen=True)
class _PackageView:
    """Minimal object satisfying the citation helpers' ``items`` protocol."""

    items: Sequence[EvidencePackageItem]


# Mixed old/current material is valid comparison evidence, but deterministic
# checks do not establish its semantic interpretation. Keep it behind review.
_RISKY_VERSION_STATUSES = frozenset({"stale_only", "current_unavailable", "mixed_comparison"})


def verify(request: VerifyRequest, *, store: EvidenceStore) -> VerifyResponse:
    """Verify an answer against the evidence items and truth store."""
    package = cast(Any, _PackageView(tuple(request.items)))
    try:
        indices = [item.index for item in package.items]
        invalid_index = any(type(index) is not int or index < 1 for index in indices)
        duplicate_index = len(set(indices)) != len(indices)
        if invalid_index or duplicate_index:
            raise ValueError("evidence citation indices must be unique positive integers")
        citation_map = build_citation_map(package, store)
        citation_report = validate_answer_citations(
            request.answer, package=package, citation_map=citation_map
        )
    except Exception as exc:  # noqa: BLE001 - return a fail-closed verdict
        citation_report = None
        citation_payload = {
            "status": "mapping_failed",
            "cited_indices": [],
            "invalid_indices": [],
            "mapped_indices": [],
            "unmapped_indices": [],
            "mapping_errors": [f"{type(exc).__name__}: {exc}"],
            "semantic_support": "unverified",
        }
    else:
        citation_payload = citation_report.as_dict()

    if citation_report is None:
        cited_indices: tuple[int, ...] = ()
    else:
        cited_indices = citation_report.mapped_indices
    version = version_postcheck(
        request.answer,
        cited_indices=cited_indices,
        package_items=(
            [item.as_dict() for item in package.items]
            if citation_report is not None
            else []
        ),
        as_of_year=request.as_of_year,
    )
    safety = classify_safety_verdict(
        request.safety_verdict,
        rule_hits=safety_rule_signals(request.answer),
        required=request.safety_required,
    )
    # ReMe can reorder or omit items while retaining their citation indices.
    claim_binding = audit_indexed_answer_claim_binding(
        request.answer,
        [item.as_dict() for item in package.items] if citation_report is not None else [],
    )

    citations_ok = citation_report is not None and citation_report.ok
    version_ok = version.status not in _RISKY_VERSION_STATUSES
    if request.safety_required or safety.status == "safety_checked":
        safety_ok = (
            safety.status == "safety_checked"
            and safety.safety_passed is True
            and not safety.review_required
        )
    else:
        safety_ok = safety.status in {"safety_skipped", "safety_pending"}
    claim_binding_ok = bool(claim_binding.get("safe_to_publish"))
    publishable = citations_ok and version_ok and safety_ok and claim_binding_ok

    return VerifyResponse(
        citations=citation_payload,
        version=version.as_dict(),
        safety=safety.as_dict(),
        publishable=publishable,
        claim_binding=claim_binding,
    )

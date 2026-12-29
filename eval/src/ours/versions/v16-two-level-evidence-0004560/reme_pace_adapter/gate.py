"""ReMe-side publication gate backed by the PACE ``verify`` endpoint."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from prenatal_rag.service import SearchResponse, VerifyRequest, VerifyResponse
from prenatal_rag.application.answer import verification_block_reason

from reme_pace_adapter.client import PaceKbClient
from reme_pace_adapter.coverage_ack import (
    unacknowledged_coverage_gaps,
    unrouted_covered_facets,
    unrouted_facet_lines,
)

__all__ = [
    "PaceGateError",
    "PublicationDecision",
    "unacknowledged_coverage_gaps",
    "coverage_publication_block_reason",
    "verify_and_decide",
]


class PaceGateError(ValueError):
    """The answer cannot be published under the KB's verification verdict."""


@dataclass(frozen=True)
class PublicationDecision:
    verdict: VerifyResponse
    published: bool
    reason: str
    unacknowledged_coverage_gaps: tuple[str, ...] = ()
    unrouted_covered_facets: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "published": self.published,
            "reason": self.reason,
            "unacknowledged_coverage_gaps": list(self.unacknowledged_coverage_gaps),
            "unrouted_covered_facets": list(self.unrouted_covered_facets),
            "verify": self.verdict.as_dict(),
        }


def coverage_publication_block_reason(
    answer: str, response: SearchResponse
) -> str | None:
    if unacknowledged_coverage_gaps(answer, response.coverage):
        return "coverage:unacknowledged_gaps"
    # A comparison can have both sides selected while its relation metadata is
    # still unverified.  This is distinct from a missing side (which can be
    # acknowledged in the answer) and must remain review-blocked.
    if any(
        str(reason).startswith("comparison_")
        and str(reason) not in {"comparison_not_requested"}
        for reason in response.coverage.incomplete_reasons
    ):
        return "coverage:comparison_incomplete"
    unrouted = unrouted_covered_facets(response, answer)
    if unrouted:
        if unrouted[0].startswith("coverage:"):
            return unrouted[0]
        return "coverage:facet_not_cited"
    if unrouted_facet_lines(response, answer):
        return "coverage:facet_line_not_routed"
    return None


def verify_and_decide(
    client: PaceKbClient,
    *,
    answer: str,
    search_response: SearchResponse,
    as_of_year: int | None = None,
    safety_verdict: Mapping[str, Any] | None = None,
    safety_required: bool = True,
) -> PublicationDecision:
    """Call PACE ``verify`` and turn its verdict into a publish decision."""
    verdict = client.verify(
        VerifyRequest(
            answer=answer,
            items=tuple(search_response.items),
            as_of_year=as_of_year,
            safety_verdict=safety_verdict,
            safety_required=safety_required,
        )
    )
    unacknowledged = unacknowledged_coverage_gaps(answer, search_response.coverage)
    verification_reason = verification_block_reason(verdict, safety_required=safety_required)
    if verification_reason in {
        "verification:invalid_boolean_flags", "verification:inconsistent_verdict",
        "claim_binding:missing_from_response",
    }:
        return PublicationDecision(verdict=verdict, published=False, reason=verification_reason)
    # A response from an older HTTP service may omit the claim-binding field.
    # Treat that as an incompatible verification contract instead of allowing
    # its legacy ``publishable=true`` bit to bypass the new evidence gate.
    if verification_reason is None:
        if unacknowledged:
            return PublicationDecision(
                verdict=verdict,
                published=False,
                reason="coverage:unacknowledged_gaps",
                unacknowledged_coverage_gaps=unacknowledged,
            )
        if any(
            str(reason).startswith("comparison_")
            and str(reason) not in {"comparison_not_requested"}
            for reason in search_response.coverage.incomplete_reasons
        ):
            return PublicationDecision(
                verdict=verdict,
                published=False,
                reason="coverage:comparison_incomplete",
            )
        unrouted = unrouted_covered_facets(search_response, answer)
        if unrouted:
            return PublicationDecision(
                verdict=verdict,
                published=False,
                reason=(
                    unrouted[0]
                    if unrouted[0].startswith("coverage:")
                    else "coverage:facet_not_cited"
                ),
                unrouted_covered_facets=unrouted,
            )
        unrouted_lines = unrouted_facet_lines(search_response, answer)
        if unrouted_lines:
            return PublicationDecision(
                verdict=verdict,
                published=False,
                reason="coverage:facet_line_not_routed",
                unrouted_covered_facets=unrouted_lines,
            )
        return PublicationDecision(verdict=verdict, published=True, reason="pace_gates_passed")
    if not all(isinstance(field, Mapping) for field in (verdict.citations, verdict.version, verdict.safety, verdict.claim_binding)):
        return PublicationDecision(verdict=verdict, published=False, reason="verification:inconsistent_verdict")
    if verdict.citations.get("status") != "mapped":
        reason = f"citation:{verdict.citations.get('status')}"
    elif verdict.claim_binding and not verdict.claim_binding.get("safe_to_publish", False):
        summary = verdict.claim_binding.get("summary") or {}
        if summary.get("n_numeric_or_boundary_gaps"):
            reason = "claim_binding:numeric_or_boundary_support_gap"
        elif summary.get("n_uncited_claims"):
            reason = "claim_binding:missing_citation"
        else:
            reason = "claim_binding:review_required"
    elif verdict.version.get("status") in ("stale_only", "current_unavailable", "mixed_comparison"):
        reason = f"version:{verdict.version.get('status')}"
    else:
        reason = f"safety:{verdict.safety.get('status')}"
    return PublicationDecision(verdict=verdict, published=False, reason=reason)

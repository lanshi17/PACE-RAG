"""ReMe-side publication gate backed by the PACE ``verify`` endpoint."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Mapping

from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.service import VerifyRequest, VerifyResponse

from reme_pace_adapter.client import PaceKbClient

__all__ = ["PaceGateError", "PublicationDecision", "verify_and_decide"]


class PaceGateError(ValueError):
    """The answer cannot be published under the KB's verification verdict."""


@dataclass(frozen=True)
class PublicationDecision:
    verdict: VerifyResponse
    published: bool
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "published": self.published,
            "reason": self.reason,
            "verify": self.verdict.as_dict(),
        }


def verify_and_decide(
    client: PaceKbClient,
    *,
    answer: str,
    items: Sequence[EvidencePackageItem],
    as_of_year: int | None = None,
    safety_verdict: Mapping[str, Any] | None = None,
    safety_required: bool = True,
) -> PublicationDecision:
    """Call PACE ``verify`` and turn its verdict into a publish decision."""
    verdict = client.verify(
        VerifyRequest(
            answer=answer,
            items=tuple(items),
            as_of_year=as_of_year,
            safety_verdict=safety_verdict,
            safety_required=safety_required,
        )
    )
    if verdict.publishable:
        return PublicationDecision(verdict=verdict, published=True, reason="verified")
    if verdict.citations["status"] != "mapped":
        reason = f"citation:{verdict.citations['status']}"
    elif verdict.version["status"] in {"stale_only", "current_unavailable"}:
        reason = f"version:{verdict.version['status']}"
    else:
        reason = f"safety:{verdict.safety.get('status')}"
    return PublicationDecision(verdict=verdict, published=False, reason=reason)

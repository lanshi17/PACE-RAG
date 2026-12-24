"""Expose the PACE KB search as a ReMe-shaped search backend.

This is the concrete bridge used when ReMe+ wants to treat PACE evidence as a
supplemental source.  It converts anchored evidence into the ``# Evidence N``
Markdown records and supplies ``source_manifest`` so the strict anchor parser
can validate path/header/source identity.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.service import SearchRequest

from reme_pace_adapter.client import PaceKbClient
from reme_pace_adapter.pipeline import ReMeSearchResponse

__all__ = ["PaceKbSearchBackend"]


@dataclass
class PaceKbSearchBackend:
    """A ReMe search backend backed by PACE's service, not a ReMe index."""

    client: PaceKbClient
    conditions: QueryConditions | None = None
    required_roles: frozenset[EvidenceRole] = frozenset({EvidenceRole.GUIDELINE})
    as_of_year: int | None = None
    # Filled after each search; the pipeline uses it for strict anchor parsing.
    source_manifest: dict[int | str, Any] | None = None

    def search(self, *, query: str, limit: int, **kwargs: Any) -> ReMeSearchResponse:
        conditions = self.conditions
        if conditions is None and isinstance(kwargs.get("conditions"), QueryConditions):
            conditions = kwargs["conditions"]
        request = SearchRequest(
            question=str(query),
            k=max(1, int(limit)),
            candidate_limit=max(32, int(limit) * 4),
            conditions=conditions or QueryConditions(),
            as_of_year=self.as_of_year,
            required_roles=self.required_roles,
        )
        response = self.client.search(request)
        hits: list[Mapping[str, Any]] = []
        manifest: dict[str, str] = {}
        for item in response.items:
            anchor_id = str(item.anchor_id)
            manifest[anchor_id] = item.source_id
            hits.append(
                {
                    "path": f"anchors/{anchor_id}.md",
                    "text": f"# Evidence {anchor_id}\n\n{item.text}",
                    "metadata": {
                        "source_id": item.source_id,
                        "anchor_id": anchor_id,
                        "applicability": item.applicability,
                        "roles": list(item.roles),
                        "version_status": item.version_status,
                    },
                }
            )
        self.source_manifest = manifest
        return ReMeSearchResponse(
            query=str(query),
            hits=tuple(hits),
            metadata={
                "backend": "pace_kb",
                "fingerprint": response.fingerprint,
                "coverage": response.coverage.as_dict(),
            },
        )

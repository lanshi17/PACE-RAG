"""Expose PACE KB search for ReMe-side question answering.

This is an integration adapter, not a knowledge-base implementation. It
converts PACE's anchored evidence into the ``# Evidence N``
Markdown records and supplies ``source_manifest`` so the strict anchor parser
can validate path/header/source identity. The standard QA path passes every
search response through ReMe context-window optimization before generation.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.service import DEFAULT_CANDIDATE_LIMIT, SearchRequest

from reme_pace_adapter.client import PaceKbClient
from reme_pace_adapter.facets import plan_search_facets
from reme_pace_adapter.pipeline import ReMeSearchResponse

__all__ = ["PaceKbSearchBackend"]


@dataclass
class PaceKbSearchBackend:
    """A ReMe search backend backed by PACE's service, not a ReMe index."""

    client: PaceKbClient
    conditions: QueryConditions | None = None
    required_roles: frozenset[EvidenceRole] = frozenset({EvidenceRole.GUIDELINE})
    as_of_year: int | None = None
    # Retrieval-only facet probes are gold-blind and let PACE execute its
    # query-level RRF across independent obligations.  The answer contract
    # remains owned by ReMe+; these probes only widen lexical/semantic recall.
    expand_query_facets: bool = True
    # Filled after each search; the pipeline uses it for strict anchor parsing.
    source_manifest: dict[int | str, Any] | None = None

    def search(self, *, query: str, limit: int, **kwargs: Any) -> ReMeSearchResponse:
        conditions = self.conditions
        if conditions is None and isinstance(kwargs.get("conditions"), QueryConditions):
            conditions = kwargs["conditions"]
        expand_facets = bool(kwargs.get("expand_query_facets", self.expand_query_facets))
        planned = plan_search_facets(str(query)) if expand_facets else (str(query),)
        retrieval_queries = tuple(
            facet for facet in planned[1:] if str(facet).strip() and str(facet).strip() != str(query).strip()
        )
        candidate_limit = kwargs.get("candidate_limit")
        if candidate_limit is None:
            candidate_limit = max(DEFAULT_CANDIDATE_LIMIT, int(limit))
        elif isinstance(candidate_limit, bool) or not isinstance(candidate_limit, int) or candidate_limit <= 0:
            raise ValueError("candidate_limit must be a positive integer")
        request = SearchRequest(
            question=str(query),
            queries=retrieval_queries,
            k=max(1, int(limit)),
            # Keep the service's evidence-backed compact default unless the
            # caller explicitly asks for a larger result set.  The old
            # ``limit * 4`` expansion routinely admitted low-value anchors
            # after RRF and consumed the downstream evidence budget.
            candidate_limit=candidate_limit,
            conditions=conditions or QueryConditions(),
            as_of_year=self.as_of_year,
            required_roles=self.required_roles,
        )
        response = self.client.search(request)
        hits: list[Mapping[str, Any]] = []
        manifest: dict[int | str, Any] = {}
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

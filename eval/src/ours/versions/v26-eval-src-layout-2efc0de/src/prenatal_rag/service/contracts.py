"""Transport-neutral PACE knowledge-base service contracts.

The service boundary is intentionally small:

* ``SearchRequest`` / ``SearchResponse`` -- retrieve an anchored evidence set.
* ``VerifyRequest`` / ``VerifyResponse`` -- verify citations, versions and safety
  against the truth store without rewriting the answer.
* ``ReadResponse`` -- read one anchor from the truth store.

These contracts never carry ReMe workspace paths, conversation state, prompts,
or model callbacks.  The ReMe adapter is responsible for those.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.conditions.phenopacket import PhenopacketContext
from prenatal_rag.evidence.joint_selection import (
    OPTIMIZATION_BASELINE,
    SUPPORTED_OPTIMIZATION_PROFILES,
    ComparisonRequirement,
)
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence.selection import EvidenceRole

# v2 defines facet coverage through query-to-selected-evidence attribution;
# v1 used lexical overlap and could report unrelated shared terms as coverage.
SCHEMA_VERSION = "pace-kb-v2"
DEFAULT_REQUIRED_ROLES = frozenset({EvidenceRole.GUIDELINE})
# Production retrieval is deliberately a two-channel contract.  Graph is an
# optional third signal, but it can never stand in for either required base
# channel.
DEFAULT_CHANNELS = ("bm25", "vector")
# The frozen gold-aware depth sweep found that a compact fused pool gives the
# selector better claim coverage than a broad pool (top-8 vs top-32 per
# channel) while preserving the mandatory two-channel RRF contract.  Callers
# can still request a wider pool explicitly for a deliberate recall-first
# workflow.
DEFAULT_CANDIDATE_LIMIT = 8


def _validate_positive(value: int, name: str) -> None:
    if value <= 0:
        raise ValueError(f"{name} must be positive, got {value}")


def item_from_dict(payload: Mapping[str, Any]) -> EvidencePackageItem:
    """Rebuild a service item from its serialized form."""
    return EvidencePackageItem(
        index=int(payload["index"]),
        anchor_id=str(payload["anchor_id"]),
        source_id=str(payload["source_id"]),
        bucket=str(payload["bucket"]),
        role_status=str(payload.get("role_status") or "unreviewed"),
        applicability=str(payload.get("applicability") or "Unknown"),
        roles=tuple(str(role) for role in payload.get("roles") or ()),
        version_status=str(payload.get("version_status") or "unknown"),
        version_basis=str(payload.get("version_basis") or "版本关系未知"),
        comparison_group=payload.get("comparison_group"),
        comparison_side=payload.get("comparison_side"),
        supersedes=payload.get("supersedes"),
        clause_id=payload.get("clause_id"),
        selection_step=int(payload.get("selection_step") or 0),
        text=str(payload.get("text") or ""),
        text_sha256=str(payload.get("text_sha256") or ""),
        line=str(payload.get("line") or ""),
        line_tokens=int(payload.get("line_tokens") or 0),
        fragment_id=(
            str(payload["fragment_id"])
            if payload.get("fragment_id") is not None
            else None
        ),
        fragment_char_start=(
            int(payload["fragment_char_start"])
            if payload.get("fragment_char_start") is not None
            else None
        ),
        fragment_char_end=(
            int(payload["fragment_char_end"])
            if payload.get("fragment_char_end") is not None
            else None
        ),
        evidence_level=_payload_evidence_level(payload),
    )


def _payload_evidence_level(payload: Mapping[str, Any]) -> str | None:
    if "evidence_level" not in payload:
        raise ValueError("evidence item is missing evidence_level")
    value = payload["evidence_level"]
    if value is not None and not isinstance(value, str):
        raise ValueError("evidence_level must be a string or null")
    return value


@dataclass(frozen=True)
class SearchRequest:
    """A gold-blind knowledge-base search request."""

    question: str
    queries: tuple[str, ...] = ()
    conditions: QueryConditions = field(default_factory=QueryConditions)
    k: int = 16
    token_budget: int = 8192
    candidate_limit: int = DEFAULT_CANDIDATE_LIMIT
    channels: tuple[str, ...] = DEFAULT_CHANNELS
    as_of_year: int | None = None
    required_roles: frozenset[EvidenceRole] = DEFAULT_REQUIRED_ROLES
    comparison_intent: bool = False
    comparison: ComparisonRequirement | None = None
    fragment_threshold_tokens: int | None = None
    fragment_max_tokens: int = 600
    # Opt-in context-packing strategy.  The default preserves the historical
    # selector objective; ``facet_balanced_v1`` protects query-term/facet
    # coverage and penalizes redundancy without changing retrieval channels.
    optimization_profile: str = OPTIMIZATION_BASELINE
    # Optional GA4GH Phenopacket v2 patient context parsed from standard
    # top-level request fields and projected onto applicability conditions.
    patient: PhenopacketContext | None = None

    def __post_init__(self) -> None:
        if not str(self.question).strip():
            raise ValueError("question must not be empty")
        _validate_positive(self.k, "k")
        _validate_positive(self.token_budget, "token_budget")
        _validate_positive(self.candidate_limit, "candidate_limit")
        if self.fragment_threshold_tokens is not None:
            _validate_positive(self.fragment_threshold_tokens, "fragment_threshold_tokens")
        _validate_positive(self.fragment_max_tokens, "fragment_max_tokens")
        if self.optimization_profile not in SUPPORTED_OPTIMIZATION_PROFILES:
            raise ValueError(
                f"unknown optimization_profile: {self.optimization_profile!r}"
            )
        unknown = set(self.channels) - {"bm25", "graph", "vector"}
        if unknown:
            raise ValueError(f"unknown channels: {sorted(unknown)}")
        if not self.channels:
            raise ValueError("channels must not be empty")
        missing = {"bm25", "vector"} - set(self.channels)
        if missing:
            raise ValueError(
                "production retrieval requires BM25 + vector channels; "
                f"missing {sorted(missing)}"
            )
        if any(not str(query).strip() for query in self.queries):
            raise ValueError("queries must not contain empty strings")
        if self.patient is not None and not isinstance(
            self.patient, PhenopacketContext
        ):
            raise TypeError("patient must be PhenopacketContext or None")

    def all_queries(self) -> tuple[str, ...]:
        """Return the whole question first, then distinct planned facets."""
        seen = {str(self.question).strip()}
        out = [str(self.question).strip()]
        for query in self.queries:
            value = str(query).strip()
            if value and value not in seen:
                seen.add(value)
                out.append(value)
        return tuple(out)

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "question": self.question,
            "queries": list(self.queries),
            "conditions": {
                "gestational_age": (
                    self.conditions.gestational_age.serialize()
                    if self.conditions.gestational_age is not None
                    else None
                ),
                "population": sorted(self.conditions.population),
                "technique": sorted(self.conditions.technique),
            },
            "k": self.k,
            "token_budget": self.token_budget,
            "candidate_limit": self.candidate_limit,
            "channels": list(self.channels),
            "as_of_year": self.as_of_year,
            "required_roles": sorted(role.value for role in self.required_roles),
            "comparison_intent": self.comparison_intent,
            "comparison": self.comparison.as_dict() if self.comparison else None,
            "fragment_threshold_tokens": self.fragment_threshold_tokens,
            "fragment_max_tokens": self.fragment_max_tokens,
            "optimization_profile": self.optimization_profile,
        }
        if self.patient is not None:
            # Phenopacket v2 standard fields stay top-level; no wrapper field.
            payload.update(self.patient.wire_fields)
        return payload


@dataclass(frozen=True)
class Coverage:
    """Facet retrieval, role and comparison coverage reported by the KB.

    Facet coverage means at least one selected evidence item was retrieved for
    that query facet. It does not claim that the item semantically entails an
    answer claim; claim support is checked separately.
    """

    facets: tuple[str, ...]
    uncovered_facets: tuple[str, ...] = ()
    missing_roles: tuple[str, ...] = ()
    incomplete_reasons: tuple[str, ...] = ()
    comparison_missing: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "facets": list(self.facets),
            "uncovered_facets": list(self.uncovered_facets),
            "missing_roles": list(self.missing_roles),
            "incomplete_reasons": list(self.incomplete_reasons),
            "comparison_missing": list(self.comparison_missing),
        }


@dataclass(frozen=True)
class SearchResponse:
    """Anchored evidence plus coverage; this is the KB's public result."""

    question: str
    items: tuple[EvidencePackageItem, ...]
    coverage: Coverage
    budget: Mapping[str, Any]
    trace: tuple[Mapping[str, Any], ...]
    fingerprint: str
    schema_version: str = SCHEMA_VERSION
    evidence_block: str = ""
    patient_context: Mapping[str, Any] | None = field(
        default=None, repr=False, compare=False
    )

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "question": self.question,
            "items": [item.as_dict() for item in self.items],
            "coverage": self.coverage.as_dict(),
            "budget": dict(self.budget),
            "trace": [dict(step) for step in self.trace],
            "fingerprint": self.fingerprint,
            "evidence_block": self.evidence_block,
        }


@dataclass(frozen=True)
class VerifyRequest:
    """Verify an answer against the evidence items returned by ``search``."""

    answer: str
    items: Sequence[EvidencePackageItem]
    as_of_year: int | None = None
    safety_verdict: Mapping[str, Any] | None = None
    safety_required: bool = True

    def __post_init__(self) -> None:
        if not str(self.answer).strip():
            raise ValueError("answer must not be empty")
        if type(self.safety_required) is not bool:
            raise ValueError("safety_required must be a boolean")


@dataclass(frozen=True)
class VerifyResponse:
    """Citation/version/safety verdict; it never rewrites the answer."""

    citations: Mapping[str, Any]
    version: Mapping[str, Any]
    safety: Mapping[str, Any]
    publishable: bool
    semantic_support: str = "unverified"
    claim_binding: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "citations": dict(self.citations),
            "version": dict(self.version),
            "safety": dict(self.safety),
            "publishable": self.publishable,
            "semantic_support": self.semantic_support,
            "claim_binding": dict(self.claim_binding),
        }


@dataclass(frozen=True)
class ReadResponse:
    """One truth-store anchor, with the same identity fields as search items."""

    anchor_id: int
    source_id: str
    page_start: int
    page_end: int
    char_start: int
    char_end: int
    text_sha256: str
    text: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "anchor_id": self.anchor_id,
            "source_id": self.source_id,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "text_sha256": self.text_sha256,
            "text": self.text,
        }


__all__ = [
    "SCHEMA_VERSION",
    "DEFAULT_REQUIRED_ROLES",
    "DEFAULT_CHANNELS",
    "DEFAULT_CANDIDATE_LIMIT",
    "item_from_dict",
    "SearchRequest",
    "Coverage",
    "SearchResponse",
    "VerifyRequest",
    "VerifyResponse",
    "ReadResponse",
]

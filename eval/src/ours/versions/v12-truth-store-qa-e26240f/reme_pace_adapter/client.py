"""ReMe-side client for the PACE knowledge-base service.

This module owns outbound HTTP; ``prenatal_rag`` does not.  The in-process
client is for tests and local benchmarks and calls the same service functions
directly.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from prenatal_rag.evidence.joint_selection import count_text_tokens
from prenatal_rag.evidence.metadata import MetadataIndex
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.retrieval.bm25 import Bm25Index
from prenatal_rag.retrieval.bridge import OverlapBridge
from prenatal_rag.retrieval.graph import LightRagChunkGraph
from prenatal_rag.retrieval.vectors import VectorIndex
from prenatal_rag.service import (
    Coverage,
    ReadResponse,
    SearchRequest,
    SearchResponse,
    VerifyRequest,
    item_from_dict,
    VerifyResponse,
    read_anchor,
    search,
    verify,
)
from prenatal_rag.service.candidates import RoleResolver

__all__ = [
    "PaceKbClient",
    "InProcessPaceKbClient",
    "HttpPaceKbClient",
]


class PaceKbClient(Protocol):
    """The PACE KB boundary consumed by the ReMe adapter."""

    def search(self, request: SearchRequest) -> SearchResponse: ...

    def verify(self, request: VerifyRequest) -> VerifyResponse: ...

    def read(self, anchor_id: int) -> ReadResponse: ...


@dataclass
class InProcessPaceKbClient:
    """Call the PACE service in-process with reusable indexes and metadata."""

    store: EvidenceStore
    bm25: Bm25Index | None = None
    graph: LightRagChunkGraph | None = None
    bridge: OverlapBridge | None = None
    vectors: VectorIndex | None = None
    embed_query: Callable[[str], Sequence[float]] | None = None
    metadata: MetadataIndex | None = None
    source_roles: RoleResolver | None = None
    count_tokens: Callable[[str], int] = count_text_tokens

    def __post_init__(self) -> None:
        if self.bridge is not None and not self.bridge.has_fingerprints:
            self.bridge = self.bridge.bind(self.store)

    def search(self, request: SearchRequest) -> SearchResponse:
        return search(
            request,
            store=self.store,
            bm25=self.bm25,
            graph=self.graph,
            bridge=self.bridge,
            vectors=self.vectors,
            embed_query=self.embed_query,
            metadata=self.metadata,
            source_roles=self.source_roles,
            count_tokens=self.count_tokens,
        )

    def verify(self, request: VerifyRequest) -> VerifyResponse:
        return verify(request, store=self.store)

    def read(self, anchor_id: int) -> ReadResponse:
        return read_anchor(self.store, anchor_id)


def _item_from_dict(payload: Mapping[str, Any]) -> EvidencePackageItem:
    return item_from_dict(payload)


def _search_response_from_dict(payload: Mapping[str, Any]) -> SearchResponse:
    coverage_payload = payload.get("coverage") or {}
    return SearchResponse(
        question=str(payload["question"]),
        items=tuple(_item_from_dict(item) for item in payload.get("items") or ()),
        coverage=Coverage(
            facets=tuple(str(item) for item in coverage_payload.get("facets") or ()),
            uncovered_facets=tuple(
                str(item) for item in coverage_payload.get("uncovered_facets") or ()
            ),
            missing_roles=tuple(
                str(item) for item in coverage_payload.get("missing_roles") or ()
            ),
            incomplete_reasons=tuple(
                str(item) for item in coverage_payload.get("incomplete_reasons") or ()
            ),
            comparison_missing=tuple(
                str(item) for item in coverage_payload.get("comparison_missing") or ()
            ),
        ),
        budget=dict(payload.get("budget") or {}),
        trace=tuple(dict(step) for step in payload.get("trace") or ()),
        fingerprint=str(payload.get("fingerprint") or ""),
        schema_version=str(payload.get("schema_version") or "pace-kb-v1"),
        evidence_block=str(payload.get("evidence_block") or ""),
    )


class HttpPaceKbClient:
    """Small version-tolerant client for PACE's HTTP service boundary.

    The server is expected to expose ``POST /v1/search`` and ``/v1/verify`` and
    ``GET /v1/read?anchor_id=...``.  This client performs one request per call
    and does not implement retries; the ReMe host owns scheduling.
    """

    def __init__(self, base_url: str, *, timeout: float = 30.0) -> None:
        self.base_url = str(base_url).rstrip("/")
        if not self.base_url:
            raise ValueError("base_url must not be empty")
        self.timeout = float(timeout)
        if self.timeout <= 0:
            raise ValueError("timeout must be positive")

    def _post(self, path: str, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"PACE KB HTTP {exc.code}: {detail}") from exc
        decoded = json.loads(body)
        if not isinstance(decoded, Mapping):
            raise ValueError("PACE KB response must be a JSON object")
        return decoded

    def search(self, request: SearchRequest) -> SearchResponse:
        return _search_response_from_dict(self._post("/v1/search", request.as_dict()))

    def verify(self, request: VerifyRequest) -> VerifyResponse:
        payload = {
            "answer": request.answer,
            "items": [item.as_dict() for item in request.items],
            "as_of_year": request.as_of_year,
            "safety_verdict": dict(request.safety_verdict) if request.safety_verdict else None,
            "safety_required": request.safety_required,
        }
        response = self._post("/v1/verify", payload)
        if type(response.get("publishable")) is not bool:
            raise ValueError("PACE verify publishable must be a boolean")
        return VerifyResponse(
            citations=dict(response.get("citations") or {}),
            version=dict(response.get("version") or {}),
            safety=dict(response.get("safety") or {}),
            publishable=response["publishable"],
            semantic_support=str(response.get("semantic_support") or "unverified"),
            claim_binding=dict(response.get("claim_binding") or {}),
        )

    def read(self, anchor_id: int) -> ReadResponse:
        with urllib.request.urlopen(
            f"{self.base_url}/v1/read?anchor_id={int(anchor_id)}", timeout=self.timeout
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if not isinstance(payload, Mapping):
            raise ValueError("PACE KB read response must be a JSON object")
        return ReadResponse(
            anchor_id=int(payload["anchor_id"]),
            source_id=str(payload["source_id"]),
            page_start=int(payload["page_start"]),
            page_end=int(payload["page_end"]),
            char_start=int(payload["char_start"]),
            char_end=int(payload["char_end"]),
            text_sha256=str(payload["text_sha256"]),
            text=str(payload["text"]),
        )

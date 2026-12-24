"""Optional stdlib HTTP adapter for the PACE knowledge-base service.

This module is not imported by ``prenatal_rag.service.__init__``; importing the
core service never starts a server or requires an HTTP dependency.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.conditions.phenopacket import (
    parse_phenopacket,
)
from prenatal_rag.conditions.schema import GaWindow
from prenatal_rag.evidence.joint_selection import (
    OPTIMIZATION_BASELINE,
    ComparisonRequirement,
    count_text_tokens,
)
from prenatal_rag.evidence.metadata import MetadataIndex
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.retrieval.bm25 import Bm25Index
from prenatal_rag.retrieval.bridge import OverlapBridge
from prenatal_rag.retrieval.graph import LightRagChunkGraph
from prenatal_rag.retrieval.vectors import VectorIndex
from prenatal_rag.service.contracts import (
    DEFAULT_CANDIDATE_LIMIT,
    SearchRequest,
    VerifyRequest,
    item_from_dict,
)
from prenatal_rag.service.read import read_anchor
from prenatal_rag.service.search import search
from prenatal_rag.service.verify import verify

__all__ = ["PaceKbHttpService", "serve"]


PHENOPACKET_TOP_LEVEL_FIELDS = (
    "id",
    "subject",
    "phenotypicFeatures",
    "measurements",
    "biosamples",
    "interpretations",
    "diseases",
    "medicalActions",
    "files",
    "metaData",
)

# Official protobuf JSON parsers accept both lowerCamelCase and the original
# proto field names; keep all aliases mapped to canonical v2 top-level keys.
PHENOPACKET_TOP_LEVEL_ALIASES = {
    "phenotypic_features": "phenotypicFeatures",
    "medical_actions": "medicalActions",
    "meta_data": "metaData",
}
_PHENOPACKET_FIELD_BY_KEY = {
    **{name: name for name in PHENOPACKET_TOP_LEVEL_FIELDS},
    **PHENOPACKET_TOP_LEVEL_ALIASES,
}

SEARCH_REQUEST_FIELDS = frozenset(
    {
        "question",
        "queries",
        "conditions",
        "k",
        "token_budget",
        "candidate_limit",
        "channels",
        "as_of_year",
        "required_roles",
        "comparison_intent",
        "comparison",
        "fragment_threshold_tokens",
        "fragment_max_tokens",
        "optimization_profile",
    }
)


def _ga_window(value: Any) -> GaWindow | None:
    if value in (None, ""):
        return None
    return GaWindow.parse(str(value))


def _comparison(payload: Any) -> ComparisonRequirement | None:
    if not isinstance(payload, Mapping):
        return None
    groups = payload.get("groups")
    if not isinstance(groups, Mapping) or not groups:
        return None
    return ComparisonRequirement(
        groups={str(group): tuple(str(side) for side in sides) for group, sides in groups.items()},
        relations_verified=bool(payload.get("relations_verified")),
        basis=str(payload.get("basis") or ""),
    )


def _search_request(payload: Mapping[str, Any]) -> SearchRequest:
    conditions_payload = payload.get("conditions") or {}
    if not isinstance(conditions_payload, Mapping):
        raise ValueError("conditions must be an object")
    if "phenopacket" in payload:
        raise ValueError(
            "GA4GH Phenopacket v2 fields must be provided at top level, "
            "not nested under phenopacket"
        )
    unknown = sorted(
        str(key)
        for key in payload
        if key not in SEARCH_REQUEST_FIELDS
        and key not in _PHENOPACKET_FIELD_BY_KEY
    )
    if unknown:
        raise ValueError(f"unknown request fields: {unknown}")
    phenopacket_fields: dict[str, Any] = {}
    seen_keys: dict[str, str] = {}
    for key, value in payload.items():
        canonical = _PHENOPACKET_FIELD_BY_KEY.get(key)
        if canonical is None:
            continue
        if canonical in seen_keys:
            raise ValueError(
                "duplicate GA4GH Phenopacket v2 top-level field: "
                f"{seen_keys[canonical]!r} and {key!r}"
            )
        seen_keys[canonical] = key
        phenopacket_fields[canonical] = value
    patient = (
        parse_phenopacket(phenopacket_fields)
        if phenopacket_fields
        else None
    )
    conditions = QueryConditions(
        gestational_age=_ga_window(conditions_payload.get("gestational_age")),
        population=frozenset(str(value) for value in conditions_payload.get("population") or ()),
        technique=frozenset(str(value) for value in conditions_payload.get("technique") or ()),
    )
    return SearchRequest(
        question=str(payload.get("question") or ""),
        queries=tuple(str(item) for item in payload.get("queries") or ()),
        conditions=conditions,
        k=int(payload.get("k") or 16),
        token_budget=int(payload.get("token_budget") or 8192),
        candidate_limit=int(payload.get("candidate_limit") or DEFAULT_CANDIDATE_LIMIT),
        channels=tuple(str(item) for item in payload.get("channels") or ("bm25", "vector")),
        as_of_year=(int(payload["as_of_year"]) if payload.get("as_of_year") is not None else None),
        required_roles=frozenset(
            EvidenceRole(str(role)) for role in payload.get("required_roles") or ("guideline",)
        ),
        comparison_intent=bool(payload.get("comparison_intent")),
        comparison=_comparison(payload.get("comparison")),
        fragment_threshold_tokens=(
            int(payload["fragment_threshold_tokens"])
            if payload.get("fragment_threshold_tokens") is not None
            else None
        ),
        fragment_max_tokens=int(payload.get("fragment_max_tokens") or 600),
        optimization_profile=str(
            payload.get("optimization_profile") or OPTIMIZATION_BASELINE
        ),
        patient=patient,
    )


@dataclass
class PaceKbHttpService:
    """Injected resources used by the optional HTTP transport."""

    store: EvidenceStore
    bm25: Bm25Index | None = None
    graph: LightRagChunkGraph | None = None
    bridge: OverlapBridge | None = None
    vectors: VectorIndex | None = None
    embed_query: Callable[[str], Sequence[float]] | None = None
    metadata: MetadataIndex | None = None
    source_roles: Callable[[str], frozenset[EvidenceRole]] | None = None
    count_tokens: Callable[[str], int] = count_text_tokens
    _local: Any = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        self._local = threading.local()
        if self.bridge is not None and not self.bridge.has_fingerprints:
            self.bridge = self.bridge.bind(self.store)

    def _request_store(self) -> EvidenceStore:
        """Open one read-only truth-store handle per serving thread."""
        store = getattr(self._local, "store", None)
        if store is None:
            store = EvidenceStore(self.store.root, read_only=True)
            self._local.store = store
        return store

    def handle_search(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        response = search(
            _search_request(payload),
            store=self._request_store(),
            bm25=self.bm25,
            graph=self.graph,
            bridge=self.bridge,
            vectors=self.vectors,
            embed_query=self.embed_query,
            metadata=self.metadata,
            source_roles=self.source_roles,
            count_tokens=self.count_tokens,
        )
        return response.as_dict()

    def handle_verify(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        items = tuple(item_from_dict(item) for item in payload.get("items") or ())
        request = VerifyRequest(
            answer=str(payload.get("answer") or ""),
            items=items,
            as_of_year=(int(payload["as_of_year"]) if payload.get("as_of_year") is not None else None),
            safety_verdict=payload.get("safety_verdict"),
            safety_required=payload.get("safety_required", True),
        )
        return verify(request, store=self._request_store()).as_dict()

    def handle_read(self, anchor_id: int) -> dict[str, Any]:
        return read_anchor(self._request_store(), anchor_id).as_dict()


def _handler(service: PaceKbHttpService) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "PaceKb/1.0"

        def _json(self, status: int, payload: Mapping[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> Mapping[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                raise ValueError("request body is empty")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, Mapping):
                raise ValueError("request body must be a JSON object")
            return payload

        def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
            path = urlparse(self.path).path
            try:
                payload = self._read_json()
                if path == "/v1/search":
                    result = service.handle_search(payload)
                elif path == "/v1/verify":
                    result = service.handle_verify(payload)
                else:
                    self._json(404, {"error": f"unknown path: {path}"})
                    return
            except Exception as exc:  # noqa: BLE001 - transport boundary
                self._json(400, {"error": f"{type(exc).__name__}: {exc}"})
                return
            self._json(200, result)

        def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
            parsed = urlparse(self.path)
            if parsed.path != "/v1/read":
                self._json(404, {"error": f"unknown path: {parsed.path}"})
                return
            values = parse_qs(parsed.query).get("anchor_id", ())
            try:
                if not values:
                    raise ValueError("anchor_id is required")
                result = service.handle_read(int(values[0]))
            except Exception as exc:  # noqa: BLE001 - transport boundary
                self._json(400, {"error": f"{type(exc).__name__}: {exc}"})
                return
            self._json(200, result)

        def log_message(self, format: str, *args: Any) -> None:
            return

    return Handler


def serve(
    service: PaceKbHttpService,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
) -> ThreadingHTTPServer:
    """Create an HTTP server; the caller owns ``serve_forever`` and shutdown."""
    return ThreadingHTTPServer((host, int(port)), _handler(service))

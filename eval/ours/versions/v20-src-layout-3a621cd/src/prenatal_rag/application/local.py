"""Local PACE knowledge base with reusable retrieval indices."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from prenatal_rag.evidence.joint_selection import count_text_tokens
from prenatal_rag.evidence.metadata import MetadataIndex
from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.retrieval.bm25 import Bm25Index
from prenatal_rag.retrieval.bridge import OverlapBridge
from prenatal_rag.retrieval.graph import LightRagChunkGraph
from prenatal_rag.retrieval.vectors import VectorIndex
from prenatal_rag.service import (
    ReadResponse,
    SearchRequest,
    SearchResponse,
    VerifyRequest,
    VerifyResponse,
    read_anchor,
    search,
    verify,
)
from prenatal_rag.service.candidates import RoleResolver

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

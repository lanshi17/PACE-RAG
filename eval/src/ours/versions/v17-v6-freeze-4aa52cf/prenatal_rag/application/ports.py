"""Small application seams following the CC-RAG ports-and-adapters layout."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from prenatal_rag.service.contracts import (
    ReadResponse,
    SearchRequest,
    SearchResponse,
    VerifyRequest,
    VerifyResponse,
)


class KnowledgeBase(Protocol):
    """Truth-store application port; implementations may be local or HTTP."""

    def search(self, request: SearchRequest) -> SearchResponse: ...

    def verify(self, request: VerifyRequest) -> VerifyResponse: ...

    def read(self, anchor_id: int) -> ReadResponse: ...


class Generator(Protocol):
    """Model gateway seam. The KB and context optimizer never call a model."""

    def __call__(self, system: str, user: str) -> str | Mapping[str, Any]: ...

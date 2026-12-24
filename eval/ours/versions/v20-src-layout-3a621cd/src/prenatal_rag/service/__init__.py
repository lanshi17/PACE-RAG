"""PACE knowledge-base service boundary (no ReMe, no LLM, no transport).

The package exposes transport-neutral request/response contracts plus
in-process implementations.  An HTTP adapter can be layered on top later;
importing this package must not require a network client.
"""

from __future__ import annotations

from prenatal_rag.service.candidates import RoleResolver, build_joint_candidates
from prenatal_rag.service.contracts import (
    DEFAULT_CANDIDATE_LIMIT,
    DEFAULT_CHANNELS,
    DEFAULT_REQUIRED_ROLES,
    SCHEMA_VERSION,
    Coverage,
    ReadResponse,
    SearchRequest,
    SearchResponse,
    VerifyRequest,
    VerifyResponse,
    item_from_dict,
)
from prenatal_rag.service.read import read_anchor
from prenatal_rag.service.search import RetrievalConfigurationError, search
from prenatal_rag.service.verify import verify

__all__ = [
    "SCHEMA_VERSION",
    "DEFAULT_REQUIRED_ROLES",
    "DEFAULT_CHANNELS",
    "DEFAULT_CANDIDATE_LIMIT",
    "item_from_dict",
    "SearchRequest",
    "SearchResponse",
    "Coverage",
    "VerifyRequest",
    "VerifyResponse",
    "ReadResponse",
    "RoleResolver",
    "build_joint_candidates",
    "search",
    "RetrievalConfigurationError",
    "verify",
    "read_anchor",
]

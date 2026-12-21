"""Single source of frozen experiment policy constants.

Runtime, protocol audit, and execution-gate code import these values instead
of restating literals in multiple layers.
"""

from __future__ import annotations

from typing import Any

FIXED_RRF_K = 60
FIXED_CANDIDATE_LIMIT = 8
MANDATORY_REME = False
PRODUCTION_READY = False
PROMOTION_REQUIRES_SEMANTIC_REVIEW = True

# Only version 1 artifacts used the retired orchestration layer.
LEGACY_V1_POLICY = {
    "rrf_k": 60, "candidate_limit": 8, "mandatory_reme": True, "production_ready": False,
}

FROZEN_POLICY: dict[str, Any] = {
    "qa_framework": "pace_native",
    "rrf_k": FIXED_RRF_K,
    "candidate_limit": FIXED_CANDIDATE_LIMIT,
    "mandatory_reme": MANDATORY_REME,
    "production_ready": PRODUCTION_READY,
}

# Backwards-compatible name used by the protocol contract audit.
REQUIRED_FIXED_POLICY: dict[str, Any] = FROZEN_POLICY


def frozen_policy() -> dict[str, Any]:
    return dict(FROZEN_POLICY)

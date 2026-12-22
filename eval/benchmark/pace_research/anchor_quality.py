"""Compatibility import for the service's gold-blind anchor-quality heuristic.

The classifier remains a text-shape heuristic rather than expert-reviewed
section metadata; see ``prenatal_rag.evidence.anchor_quality`` for the policy.
"""

from prenatal_rag.evidence.anchor_quality import (
    REFERENCE_ONLY_POLICY_VERSION,
    is_reference_only_anchor,
)

__all__ = ["REFERENCE_ONLY_POLICY_VERSION", "is_reference_only_anchor"]

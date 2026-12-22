"""Experiment-design layer.

Owns frozen policy constants, protocol contracts, execution-gate planning, and
fingerprint manifests.  This layer may reference datasets by ``dataset_id``
through :mod:`benchmark.datasets`; it must not import the evaluation engine or
PACE runtime/adapter modules.
"""

from benchmark.experiment.policy import (
    FIXED_CANDIDATE_LIMIT,
    FIXED_RRF_K,
    FROZEN_POLICY,
    MANDATORY_REME,
    PRODUCTION_READY,
    REQUIRED_FIXED_POLICY,
    frozen_policy,
)

__all__ = [
    "FIXED_CANDIDATE_LIMIT",
    "FIXED_RRF_K",
    "FROZEN_POLICY",
    "MANDATORY_REME",
    "PRODUCTION_READY",
    "REQUIRED_FIXED_POLICY",
    "frozen_policy",
]

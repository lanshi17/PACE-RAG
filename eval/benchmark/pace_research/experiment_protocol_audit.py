"""Compatibility shim: experiment protocol audit moved to benchmark.experiment."""

from benchmark.experiment.protocol import (
    ALLOWED_DATA_STATUSES,
    ALLOWED_METRIC_CLASSES,
    ALLOWED_REGISTRATION_STATES,
    ALLOWED_REVIEW_STATES,
    REQUIRED_FIXED_POLICY,
    audit_path,
    audit_protocol,
)

__all__ = [
    "ALLOWED_DATA_STATUSES",
    "ALLOWED_METRIC_CLASSES",
    "ALLOWED_REGISTRATION_STATES",
    "ALLOWED_REVIEW_STATES",
    "REQUIRED_FIXED_POLICY",
    "audit_path",
    "audit_protocol",
]

"""Compatibility shim: transport observation moved to benchmark.evaluation."""

from benchmark.evaluation.transport import (
    TRANSPORT_ERROR_TYPES,
    HttpObservation,
    ObservationSink,
    classify_send_state,
    exception_chain,
)

__all__ = [
    "TRANSPORT_ERROR_TYPES",
    "HttpObservation",
    "ObservationSink",
    "classify_send_state",
    "exception_chain",
]

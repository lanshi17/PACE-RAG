"""Compatibility shim: scoring bridge moved to the evaluation engine.

New code must import from :mod:`benchmark.evaluation.engine`; this module keeps
historical experiment scripts and tests working unchanged.
"""

from benchmark.evaluation.engine import (
    SCORING_VERSION,
    EvaluationCase,
    evaluate_case,
    question_from_dict,
    score_generated_unit,
)

__all__ = [
    "SCORING_VERSION",
    "EvaluationCase",
    "evaluate_case",
    "question_from_dict",
    "score_generated_unit",
]

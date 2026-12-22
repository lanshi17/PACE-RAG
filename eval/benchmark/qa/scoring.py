"""Compatibility re-export for the dataset-neutral evaluation engine.

New code must import from :mod:`benchmark.evaluation`; this module remains so
existing benchmark scripts and historical result tooling keep working.
"""

from benchmark.evaluation.scoring import (
    DatasetScoringReport,
    GenerationMetrics,
    JudgeFailure,
    JudgeMetrics,
    RetrievalMetrics,
    SafetyMetrics,
    ScoringResult,
    SourceMatchMetrics,
    _compute_relevance,
    _equivalent_source_set,
    _is_safety_question,
    _normalise_score,
    _safety_score_from_verdict,
    _split_statements,
    _tokenize,
    _usable_safety_verdict,
    compute_answer_correctness,
    compute_completeness,
    compute_faithfulness,
    compute_retrieval_metrics,
    compute_safety_score,
    compute_source_match,
    score_question,
)

__all__ = [
    "DatasetScoringReport",
    "GenerationMetrics",
    "JudgeFailure",
    "JudgeMetrics",
    "RetrievalMetrics",
    "SafetyMetrics",
    "ScoringResult",
    "SourceMatchMetrics",
    "compute_answer_correctness",
    "compute_completeness",
    "compute_faithfulness",
    "compute_retrieval_metrics",
    "compute_safety_score",
    "compute_source_match",
    "score_question",
]

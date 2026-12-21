"""Evaluation engine layer.

Owns scoring math, scoring configuration, judge-call plumbing, and pure answer
text helpers.  It must not load datasets, read experiment protocols, or import
PACE runtime/adapter modules.
"""

from benchmark.evaluation.config import (
    DEFAULT_GENERATION_WEIGHTS,
    DEFAULT_SCORING_CONFIG,
    DEFAULT_SOURCE_MATCH_MODE,
    ScoringPolicy,
    load_scoring_options,
    load_scoring_policy,
)
from benchmark.evaluation.contracts import (
    EvaluationCase,
    GoldSourceRef,
    ScoringQuestion,
)
from benchmark.evaluation.scoring import (
    DatasetScoringReport,
    GenerationMetrics,
    JudgeFailure,
    JudgeMetrics,
    RetrievalMetrics,
    SafetyMetrics,
    ScoringResult,
    SourceMatchMetrics,
    compute_answer_correctness,
    compute_completeness,
    compute_faithfulness,
    compute_retrieval_metrics,
    compute_safety_score,
    compute_source_match,
    score_question,
)
from benchmark.evaluation.text import safety_actions, supported_statements

__all__ = [
    "DEFAULT_GENERATION_WEIGHTS",
    "DEFAULT_SCORING_CONFIG",
    "DEFAULT_SOURCE_MATCH_MODE",
    "ScoringPolicy",
    "load_scoring_options",
    "load_scoring_policy",
    "EvaluationCase",
    "GoldSourceRef",
    "ScoringQuestion",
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
    "safety_actions",
    "supported_statements",
]


def __getattr__(name: str):
    # Lazy import avoids package-initialization cycles with benchmark.qa.
    if name in {"SCORING_VERSION", "evaluate_case", "question_from_dict", "score_generated_unit"}:
        from benchmark.evaluation import engine

        return getattr(engine, name)
    raise AttributeError(name)

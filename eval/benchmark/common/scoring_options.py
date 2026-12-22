"""Compatibility re-export for evaluation-engine scoring options."""

from benchmark.evaluation.config import (
    DEFAULT_SCORING_CONFIG,
    DEFAULT_SOURCE_MATCH_MODE,
    load_scoring_options,
)

__all__ = [
    "DEFAULT_SCORING_CONFIG",
    "DEFAULT_SOURCE_MATCH_MODE",
    "load_scoring_options",
]

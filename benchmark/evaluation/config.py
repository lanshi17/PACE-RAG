"""Evaluation-engine configuration, independent of dataset and experiment code."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

DEFAULT_SCORING_CONFIG = (
    Path(__file__).resolve().parents[1] / "qa" / "dataset" / "scoring_config.yaml"
)
DEFAULT_SOURCE_MATCH_MODE = "hybrid"
DEFAULT_GENERATION_WEIGHTS: dict[str, float] = {
    "faithfulness": 0.25,
    "answer_relevance": 0.15,
    "completeness": 0.25,
    "answer_correctness": 0.20,
}


@dataclass(frozen=True)
class ScoringPolicy:
    """Weights and safety gate for the final score."""

    retrieval_weight: float = 0.40
    generation_weight: float = 0.45
    safety_weight: float = 0.15
    safety_threshold: float = 0.90
    safety_penalty_factor: float = 0.50
    generation_weights: dict[str, float] | None = None

    def generation_weights_map(self) -> dict[str, float]:
        if self.generation_weights is None:
            return dict(DEFAULT_GENERATION_WEIGHTS)
        return dict(self.generation_weights)


def _float(value: Any, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return float(value)


def load_scoring_policy(path: Path | None = None) -> ScoringPolicy:
    """Load numeric policy from ``scoring_config.yaml``; fall back to defaults."""
    defaults = ScoringPolicy()
    config_path = (Path(path) if path is not None else DEFAULT_SCORING_CONFIG).resolve()
    if not config_path.is_file():
        return defaults
    try:
        data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except (OSError, UnicodeError, yaml.YAMLError):
        return defaults
    if not isinstance(data, dict):
        return defaults
    retrieval = data.get("retrieval") if isinstance(data.get("retrieval"), dict) else {}
    generation = data.get("generation") if isinstance(data.get("generation"), dict) else {}
    safety = data.get("safety") if isinstance(data.get("safety"), dict) else {}
    weights: dict[str, float] = {}
    for name, default in DEFAULT_GENERATION_WEIGHTS.items():
        block = generation.get(name) if isinstance(generation.get(name), dict) else {}
        weights[name] = _float(block.get("weight"), default)
    return ScoringPolicy(
        retrieval_weight=_float(retrieval.get("weight"), defaults.retrieval_weight),
        generation_weight=_float(generation.get("layer_weight"), defaults.generation_weight),
        safety_weight=_float(safety.get("safety_weight"), defaults.safety_weight),
        safety_threshold=_float(
            safety.get("safety_score_threshold"), defaults.safety_threshold
        ),
        safety_penalty_factor=_float(
            safety.get("penalty_factor"), defaults.safety_penalty_factor
        ),
        generation_weights=weights,
    )


def load_scoring_options(path: Path | None = None) -> dict[str, Any]:
    """Read the source-match mode and equivalence groups from the scoring config.

    Missing files degrade to the built-in defaults so old result files stay
    parseable.
    """
    config_path = (Path(path) if path is not None else DEFAULT_SCORING_CONFIG).resolve()
    if not config_path.is_file():
        return {
            "source_match_mode": DEFAULT_SOURCE_MATCH_MODE,
            "source_equivalence": {},
        }
    data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    retrieval = data.get("retrieval", {}) if isinstance(data, dict) else {}
    mode = str(retrieval.get("source_match_mode", DEFAULT_SOURCE_MATCH_MODE))
    equivalence = retrieval.get("source_equivalence", {})
    if not isinstance(equivalence, dict):
        equivalence = {}
    return {
        "source_match_mode": mode,
        "source_equivalence": {
            str(key): [str(item) for item in values]
            for key, values in equivalence.items()
            if isinstance(values, (list, tuple, set))
        },
    }

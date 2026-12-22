"""Fail-closed protocol gate for eventual PACE/ReMe answer pairing."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

REQUIRED_KEYS = (
    "dataset_sha256",
    "question_ids_sha256",
    "generation_model",
    "judge_model",
    "generation_prompt_version",
    "generation_prompt_versions",
    "judge_mode",
    "judge_reasoning_effort",
    "token_budget",
    "tokenizer",
    "provider",
    "route",
    "pricing_sha256",
    "context_renderer_version",
    "generation_max_output_tokens",
    "judge_max_output_tokens",
    "safety_max_output_tokens",
    "request_timeout_seconds",
    "generation_system_prompt_sha256",
    "generation_system_prompt_sha256_by_system",
    "judge_system_prompt_sha256",
    "safety_system_prompt_sha256",
)


class PairingGateError(ValueError):
    """Raised before generation when paired conditions are incomplete."""


def validate_paired_protocol(pace: Mapping[str, Any], reme: Mapping[str, Any]) -> dict[str, Any]:
    """Require equal, fully bound conditions for answer-level comparison."""
    missing: dict[str, list[str]] = {}
    mismatches: dict[str, dict[str, Any]] = {}
    for side, spec in (("PACE", pace), ("ReMe", reme)):
        missing[side] = [key for key in REQUIRED_KEYS if spec.get(key) in (None, "")]
    for key in REQUIRED_KEYS:
        if pace.get(key) != reme.get(key):
            mismatches[key] = {"PACE": pace.get(key), "ReMe": reme.get(key)}
    if any(missing.values()) or mismatches:
        raise PairingGateError(
            f"paired answer gate rejected: missing={missing}; mismatches={mismatches}"
        )
    return {
        "status": "paired_protocol_valid",
        "required_keys": list(REQUIRED_KEYS),
        "conditions": {key: pace[key] for key in REQUIRED_KEYS},
    }

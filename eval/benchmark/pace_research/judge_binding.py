"""Content-addressed bindings for paired-answer Judge inputs.

The benchmark result intentionally does not duplicate the full evidence
context or Judge prompts in every result row.  This module records a small,
independently recomputable descriptor instead: hashes and UTF-8 byte lengths
of the three logical inputs and the actual system/user prompts, plus the
renderer version.  ``judge_input_binding_sha256`` is the digest of that
descriptor.  The pre-existing ``judge_input_sha256`` semantics remain the
digest of the canonical question/answer/context payload.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

JUDGE_INPUT_BINDING_SCHEMA = "pace-judge-input-binding-v1"


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def canonical_judge_payload(question: str, answer: str, context: str) -> str:
    """Return the stable serialized payload used for forensic hashing."""
    return _canonical_json({"question": question, "answer": answer, "context": context})


def build_judge_input_binding(
    *, question: str, answer: str, context: str, context_renderer_version: str,
    system_prompt: str | None = None, user_prompt: str | None = None,
) -> dict[str, Any]:
    """Build the descriptor and both related digests for one Judge call."""
    question = str(question)
    answer = str(answer)
    context = str(context)
    # The fallback keeps the helper useful for deterministic unit fixtures;
    # production calls always pass the exact prompts sent to the Judge.
    system_prompt = str(system_prompt or "")
    user_prompt = str(user_prompt or canonical_judge_payload(question, answer, context))
    descriptor: dict[str, Any] = {
        "schema_version": JUDGE_INPUT_BINDING_SCHEMA,
        "question_sha256": _sha256_text(question),
        "answer_sha256": _sha256_text(answer),
        "context_sha256": _sha256_text(context),
        "question_utf8_bytes": len(question.encode("utf-8")),
        "answer_utf8_bytes": len(answer.encode("utf-8")),
        "context_utf8_bytes": len(context.encode("utf-8")),
        "judge_system_prompt_sha256": _sha256_text(system_prompt),
        "judge_user_prompt_sha256": _sha256_text(user_prompt),
        "judge_system_prompt_utf8_bytes": len(system_prompt.encode("utf-8")),
        "judge_user_prompt_utf8_bytes": len(user_prompt.encode("utf-8")),
        "judge_messages_sha256": _sha256_text(_canonical_json({"system": system_prompt, "user": user_prompt})),
        "context_renderer_version": str(context_renderer_version),
    }
    return {
        "binding": descriptor,
        "judge_input_sha256": _sha256_text(canonical_judge_payload(question, answer, context)),
        "judge_input_binding_sha256": _sha256_text(_canonical_json(descriptor)),
    }


def recompute_binding_digest(binding: Mapping[str, Any]) -> str:
    """Recompute a descriptor digest without access to the full context text."""
    return _sha256_text(_canonical_json(dict(binding)))


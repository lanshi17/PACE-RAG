"""ReMe SDK tool-history compaction with a protected PACE evidence message.

The caller owns durable recovery of ``source_refs`` and supplies the actual
ReMe decision model. No network or model provider is configured here.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from typing import Any


class ReMeCompactionError(RuntimeError):
    """A ReMe proposal cannot safely be applied by the host."""


def protected_user_message(text: str) -> dict[str, Any]:
    """Build the exact user message included in counting and generation."""
    return {"id": "pace-protected-current-evidence", "role": "user", "content": [{"type": "text", "text": text}]}


def create_reme_compaction_step(*, decision_model: Any, token_counter: Any) -> Any:
    """Instantiate the real ReMe step; the host must install a compatible SDK."""
    try:
        from reme.steps.compaction import CompactContextStep
    except ImportError as exc:
        raise ReMeCompactionError(
            "ReMe compaction SDK or one of its dependencies is unavailable; "
            "install the project's reme extra with a compatible ReMe 0.4.2.3 distribution"
        ) from exc

    return CompactContextStep(as_decision_model=decision_model, token_counter=token_counter)


def _preview(text: str, ref: str, limit: int) -> str:
    if len(text) <= limit:
        excerpt = text
    elif limit < 3:
        excerpt = text[:limit]
    else:
        available = limit - 3
        head = (available + 1) // 2
        tail = available - head
        excerpt = text[:head] + "\n…\n" + (text[-tail:] if tail else "")
    return excerpt + f"\n[Compacted output. Recover from: {ref}]"


async def compact_history(
    *,
    step: Any,
    history: Sequence[Mapping[str, Any]],
    question: str,
    evidence_block: str,
    source_refs: Mapping[str, str],
    recover_source: Callable[[str], str],
    eligible_tool_names: Sequence[str],
    max_output_tokens: int,
    token_counter: Any,
    audit: dict[str, Any] | None = None,
    preview_chars: int = 300,
    rendered_user_message: str | None = None,
) -> list[dict[str, Any]]:
    """Apply safe ReMe previews to history while preserving current PACE evidence.

    ``step`` is a real ReMe CompactContextStep constructed by the factory.
    Reject unexpected mutations, absent recovery references and missed budgets.
    The caller must count the complete downstream model input via the step's
    token counter. Each changed tool result is recovered and compared with
    the original before the proposal is accepted.
    """
    if not question.strip() or not evidence_block.strip():
        raise ValueError("question and evidence_block must not be empty")
    if type(max_output_tokens) is not int or max_output_tokens <= 0 or type(preview_chars) is not int or preview_chars < 0:
        raise ValueError("invalid token or preview budget")
    original = deepcopy(list(history))
    marker = "pace-protected-current-evidence"
    if any(message.get("id") == marker for message in original):
        raise ValueError("reserved PACE message ID already exists")
    protected = protected_user_message(
        rendered_user_message if rendered_user_message is not None
        else f"Question: {question}\nEvidence:\n{evidence_block}"
    )
    snapshot = [*original, protected]
    response = await step(
        messages=deepcopy(snapshot),
        goal=question,
        source_refs=dict(source_refs),
        protected_message_ids=[marker],
        eligible_tool_names=list(eligible_tool_names),
        options={"max_output_tokens": max_output_tokens, "preview_chars": preview_chars},
    )
    if getattr(response, "success", False) is not True:
        raise ReMeCompactionError("ReMe compaction failed")
    result = getattr(response, "answer", None)
    if not isinstance(result, Mapping) or result.get("schema_version") != 2 or result.get("budget_met") is not True:
        raise ReMeCompactionError("ReMe did not produce a budget-compliant proposal")
    proposed = result.get("messages")
    if not isinstance(proposed, list) or len(proposed) != len(snapshot) or proposed[-1] != protected:
        raise ReMeCompactionError("ReMe changed protected PACE evidence or message structure")
    count_input = deepcopy(proposed)
    counted = token_counter(count_input)
    if count_input != proposed:
        raise ReMeCompactionError("token counter modified the proposed messages")
    if type(counted) is not int or not 0 <= counted <= max_output_tokens:
        raise ReMeCompactionError("proposed history exceeds the host token budget")
    calls: dict[str, list[dict[str, Any]]] = {}
    outputs: dict[str, int] = {}
    for message in original:
        for block in message.get("content", []):
            if block.get("type") == "tool_call":
                calls.setdefault(block.get("id"), []).append(block)
            elif block.get("type") == "tool_result":
                outputs[block.get("id")] = outputs.get(block.get("id"), 0) + 1
    for before, after in zip(original, proposed[:-1], strict=True):
        if not isinstance(after, dict) or before.keys() != after.keys():
            raise ReMeCompactionError("ReMe changed a history message")
        before_rest, after_rest = dict(before), dict(after)
        old_blocks, new_blocks = before_rest.pop("content", None), after_rest.pop("content", None)
        if before_rest != after_rest or not isinstance(old_blocks, list) or not isinstance(new_blocks, list) or len(old_blocks) != len(new_blocks):
            raise ReMeCompactionError("ReMe changed history structure")
        for old, new in zip(old_blocks, new_blocks, strict=True):
            if old == new:
                continue
            if not isinstance(old, dict) or not isinstance(new, dict):
                raise ReMeCompactionError("ReMe changed a non-tool block")
            old_other, new_other = dict(old), dict(new)
            old_output, new_output = old_other.pop("output", None), new_other.pop("output", None)
            call_id = old.get("id")
            call_list = calls.get(call_id, [])
            ref = source_refs.get(call_id)
            if not (old_other == new_other and old.get("type") == "tool_result" and old.get("state") == "success" and isinstance(old_output, str) and isinstance(ref, str) and ref.strip() and outputs.get(call_id) == 1 and len(call_list) == 1 and call_list[0].get("name") == old.get("name") and old.get("name") in eligible_tool_names and call_list[0].get("state") == "finished" and new_output == _preview(old_output, ref, preview_chars) and len(new_output) < len(old_output)):
                raise ReMeCompactionError("ReMe proposed an unsafe history change")
            try:
                recovered = recover_source(ref)
            except Exception as exc:
                raise ReMeCompactionError("could not recover compacted tool result") from exc
            if not isinstance(recovered, str) or recovered != old_output:
                raise ReMeCompactionError("recovered tool result differs from original")
    if audit is not None:
        audit.update({
            "schema_version": result.get("schema_version"),
            "changed": result.get("changed"),
            "reason": result.get("reason"),
            "budget_met": result.get("budget_met"),
            "host_input_tokens": counted,
            "stats": deepcopy(result.get("stats", {})),
            "decisions": [
                {
                    key: value
                    for key, value in decision.items()
                    if key in {"id", "call_id", "action", "reason", "probability", "source_ref"}
                }
                for decision in result.get("decisions", [])
                if isinstance(decision, Mapping)
            ],
        })
    return deepcopy(proposed[:-1])

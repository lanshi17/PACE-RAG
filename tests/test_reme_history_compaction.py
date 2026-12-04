import asyncio
import builtins
from copy import deepcopy
from types import SimpleNamespace

import pytest

from reme_pace_adapter.history_compaction import (
    ReMeCompactionError,
    _preview,
    compact_history,
    create_reme_compaction_step,
)


def test_missing_sdk_error_explains_installation(monkeypatch):
    real_import = builtins.__import__

    def missing_sdk(name, *args, **kwargs):
        if name == "reme.steps.compaction":
            raise ModuleNotFoundError("no ReMe")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing_sdk)
    with pytest.raises(ReMeCompactionError, match="reme extra"):
        create_reme_compaction_step(decision_model=object(), token_counter=lambda messages: 1)


def test_preview_requires_exact_recoverable_original():
    original = "HEAD" + "x" * 400 + "TAIL"
    history = [{"role": "assistant", "content": [
        {"type": "tool_call", "id": "c", "name": "read", "input": "{}", "state": "finished"},
        {"type": "tool_result", "id": "c", "name": "read", "output": original, "state": "success"},
    ]}]

    async def step(**kwargs):
        messages = deepcopy(kwargs["messages"])
        messages[0]["content"][1]["output"] = _preview(original, "archive/c", 20)
        return SimpleNamespace(success=True, answer={"schema_version": 2, "budget_met": True, "messages": messages})

    async def run(recover, audit=None):
        return await compact_history(
            step=step, history=history, question="question", evidence_block="[E1] evidence",
            source_refs={"c": "archive/c"}, recover_source=recover, eligible_tool_names=["read"],
            max_output_tokens=1000, token_counter=lambda messages: 1, preview_chars=20, audit=audit,
        )

    assert "Recover from: archive/c" in asyncio.run(run(lambda ref: original))[0]["content"][1]["output"]
    rejected_audit = {}
    with pytest.raises(ReMeCompactionError, match="differs from original"):
        asyncio.run(run(lambda ref: "different content", rejected_audit))
    assert rejected_audit == {}
    with pytest.raises(ReMeCompactionError, match="could not recover"):
        asyncio.run(run(lambda ref: {}[ref]))


def test_rejected_proposal_does_not_publish_success_audit():
    audit = {"existing": "preserved"}

    async def step(**kwargs):
        return SimpleNamespace(success=True, answer={
            "schema_version": 2, "budget_met": True, "changed": False,
            "reason": "no_change", "messages": kwargs["messages"],
        })

    with pytest.raises(ReMeCompactionError, match="exceeds"):
        asyncio.run(compact_history(
            step=step, history=[], question="question", evidence_block="[E1] evidence",
            source_refs={}, recover_source=lambda ref: "", eligible_tool_names=[],
            max_output_tokens=10, token_counter=lambda messages: 11, audit=audit,
        ))
    assert audit == {"existing": "preserved"}


def test_token_counter_cannot_mutate_protected_message():
    async def step(**kwargs):
        return SimpleNamespace(success=True, answer={
            "schema_version": 2, "budget_met": True, "messages": kwargs["messages"],
        })

    def mutating_counter(messages):
        messages[-1]["content"][0]["text"] = "tampered evidence"
        return 1

    with pytest.raises(ReMeCompactionError, match="token counter.*modified"):
        asyncio.run(compact_history(
            step=step, history=[], question="question", evidence_block="[E1] evidence",
            source_refs={}, recover_source=lambda ref: "", eligible_tool_names=[],
            max_output_tokens=10, token_counter=mutating_counter,
        ))


def test_rejects_modified_evidence_and_false_budget_claim():
    async def run(mutation):
        async def step(**kwargs):
            messages = deepcopy(kwargs["messages"])
            if mutation == "evidence":
                messages[-1]["content"][0]["text"] = "altered evidence"
            return SimpleNamespace(success=True, answer={"schema_version": 2, "budget_met": True, "messages": messages})

        await compact_history(
            step=step, history=[], question="question", evidence_block="[E1] exact evidence",
            source_refs={}, recover_source=lambda ref: "", eligible_tool_names=[], max_output_tokens=10,
            token_counter=(lambda messages: 11 if mutation == "budget" else 1),
        )

    for mutation in ("evidence", "budget"):
        with pytest.raises(ReMeCompactionError):
            asyncio.run(run(mutation))


def test_rejects_arbitrary_history_rewrite():
    async def step(**kwargs):
        messages = deepcopy(kwargs["messages"])
        messages[0]["content"][0]["text"] = "changed"
        return SimpleNamespace(success=True, answer={"schema_version": 2, "budget_met": True, "messages": messages})

    with pytest.raises(ReMeCompactionError):
        asyncio.run(compact_history(
            step=step, history=[{"role": "user", "content": [{"type": "text", "text": "original"}]}],
            question="question", evidence_block="[E1] exact evidence", source_refs={}, recover_source=lambda ref: "",
            eligible_tool_names=[], max_output_tokens=10, token_counter=lambda messages: 1,
        ))

"""Minimal ReMe-side QA pipeline over the PACE knowledge-base service.

The host owns the model call; this module only performs search, prompt
construction, answer publication gating, and leaves memory/session state to
ReMe.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from prenatal_rag.application import AnswerWorkflow
from prenatal_rag.application.answer import extract_generated_answer
from prenatal_rag.service import SearchRequest, SearchResponse

from reme_pace_adapter.client import PaceKbClient
from reme_pace_adapter.context import ReMeContextOptimizer
from reme_pace_adapter.gate import (
    PublicationDecision,
    coverage_publication_block_reason,
    verify_and_decide,
)
from reme_pace_adapter.history_compaction import (
    compact_history,
    create_reme_compaction_step,
    protected_user_message,
)
from reme_pace_adapter.prompt import generation_messages

__all__ = [
    "QaResult", "HistoryQaResult", "create_answer_workflow", "create_local_experiment_workflow",
    "run_qa", "run_qa_with_reme", "run_qa_local_experiment",
]

GenerateFn = Callable[[str, str], str | Mapping[str, Any]]


def create_local_experiment_workflow(client: PaceKbClient) -> AnswerWorkflow:
    """Build the explicitly local, non-ReMe experiment workflow."""
    return AnswerWorkflow(
        client,
        optimize_context=ReMeContextOptimizer().optimize_response,
        render_prompt=generation_messages,
        publication_check=coverage_publication_block_reason,
    )


def create_answer_workflow(client: PaceKbClient) -> AnswerWorkflow:
    """Reject the old factory, which cannot enforce the required ReMe step."""
    raise RuntimeError(
        "create_answer_workflow does not invoke ReMe; use async run_qa, "
        "or explicitly use create_local_experiment_workflow for local experiments"
    )


@dataclass(frozen=True)
class QaResult:
    search: SearchResponse
    system: str
    user: str
    answer: str
    decision: PublicationDecision

    @property
    def published(self) -> bool:
        return self.decision.published

    def as_dict(self) -> dict[str, Any]:
        return {
            "search": self.search.as_dict(),
            "system": self.system,
            "user": self.user,
            "answer": self.answer,
            "published": self.published,
            "gate": self.decision.as_dict(),
        }


@dataclass(frozen=True)
class HistoryQaResult:
    """QA result including the exact messages supplied to the generator."""

    search: SearchResponse
    messages: list[dict[str, Any]]
    answer: str
    decision: PublicationDecision
    compaction: Mapping[str, Any] = field(default_factory=dict)

    @property
    def published(self) -> bool:
        return self.decision.published

    def as_dict(self) -> dict[str, Any]:
        """Serialize the exact generated messages and PACE decision."""
        return {
            "search": self.search.as_dict(),
            "messages": deepcopy(self.messages),
            "answer": self.answer,
            "published": self.published,
            "gate": self.decision.as_dict(),
            "compaction": deepcopy(dict(self.compaction)),
        }


def run_qa_local_experiment(
    client: PaceKbClient,
    request: SearchRequest,
    *,
    generate: GenerateFn,
    as_of_year: int | None = None,
    safety_verdict: Mapping[str, Any] | None = None,
    safety_required: bool = True,
) -> QaResult:
    """Search PACE, optimize locally, generate, and gate via PACE.

    This entry point does not currently invoke the ReMe SDK or runtime.
    """
    response = ReMeContextOptimizer().optimize_response(client.search(request))
    system, user = generation_messages(response)
    answer = extract_generated_answer(generate(system, user))
    decision = verify_and_decide(
        client,
        answer=answer,
        search_response=response,
        as_of_year=as_of_year,
        safety_verdict=safety_verdict,
        safety_required=safety_required,
    )
    return QaResult(
        search=response,
        system=system,
        user=user,
        answer=answer,
        decision=decision,
    )


async def run_qa_with_reme(
    client: PaceKbClient,
    request: SearchRequest,
    *,
    history: Sequence[Mapping[str, Any]],
    source_refs: Mapping[str, str],
    recover_source: Callable[[str], str],
    eligible_tool_names: Sequence[str],
    decision_model: Any,
    token_counter: Callable[[list[dict[str, Any]]], int],
    max_input_tokens: int,
    generate: Callable[[list[dict[str, Any]]], Awaitable[str | Mapping[str, Any]]],
    as_of_year: int | None = None,
    safety_verdict: Mapping[str, Any] | None = None,
    safety_required: bool = True,
) -> HistoryQaResult:
    """Run QA through the real ReMe step before generation and PACE verification.

    The caller supplies a recovery function and a counter that includes the
    downstream model's framing and tool schemas. Changed results are checked
    against their recoverable originals before generation.
    """
    step = create_reme_compaction_step(decision_model=decision_model, token_counter=token_counter)
    compaction: dict[str, Any] = {}
    response = ReMeContextOptimizer().optimize_response(client.search(request))
    system, user = generation_messages(response)
    system_message = {"role": "system", "content": [{"type": "text", "text": system}]}
    compacted = await compact_history(
        step=step,
        history=[system_message, *history],
        question=response.question,
        evidence_block=response.evidence_block,
        source_refs=source_refs,
        recover_source=recover_source,
        eligible_tool_names=eligible_tool_names,
        max_output_tokens=max_input_tokens,
        token_counter=token_counter,
        rendered_user_message=user,
        audit=compaction,
    )
    messages = [*compacted, protected_user_message(user)]
    generation_input = deepcopy(messages)
    raw_answer = await generate(generation_input)
    if generation_input != messages:
        raise ValueError("generation input was modified by the generator")
    answer = extract_generated_answer(raw_answer)
    decision = verify_and_decide(
        client,
        answer=answer,
        search_response=response,
        as_of_year=as_of_year,
        safety_verdict=safety_verdict,
        safety_required=safety_required,
    )
    return HistoryQaResult(
        search=response,
        messages=messages,
        answer=answer,
        decision=decision,
        compaction=compaction,
    )


async def run_qa(
    client: PaceKbClient,
    request: SearchRequest,
    *,
    history: Sequence[Mapping[str, Any]],
    source_refs: Mapping[str, str],
    recover_source: Callable[[str], str],
    eligible_tool_names: Sequence[str],
    decision_model: Any,
    token_counter: Callable[[list[dict[str, Any]]], int],
    max_input_tokens: int,
    generate: Callable[[list[dict[str, Any]]], Awaitable[str | Mapping[str, Any]]],
    as_of_year: int | None = None,
    safety_verdict: Mapping[str, Any] | None = None,
    safety_required: bool = True,
) -> HistoryQaResult:
    """Default production entry point; always dispatches through real ReMe."""
    return await run_qa_with_reme(
        client,
        request,
        history=history,
        source_refs=source_refs,
        recover_source=recover_source,
        eligible_tool_names=eligible_tool_names,
        decision_model=decision_model,
        token_counter=token_counter,
        max_input_tokens=max_input_tokens,
        generate=generate,
        as_of_year=as_of_year,
        safety_verdict=safety_verdict,
        safety_required=safety_required,
    )

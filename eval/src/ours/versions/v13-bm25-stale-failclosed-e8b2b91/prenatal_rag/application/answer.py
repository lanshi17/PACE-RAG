"""PACE answer workflow: retrieve, render, generate, verify, publish."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from prenatal_rag.application.ports import Generator, KnowledgeBase
from prenatal_rag.service.contracts import (
    SearchRequest,
    SearchResponse,
    VerifyRequest,
    VerifyResponse,
)

PromptRenderer = Callable[[SearchResponse], tuple[str, str]]
ContextOptimizer = Callable[[SearchResponse], SearchResponse]
# Return a reason string when publication policy fails, otherwise None.
PublicationCheck = Callable[[str, SearchResponse], str | None]


def verification_block_reason(verdict: VerifyResponse, *, safety_required: bool) -> str | None:
    """Fail closed when a verification verdict cannot support publication."""
    binding = verdict.claim_binding
    if type(verdict.publishable) is not bool:
        return "verification:invalid_boolean_flags"
    if not isinstance(binding, Mapping) or not binding:
        return "claim_binding:missing_from_response"
    if type(binding.get("safe_to_publish")) is not bool:
        return "verification:invalid_boolean_flags"
    if binding.get("safe_to_publish") is not True:
        summary = binding.get("summary") or {}
        if summary.get("n_numeric_or_boundary_gaps"):
            return "claim_binding:numeric_or_boundary_support_gap"
        if summary.get("n_uncited_claims"):
            return "claim_binding:missing_citation"
        return "claim_binding:review_required"
    if not all(isinstance(field, Mapping) for field in (verdict.citations, verdict.version, verdict.safety)):
        return "verification:inconsistent_verdict"
    citation_status = verdict.citations.get("status")
    if citation_status != "mapped":
        return f"citation:{citation_status or 'unknown'}"
    version_status = verdict.version.get("status")
    if version_status in {"stale_only", "current_unavailable", "mixed_comparison"}:
        return f"version:{version_status}"
    if version_status not in {"no_superseded_citations", "unknown_relations", "no_citations"}:
        return "version:unknown_status"
    safety_status = verdict.safety.get("status")
    if safety_status in {"safety_pending", "safety_skipped", "safety_failed"}:
        if safety_required or safety_status == "safety_failed":
            return f"safety:{safety_status}"
    elif safety_status == "safety_checked":
        if verdict.safety.get("safety_passed") is not True:
            return "safety:failed"
        if verdict.safety.get("review_required") is not False:
            return "safety:review_required"
    else:
        return "safety:unknown_status"
    if verdict.publishable is not True:
        return "verification:not_publishable"
    return None


def extract_generated_answer(value: str | Mapping[str, Any]) -> str:
    """Reject incomplete or non-text generation before verification."""
    if isinstance(value, str):
        text = value
    elif isinstance(value, Mapping):
        for field, accepted in (("finish_reason", {"completed", "stop"}), ("status", {"completed"})):
            if field in value and (not isinstance(value[field], str) or value[field].casefold() not in accepted):
                raise ValueError(f"generation incomplete or invalid: {field}={value[field]!r}")
        text = value.get("text") or value.get("answer") or ""
        if not isinstance(text, str):
            raise ValueError("generator answer must be text")
    else:
        raise ValueError("generator answer must be text or a response mapping")
    if not text.strip():
        raise ValueError("generator returned an empty answer")
    return text


@dataclass(frozen=True)
class AnswerResult:
    search: SearchResponse
    system: str
    user: str
    answer: str
    verification: VerifyResponse
    publication_block_reason: str | None = None
    safety_required: bool = True

    @property
    def published(self) -> bool:
        return bool(
            self.publication_block_reason is None
            and verification_block_reason(self.verification, safety_required=self.safety_required) is None
        )


class AnswerWorkflow:
    """Deep application module hiding the complete answer lifecycle.

    The host supplies context optimization, prompt rendering, and a publication
    check separately. Production hosts must provide the ReMe optimizer and its
    coverage acknowledgement policy.
    """

    def __init__(
        self,
        kb: KnowledgeBase,
        *,
        optimize_context: ContextOptimizer,
        render_prompt: PromptRenderer,
        publication_check: PublicationCheck,
    ) -> None:
        self._kb = kb
        self._optimize_context = optimize_context
        self._render_prompt = render_prompt
        self._publication_check = publication_check

    def run(
        self,
        request: SearchRequest,
        *,
        generate: Generator,
        as_of_year: int | None = None,
        safety_verdict: Mapping[str, Any] | None = None,
        safety_required: bool = True,
    ) -> AnswerResult:
        search_response = self._optimize_context(self._kb.search(request))
        system, user = self._render_prompt(search_response)
        raw = generate(system, user)
        answer = extract_generated_answer(raw)
        verification = self._kb.verify(
            VerifyRequest(
                answer=answer,
                items=search_response.items,
                as_of_year=as_of_year,
                safety_verdict=safety_verdict,
                safety_required=safety_required,
            )
        )
        publication_block_reason = self._publication_check(answer, search_response)
        return AnswerResult(
            search_response,
            system,
            user,
            answer,
            verification,
            publication_block_reason,
            safety_required,
        )


"""Minimal ReMe-side QA pipeline over the PACE knowledge-base service.

The host owns the model call; this module only performs search, prompt
construction, answer publication gating, and leaves memory/session state to
ReMe.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from prenatal_rag.service import SearchRequest, SearchResponse

from reme_pace_adapter.client import PaceKbClient
from reme_pace_adapter.gate import PublicationDecision, verify_and_decide
from reme_pace_adapter.prompt import generation_messages

__all__ = ["QaResult", "run_qa"]

GenerateFn = Callable[[str, str], str | Mapping[str, Any]]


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


def _answer_text(value: str | Mapping[str, Any]) -> str:
    if isinstance(value, str):
        text = value
    else:
        text = str(value.get("text") or value.get("answer") or "")
    if not text.strip():
        raise ValueError("generator returned an empty answer")
    return text


def run_qa(
    client: PaceKbClient,
    request: SearchRequest,
    *,
    generate: GenerateFn,
    as_of_year: int | None = None,
    safety_verdict: Mapping[str, Any] | None = None,
    safety_required: bool = True,
) -> QaResult:
    """Search PACE, generate through the host, then gate publication via PACE."""
    response = client.search(request)
    system, user = generation_messages(response)
    answer = _answer_text(generate(system, user))
    decision = verify_and_decide(
        client,
        answer=answer,
        items=response.items,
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

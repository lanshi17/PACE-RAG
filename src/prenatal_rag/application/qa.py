"""Native PACE QA. Only a checked clinical answer carries releasable text."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, TypeAlias

from prenatal_rag.applicability import Applicability
from prenatal_rag.application.answer import extract_generated_answer, verification_block_reason
from prenatal_rag.application.coverage_ack import coverage_publication_block_reason
from prenatal_rag.application.decision import Abstained, Failed, Reason
from prenatal_rag.application.ports import Generator, KnowledgeBase
from prenatal_rag.application.prompt import generation_messages
from prenatal_rag.citation_syntax import extract_citations
from prenatal_rag.service import SearchRequest, SearchResponse, VerifyRequest, VerifyResponse


@dataclass(frozen=True, slots=True)
class ReviewRequired:
    reason: str
    verification: VerifyResponse


@dataclass(frozen=True, slots=True)
class CheckedAnswer:
    answer: str
    search: SearchResponse
    verification: VerifyResponse

    def __post_init__(self) -> None:
        reason = _block(self.answer, self.search, self.verification)
        if reason:
            raise ValueError(reason)


ClinicalDecision: TypeAlias = CheckedAnswer | ReviewRequired | Abstained | Failed
SafetyCheck: TypeAlias = Callable[[str], Mapping[str, Any]]


def _direct_indices(response: SearchResponse) -> set[int]:
    return {item.index for item in response.items
            if item.direct_support and item.applicability == Applicability.APPLICABLE.value}


def _block(answer: str, response: SearchResponse, verdict: VerifyResponse) -> str | None:
    failure = verification_block_reason(verdict, safety_required=True)
    if failure:
        return failure
    indices = set(extract_citations(answer))
    direct = _direct_indices(response)
    if not indices or not indices.issubset(direct):
        return "citation:direct_support_required"
    return coverage_publication_block_reason(answer, response)


def run_qa(
    kb: KnowledgeBase,
    request: SearchRequest,
    *,
    generate: Generator,
    check_safety: SafetyCheck | None = None,
) -> ClinicalDecision:
    """Allow supported partial answers and one correction of citation or gap format."""
    try:
        response = kb.search(request)
        if response.question.strip() != request.question.strip():
            return Failed("search", "question_mismatch")
        if not _direct_indices(response):
            return Abstained(Reason.NO_EVIDENCE)
        system, user = generation_messages(response)
    except Exception as error:
        return Failed("search", type(error).__name__)

    system += " 逐项给出证据能支持的部分并列出缺口。完全无法支持时只输出 INSUFFICIENT EVIDENCE。"
    for attempt in range(2):
        try:
            answer = extract_generated_answer(generate(system, user))
        except Exception as error:
            return Failed("generation", type(error).__name__)
        if answer.strip().upper().rstrip(".。") in {"INSUFFICIENT EVIDENCE", "证据不足", "当前证据不足"}:
            return Abstained(Reason.MODEL)
        try:
            safety = check_safety(answer) if check_safety else None
            verdict = kb.verify(VerifyRequest(
                answer=answer, items=response.items, as_of_year=request.as_of_year,
                safety_verdict=safety, safety_required=True,
            ))
            reason = _block(answer, response, verdict)
            if not reason:
                return CheckedAnswer(answer, response, verdict)
            # Never retry a negative safety, version or semantic verdict as a format issue.
            if (attempt or reason not in {"claim_binding:missing_citation", "coverage:unacknowledged_gaps",
                                         "coverage:facet_not_cited", "coverage:facet_line_not_routed"}
                    or verdict.safety.get("safety_passed") is not True
                    or verdict.safety.get("review_required") is not False
                    or verdict.version.get("status") not in {"no_superseded_citations", "unknown_relations", "no_citations"}):
                return ReviewRequired(reason, verdict)
            user += f"\n上次核验未通过（{reason}）。请重新按原始证据回答，逐行引用，明确列出未支持的部分。"
        except Exception as error:
            return Failed("verification", type(error).__name__)
    raise AssertionError("unreachable")

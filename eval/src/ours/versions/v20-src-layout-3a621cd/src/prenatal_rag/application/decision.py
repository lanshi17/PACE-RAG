"""Gold-blind decisions shared by PACE QA and the public choice benchmark."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, TypeAlias


class Reason(StrEnum):
    NO_EVIDENCE = "no_evidence"
    LOW_SCORE = "low_score"
    MODEL = "model_abstention"
    INVALID_CHOICE = "invalid_choice"
    MISSING_CITATION = "missing_citation"
    INVALID_CITATION = "invalid_citation"
    DISAGREEMENT = "disagreement"
    CONFLICT = "conflict"
    LEGACY_UNKNOWN = "legacy_unknown"


@dataclass(frozen=True, slots=True)
class Abstained:
    reason: Reason

    def __post_init__(self) -> None:
        if not isinstance(self.reason, Reason):
            raise TypeError("Expected an abstention reason")


@dataclass(frozen=True, slots=True)
class Failed:
    stage: Literal["search", "generation", "verification"]
    error: str

    def __post_init__(self) -> None:
        if self.stage not in ("search", "generation", "verification") or not self.error.strip():
            raise ValueError("Expected failure stage and error")


@dataclass(frozen=True, slots=True)
class CitedChoice:
    """Only indicates that the labels resolve within the packed evidence."""

    choice: str
    citations: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.choice.strip() or not isinstance(self.citations, tuple) or not self.citations:
            raise ValueError("A cited choice requires a key and citation IDs")
        if any(not value.strip() for value in self.citations):
            raise ValueError("Empty citation ID")


@dataclass(frozen=True, slots=True)
class ExamChoice:
    """Unverified benchmark prediction. Has no citation or publication fields."""

    choice: str

    def __post_init__(self) -> None:
        if not self.choice.strip():
            raise ValueError("Empty exam choice")


ChoiceDecision: TypeAlias = CitedChoice | ExamChoice | Abstained | Failed


class Instruction(StrEnum):
    EVIDENCE_ONLY = "evidence_only"
    CITE_IF_RELEVANT = "cite_if_relevant"
    CHOICE_ONLY = "choice_only"
    QUOTE = "quote"


class Fallback(StrEnum):
    OFF = "off"
    SINGLE = "single"
    AGREE_TWO = "agree_two"
    AGREE_THREE = "agree_three"

    @property
    def samples(self) -> int:
        return {self.OFF: 0, self.SINGLE: 1, self.AGREE_TWO: 2, self.AGREE_THREE: 3}[self]


@dataclass(frozen=True, slots=True)
class ChoicePolicy:
    instruction: Instruction = Instruction.EVIDENCE_ONLY
    score_gate: bool = True
    require_citations: bool = True
    fallback: Fallback = Fallback.OFF

    def __post_init__(self) -> None:
        if not isinstance(self.instruction, Instruction) or not isinstance(self.fallback, Fallback):
            raise TypeError("Use Instruction and Fallback enum members")
        if type(self.score_gate) is not bool or type(self.require_citations) is not bool:
            raise TypeError("Gate switches must be boolean")


_FINAL = re.compile(r"\bAnswer:\s*([^\s.]+)\.?\s*\Z", re.I)
_DECLINED = re.compile(r"(?:^|\n)\s*(?:Answer:\s*)?INSUFFICIENT EVIDENCE\.?\s*\Z", re.I)
_LABEL = re.compile(r"\[E([^\]\n]*)\]")


def parse_choice(
    raw: str, keys: Sequence[str], evidence_ids: Sequence[str], *, require_citations: bool,
) -> ChoiceDecision:
    """Interpret only exact option keys or a single explicit final answer line."""
    if not isinstance(raw, str) or not raw.strip():
        return Failed("generation", "empty_or_nontext_completion")
    if _DECLINED.search(raw):
        return Abstained(Reason.MODEL)
    match = _FINAL.search(raw)
    token = match[1] if match else raw.strip().removesuffix(".")
    options = {key.casefold(): key for key in keys}
    choice = options.get(token.casefold())
    stated = re.findall(r"(?i)\bAnswer:\s*([\w-]+)", raw)
    if not choice or len(options) != len(keys) or any(key.casefold() != token.casefold() for key in stated if key.casefold() in options):
        return Abstained(Reason.INVALID_CHOICE)
    groups = _LABEL.findall(raw)
    if any(not re.fullmatch(r"[1-9]\d*(?:,\s*E?[1-9]\d*)*", group) for group in groups):
        return Abstained(Reason.INVALID_CITATION)
    labels = [part.strip().removeprefix("E") for group in groups for part in group.split(",")]
    lookup = {str(i): cid for i, cid in enumerate(evidence_ids, 1)}
    if any(label not in lookup for label in labels):
        return Abstained(Reason.INVALID_CITATION)
    if labels:
        return CitedChoice(choice, tuple(dict.fromkeys(lookup[label] for label in labels)))
    if require_citations:
        return Abstained(Reason.MISSING_CITATION)
    return ExamChoice(choice)


def check_quote(raw: str, decision: ChoiceDecision, evidence: Sequence[str]) -> ChoiceDecision:
    """Validate a contiguous quote against the *packed* passage, not its full source."""
    if not isinstance(decision, CitedChoice):
        return decision
    match = re.fullmatch(r'\s*\[E([1-9]\d*)\]\s*([^\n]+)\n+Answer:\s*\S+\s*', raw)
    if not match or len(decision.citations) != 1:
        return Abstained(Reason.INVALID_CITATION)
    quote = match[2].strip().strip('"“”')
    index = int(match[1]) - 1
    if index >= len(evidence) or not 4 <= len(quote.split()) <= 20 or quote not in evidence[index]:
        return Abstained(Reason.INVALID_CITATION)
    return decision


def resolve_exam(
    primary: ChoiceDecision, *, fallback: Fallback, conflict: bool,
    keys: Sequence[str], generate_choice: Callable[[], str],
) -> ChoiceDecision:
    """Keep cited answers. An exam retry never inherits a rejected draft's citations."""
    if not isinstance(primary, Abstained) or fallback is Fallback.OFF:
        return primary
    if primary.reason in (Reason.NO_EVIDENCE, Reason.LOW_SCORE, Reason.INVALID_CITATION, Reason.CONFLICT):
        return primary
    if conflict:
        return Abstained(Reason.CONFLICT)
    candidate = None
    for _ in range(fallback.samples):
        vote = parse_choice(generate_choice(), keys, (), require_citations=False)
        if not isinstance(vote, ExamChoice):
            return vote
        if candidate is not None and candidate != vote:
            return Abstained(Reason.DISAGREEMENT)
        candidate = vote
    return candidate or primary

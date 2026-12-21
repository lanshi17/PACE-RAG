"""Dataset-neutral contracts consumed by the evaluation engine.

The engine only needs a question's scoring-visible fields.  Datasets may carry
more metadata; ``EvaluationCase.from_record`` ignores unrelated fields so the
engine never depends on dataset storage layout or file paths.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence, runtime_checkable


@dataclass(frozen=True)
class GoldSourceRef:
    """Minimal gold-source view used by retrieval metrics."""

    guide: str
    section: str = ""
    evidence_level: str = ""
    page: int | None = None

    @classmethod
    def from_value(cls, value: Any) -> "GoldSourceRef":
        if isinstance(value, GoldSourceRef):
            return value
        if isinstance(value, Mapping):
            page = value.get("page")
            return cls(
                guide=str(value.get("guide") or ""),
                section=str(value.get("section") or ""),
                evidence_level=str(value.get("evidence_level") or ""),
                page=page if isinstance(page, int) else None,
            )
        return cls(guide=str(getattr(value, "guide", "") or ""))


@runtime_checkable
class ScoringQuestion(Protocol):
    """Structural contract required by ``score_question``."""

    question_id: str
    question: str
    difficulty: str
    gold_answer: str
    must_have_statements: Sequence[str]
    gold_sources: Sequence[Any]
    safety_flags: Sequence[str]


@dataclass(frozen=True)
class EvaluationCase:
    """Normalized, dataset-independent scoring input."""

    question_id: str
    question: str = ""
    question_type: str = ""
    difficulty: str = ""
    rag_arch_type: str = ""
    kg_hops: int | None = None
    clinical_scenario: str = ""
    gold_answer: str = ""
    gold_entities: tuple[str, ...] = ()
    gold_relations: tuple[Any, ...] = ()
    gold_sources: tuple[GoldSourceRef, ...] = ()
    must_have_statements: tuple[str, ...] = ()
    safety_flags: tuple[str, ...] = ()
    agreement_kappa: float | None = None
    adjudicated: bool = False
    split: str | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_record(cls, payload: Mapping[str, Any]) -> "EvaluationCase":
        """Build a case from any dataset record carrying the scoring fields."""
        if "question_id" not in payload or not str(payload.get("question_id") or "").strip():
            raise ValueError("evaluation case record requires question_id")
        gs_raw = payload.get("gold_sources") or ()
        sources = tuple(GoldSourceRef.from_value(item) for item in gs_raw)
        return cls(
            question_id=str(payload["question_id"]),
            question=str(payload.get("question") or ""),
            question_type=str(payload.get("question_type") or ""),
            difficulty=str(payload.get("difficulty") or ""),
            rag_arch_type=str(payload.get("rag_arch_type") or ""),
            kg_hops=payload.get("kg_hops") if isinstance(payload.get("kg_hops"), int) else None,
            clinical_scenario=str(payload.get("clinical_scenario") or ""),
            gold_answer=str(payload.get("gold_answer") or ""),
            gold_entities=tuple(str(item) for item in (payload.get("gold_entities") or ())),
            gold_relations=tuple(payload.get("gold_relations") or ()),
            gold_sources=sources,
            must_have_statements=tuple(
                str(item) for item in (payload.get("must_have_statements") or ())
            ),
            safety_flags=tuple(str(item) for item in (payload.get("safety_flags") or ())),
            agreement_kappa=payload.get("agreement_kappa"),
            adjudicated=bool(payload.get("adjudicated") or False),
            split=payload.get("split"),
        )

    def gold_view(self) -> dict[str, Any]:
        """Fields needed by answer/safety judges."""
        return {
            "question_id": self.question_id,
            "gold_answer": self.gold_answer,
            "must_have_statements": list(self.must_have_statements),
            "safety_flags": list(self.safety_flags),
        }

    def to_record(self) -> dict[str, Any]:
        return {
            "question_id": self.question_id,
            "question": self.question,
            "question_type": self.question_type,
            "difficulty": self.difficulty,
            "rag_arch_type": self.rag_arch_type,
            "kg_hops": self.kg_hops,
            "clinical_scenario": self.clinical_scenario,
            "gold_answer": self.gold_answer,
            "gold_entities": list(self.gold_entities),
            "gold_relations": list(self.gold_relations),
            "gold_sources": [
                {
                    "guide": source.guide,
                    "section": source.section,
                    "evidence_level": source.evidence_level,
                    "page": source.page,
                }
                for source in self.gold_sources
            ],
            "must_have_statements": list(self.must_have_statements),
            "safety_flags": list(self.safety_flags),
            "agreement_kappa": self.agreement_kappa,
            "adjudicated": self.adjudicated,
            "split": self.split,
        }


def coerce_case(value: EvaluationCase | Mapping[str, Any] | ScoringQuestion) -> ScoringQuestion:
    """Accept a normalized case, a dataset record, or a legacy Question object."""
    if isinstance(value, Mapping):
        return EvaluationCase.from_record(value)
    if isinstance(value, EvaluationCase):
        return value
    return value

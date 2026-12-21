"""Generalized PACE for offline medical QA benchmark evaluation."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from math import isfinite
from typing import Any
from datetime import datetime, timezone

from prenatal_rag.application.decision import (
    Abstained, ChoiceDecision, ChoicePolicy, ExamChoice, Failed, Fallback, Instruction,
    Reason, check_quote, parse_choice, resolve_exam,
)
from benchmark.medical.data_ops.datasets import QARecord
from benchmark.medical.infra import CONTEXT_BUDGET_TOKENS, count_tokens, truncate_to_budget
from benchmark.medical.retrievers.base import RetrievalHit, _rrf_fuse
from benchmark.medical.retrievers.shared_api import SharedAPIIndex
from benchmark.medical.systems.base import RAGSystem, SystemOutput
from benchmark.medical.systems.context import pack_numbered_evidence


_RRF_K = 60
_CANDIDATE_POOL = 50
_ABSTENTION = "INSUFFICIENT EVIDENCE"
_CITATION = re.compile(r"\[E([1-9][0-9]*)\]")
_FINAL_ANSWER = re.compile(r"\bAnswer:\s*([^\s.]+)\.?\s*\Z", re.IGNORECASE)
_FINAL_ABSTENTION = re.compile(r"(?:^|\n)\s*(?:Answer:\s*)?INSUFFICIENT EVIDENCE\.?\s*\Z", re.IGNORECASE)

# Conservative lexical conflict detection: compare clauses with the same
# normalized subject, predicate and qualifiers, rather than comparing global
# word overlap (which can mistake different populations for a contradiction).
_CLAUSE = re.compile(r"[.!?](?=\s|$)|[;\n]|\b(?:but|whereas)\b", re.IGNORECASE)
_WORD = re.compile(r"\d+(?:\.\d+)?|[a-z]+(?:-[a-z]+)*")
_NEGATED_AUX = re.compile(r"\b(is|are|was|were|do|does|did)n['’]t\b")
_FILLER = frozenset("a an the is are was were be been do does did".split())
_NEGATION = frozenset({"no", "not", "never", "without"})
_WORD_FORMS = {
    "causes": "cause", "prevents": "prevent", "improves": "improve", "works": "work",
    "increases": "increase", "increased": "increase", "raises": "raise",
    "decreases": "decrease", "decreased": "decrease", "reduces": "reduce", "lowers": "lower",
}
_OPPOSITES = (
    ({"recommended", "indicated"}, {"contraindicated", "discouraged"}),
    ({"safe"}, {"unsafe"}),
    ({"effective", "efficacious"}, {"ineffective"}),
    ({"increase", "raise", "higher"}, {"decrease", "reduce", "lower"}),
    ({"present"}, {"absent"}),
    ({"positive"}, {"negative"}),
    ({"permitted", "allowed"}, {"prohibited", "forbidden"}),
    ({"better"}, {"worse"}),
)
_CATEGORIES = {
    word: (f"#{category}", polarity)
    for category, pair in enumerate(_OPPOSITES)
    for polarity, words in enumerate(pair)
    for word in words
}


@dataclass
class _ConflictHit(RetrievalHit):
    conflict_partners: tuple[str, ...] = ()


def _claim_signatures(text: str):
    for clause in _CLAUSE.split(_NEGATED_AUX.sub(r"\1 not", text.lower())):
        # These phrasings express emphasis or uncertainty, not categorical negation.
        if re.search(r"\bnot (?:only|necessarily)\b|\b(?:may|might|could)\b", clause):
            continue
        words = [_WORD_FORMS.get(word, word) for word in _WORD.findall(clause) if word not in _FILLER]
        negations = sum(word in _NEGATION for word in words)
        if negations > 1:
            continue
        claim = tuple(word for word in words if word not in _NEGATION)
        if len(claim) < 2:
            continue
        yield claim, bool(negations)
        if not negations:
            # Vary one categorical term at a time; preserve all other qualifiers.
            for i, word in enumerate(claim):
                if word in _CATEGORIES:
                    category, polarity = _CATEGORIES[word]
                    yield (*claim[:i], category, *claim[i + 1:]), bool(polarity)


def _timestamp_order(timestamp: str) -> float:
    if timestamp:
        try:
            parsed = datetime.fromisoformat(timestamp)
        except ValueError:
            pass
        else:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.timestamp()
    return float("-inf")


class OursPACE(RAGSystem):
    NAME = "ours"

    # Fused scores are rank sums, not cosine similarities. A lone rank-one
    # vote qualifies; weaker single-channel hits need a corroborating vote.
    MIN_RRF_SCORE = 1 / (_RRF_K + 1)
    MIN_DENSE_SCORE = 0.15

    def __init__(self, index, enable_m1=True, enable_m2=True, enable_m3=True, enable_m4=True):
        super().__init__(index)
        self.enable_m1 = enable_m1
        self.enable_m2 = enable_m2
        self.enable_m3 = enable_m3
        self.enable_m4 = enable_m4

    def rrf_fusion(self, query: str, k: int) -> list[RetrievalHit]:
        return _rrf_fuse(
            [self.index.bm25_retrieve(query, k), self.index.dense_retrieve(query, k)],
            rrf_k=_RRF_K,
        )

    @staticmethod
    def apply_version_filter(hits: list[RetrievalHit]) -> list[RetrievalHit]:
        # doc_id identifies the document family; version is a separate field.
        newest: dict[str, int] = {}
        for hit in hits:
            if not hit.retracted:
                newest[hit.doc_id] = max(newest.get(hit.doc_id, hit.version), hit.version)
        surviving = [hit for hit in hits if not hit.retracted and hit.version == newest[hit.doc_id]]
        surviving.sort(key=lambda hit: (hit.score, _timestamp_order(hit.timestamp)), reverse=True)
        return [replace(hit, rank=i) if hit.rank != i else hit for i, hit in enumerate(surviving)]

    @staticmethod
    def detect_conflicts(hits: list[RetrievalHit]) -> int:
        """Mark both hits of each probable conflict, counting each pair once."""
        seen: dict[tuple[tuple[str, ...], bool], list[int]] = defaultdict(list)
        partners: dict[int, set[int]] = defaultdict(set)
        for i, hit in enumerate(hits):
            for claim, polarity in set(_claim_signatures(hit.text)):
                for other in seen.get((claim, not polarity), ()):
                    if other != i:
                        partners[i].add(other)
                        partners[other].add(i)
                seen[claim, polarity].append(i)
        for i, others in partners.items():
            hit = hits[i]
            hits[i] = _ConflictHit(
                chunk_id=hit.chunk_id, doc_id=hit.doc_id, text=hit.text,
                score=hit.score, rank=hit.rank, source=hit.source, version=hit.version,
                timestamp=hit.timestamp, retracted=hit.retracted,
                conflict_partners=tuple(hits[j].chunk_id for j in sorted(others)),
            )
        return sum(map(len, partners.values())) // 2

    def retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        if k <= 0:
            return []
        # Filter an overfetched pool so an outdated top hit can be replaced.
        pool = max(k, _CANDIDATE_POOL) if self.enable_m1 or self.enable_m2 else k
        hits = self.rrf_fusion(query, pool) if self.enable_m1 else self.index.dense_retrieve(query, pool)
        if self.enable_m2:
            hits = self.apply_version_filter(hits)
        hits = hits[:k]
        if self.enable_m3:
            self.detect_conflicts(hits)
        return hits

    @staticmethod
    def _pack_context(
        hits: list[RetrievalHit], budget: int = CONTEXT_BUDGET_TOKENS,
    ) -> tuple[str, list[RetrievalHit]]:
        """Pack numbered evidence and track exactly which IDs can be cited."""
        lines = []
        included: list[RetrievalHit] = []
        for hit in hits:
            if not hit.text.strip():
                continue
            tag = "[Potential conflict] " if isinstance(hit, _ConflictHit) else ""
            overhead = 8 + (count_tokens(tag) if tag else 0)
            if budget <= overhead:
                break
            snippet = hit.text
            cost = count_tokens(snippet)
            if cost > budget - overhead:
                snippet = truncate_to_budget(snippet, budget - overhead)
                if not snippet.strip():
                    break
            lines.append(f"[E{len(included) + 1}] {tag}{snippet}")
            included.append(hit if snippet is hit.text else replace(hit, text=snippet))
            budget -= cost + overhead
        return "\n\n".join(lines), included

    def _context_and_hits(
        self, hits: list[RetrievalHit], budget: int = CONTEXT_BUDGET_TOKENS,
    ) -> tuple[str, list[RetrievalHit]]:
        if isinstance(self.index, SharedAPIIndex):
            return pack_numbered_evidence(
                hits, budget, tag=lambda hit: "[Potential conflict] " if isinstance(hit, _ConflictHit) else "",
            )
        return self._pack_context(hits, budget)

    def mcq_prompt(self, record: QARecord, context_block: str) -> list[dict[str, str]]:
        if not self.enable_m4:
            return super().mcq_prompt(record, context_block)
        options = "\n".join(f"{key}. {value}" for key, value in record.choices.items())
        system = (
            "Answer the benchmark question using only the supplied evidence. Cite each supporting "
            "passage by its exact label, such as [E1] or [E2]. If the evidence is contradictory, "
            "say so and cite the opposing passages. If the evidence is insufficient, irrelevant, "
            "or the contradiction prevents a supported answer, end with INSUFFICIENT EVIDENCE. "
            "Otherwise, put the answer letter (or option key if not a letter) on the final line "
            "in the exact format Answer: X."
        )
        user = f"Evidence:\n{context_block}\n\nQuestion: {record.question}\n\nOptions:\n{options}"
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    @staticmethod
    def extract_citations(text: str, hits: list[RetrievalHit]) -> list[str]:
        chunk_ids = {str(i): hit.chunk_id for i, hit in enumerate(hits, 1)}
        return list(dict.fromkeys(chunk_ids[label] for label in _CITATION.findall(text) if label in chunk_ids))

    def _prepare(self, record: QARecord, k: int) -> tuple[str, list[RetrievalHit], dict[str, Any]]:
        query = self._multihop_query(record) if record.dataset == "medhopqa" else record.question
        hits = self.retrieve(query, k)
        context_block, evidence = self._context_and_hits(hits)
        conflict_pairs = sum(len(hit.conflict_partners) for hit in hits if isinstance(hit, _ConflictHit)) // 2
        meta: dict[str, Any] = {
            "conflict_pairs": conflict_pairs,
            "n_evidence": len(evidence),
            "modules": {"m1": self.enable_m1, "m2": self.enable_m2, "m3": self.enable_m3, "m4": self.enable_m4},
        }
        min_score = self.MIN_RRF_SCORE if self.enable_m1 else self.MIN_DENSE_SCORE
        score = evidence[0].score if evidence else None
        meta.update(top_score=score if score is not None and isfinite(score) else None,
                    score_threshold=min_score, score_kind="rrf" if self.enable_m1 else "dense")
        return context_block, evidence, meta

    def answer_question(self, record: QARecord, k: int, generate: Callable[[list[dict[str, str]]], str]) -> SystemOutput:
        context_block, evidence, meta = self._prepare(record, k)
        if self.enable_m4 and (not evidence or meta["top_score"] is None or meta["top_score"] < meta["score_threshold"]):
            meta.update(generated=False, abstention_reason=Reason.LOW_SCORE if evidence else Reason.NO_EVIDENCE)
            return SystemOutput(answer_text=_ABSTENTION, abstained=True, meta=meta)

        raw = generate(self.mcq_prompt(record, context_block))
        meta["generated"] = True
        if not isinstance(raw, str) or not raw.strip():
            return SystemOutput(answer_text="", contexts=evidence, meta={**meta, "error": "empty_completion"})
        if self.enable_m4 and _FINAL_ABSTENTION.search(raw):
            meta["abstention_reason"] = Reason.MODEL
            return SystemOutput(
                answer_text=raw, contexts=evidence, citations=self.extract_citations(raw, evidence),
                abstained=True, meta=meta,
            )
        match = _FINAL_ANSWER.search(raw)
        key = match[1] if match else raw.strip()
        options = {option.casefold(): option for option in record.choices}
        choice = options.get(key.casefold(), "")
        if not self.enable_m4:
            if not choice:
                choice = super().extract_choice(raw, list(record.choices))
            return SystemOutput(answer_text=raw, choice=choice, contexts=evidence, meta=meta)
        citations = self.extract_citations(raw, evidence)
        if not choice or not citations:
            meta["abstention_reason"] = (Reason.INVALID_CHOICE if not choice else
                                         Reason.INVALID_CITATION if _CITATION.search(raw) else Reason.MISSING_CITATION)
            meta["candidate_choice"] = choice
            return SystemOutput(
                answer_text=_ABSTENTION, contexts=evidence, citations=citations,
                abstained=True, meta=meta,
            )
        return SystemOutput(answer_text=raw, choice=choice, contexts=evidence, citations=citations, meta=meta)


class NativeQA(OursPACE):
    """Public exam system only. Clinical QA has a separate verify-only release path."""

    def __init__(self, index, policy: ChoicePolicy = ChoicePolicy(fallback=Fallback.AGREE_TWO)):
        super().__init__(index)
        self.policy = policy
        self.NAME = (f"pace_native_{policy.instruction.value}_score{int(policy.score_gate)}"
                     f"_cite{int(policy.require_citations)}_{policy.fallback.value}")

    def mcq_prompt(self, record: QARecord, context_block: str) -> list[dict[str, str]]:
        if self.policy.instruction is Instruction.CHOICE_ONLY:
            return RAGSystem.mcq_prompt(self, record, context_block)
        messages = super().mcq_prompt(record, context_block)
        if self.policy.instruction is Instruction.QUOTE:
            messages[0]["content"] = (
                "Read the medical passages. Select the option supported by the evidence. "
                "Output exactly two lines. On line 1 give the passage label followed by 4 to 20 "
                "words copied exactly from that passage supporting your choice. On line 2 give the "
                "option key. If there is no supporting passage, output INSUFFICIENT EVIDENCE."
            )
            messages[1]["content"] += (
                "\n\nRequired format (replace the example label, quote and key):"
                "\n[E1] exact supporting words from the passage\nAnswer: X"
            )
        if self.policy.instruction is Instruction.CITE_IF_RELEVANT:
            messages[0]["content"] = (
                "Choose the best option for this public exam question. Use medical knowledge and "
                "relevant evidence. Cite supporting passages by exact label [E1] only when they "
                "support the choice. Never invent citations. If no choice is defensible, end with "
                "INSUFFICIENT EVIDENCE. Otherwise end with Answer: X using the exact option key."
            )
        return messages

    def answer_question(self, record: QARecord, k: int, generate: Callable[[list[dict[str, str]]], str]) -> SystemOutput:
        block, evidence, meta = self._prepare(record, k)
        meta.update(policy=asdict(self.policy), publication_ready=False, generation_calls=0)
        keys = tuple(record.choices)
        primary: ChoiceDecision
        primary_raw = ""
        failure = None

        def complete(messages: list[dict[str, str]]) -> str:
            nonlocal failure
            meta["generation_calls"] += 1
            try:
                return generate(messages)
            except Exception as exc:
                # Preserve quota markers for the harness while retaining the primary reason.
                failure = Failed("generation", (str(exc).strip() or type(exc).__name__)[:200])
                return ""

        def retry() -> str:
            return complete(RAGSystem.mcq_prompt(self, record, block))

        if not evidence:
            primary = Abstained(Reason.NO_EVIDENCE)
        elif meta["top_score"] is None:
            primary = Failed("search", "nonfinite_score")
        elif self.policy.score_gate and meta["top_score"] < meta["score_threshold"]:
            primary = Abstained(Reason.LOW_SCORE)
        else:
            primary_raw = complete(self.mcq_prompt(record, block))
            primary = parse_choice(primary_raw, keys, [hit.chunk_id for hit in evidence],
                                   require_citations=self.policy.require_citations)
            if self.policy.instruction is Instruction.QUOTE:
                primary = check_quote(primary_raw, primary, [hit.text for hit in evidence])
        if isinstance(primary, Abstained):
            meta["primary_reason"] = primary.reason
        outcome = resolve_exam(primary, fallback=self.policy.fallback, conflict=bool(meta["conflict_pairs"]),
                               keys=keys, generate_choice=retry)
        if failure is not None:
            outcome = failure
        meta["decision"] = type(outcome).__name__
        meta["generated"] = bool(meta["generation_calls"])
        if isinstance(outcome, Failed):
            return SystemOutput("", contexts=evidence, meta={**meta, "error": outcome.error, "stage": outcome.stage})
        if isinstance(outcome, Abstained):
            return SystemOutput(_ABSTENTION, contexts=evidence, abstained=True,
                                meta={**meta, "abstention_reason": outcome.reason})
        if isinstance(outcome, ExamChoice):
            return SystemOutput(outcome.choice, choice=outcome.choice, contexts=evidence, meta=meta)
        return SystemOutput(primary_raw, choice=outcome.choice, contexts=evidence,
                            citations=list(outcome.citations), meta=meta)


def build_ours(index, **flags):
    return OursPACE(index, **flags)


def build_ablations(index):
    return {
        "ours_full": OursPACE(index),
        "ours_no_m1": OursPACE(index, enable_m1=False),
        "ours_no_m2": OursPACE(index, enable_m2=False),
        "ours_no_m3": OursPACE(index, enable_m3=False),
        "ours_no_m4": OursPACE(index, enable_m4=False),
    }

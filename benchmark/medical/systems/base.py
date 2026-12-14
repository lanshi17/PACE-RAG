"""RAG system interface and generation harness.

A *system* couples a retrieval strategy with a generation prompt. All systems
share one interface so E1-E7 can evaluate them uniformly under the unified
experimental controls (same LLM, same embedding, 8K context budget, temp 0).

System answer contract:
    answer_question(record, k) -> SystemOutput(
        answer_text   raw generated text
        choice        extracted choice letter/token (for MCQ)
        contexts      list[RetrievalHit] actually used in the prompt
        citations     list of chunk_ids cited in the answer (if any)
        abstained     whether the system explicitly declined to answer
        meta          system-specific diagnostics
    )
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from benchmark.medical.data_ops.datasets import QARecord
from benchmark.medical.infra import CONTEXT_BUDGET_TOKENS, count_tokens, truncate_to_budget
from benchmark.medical.retrievers.base import CorpusIndex, RetrievalHit
from benchmark.medical.retrievers.shared_api import SharedAPIIndex
from benchmark.medical.systems.context import pack_numbered_evidence


@dataclass
class SystemOutput:
    answer_text: str
    choice: str = ""
    contexts: list[RetrievalHit] = field(default_factory=list)
    citations: list[str] = field(default_factory=list)
    abstained: bool = False
    meta: dict[str, Any] = field(default_factory=dict)


class RAGSystem:
    """Base class. Subclasses set NAME and implement retrieve+answer."""

    NAME = "base"

    def __init__(self, index: CorpusIndex):
        self.index = index

    def with_index(self, index: CorpusIndex) -> "RAGSystem":
        """Return a copy of this system bound to a new corpus index.

        Clears index-derived caches (embeddings, graphs) so incremental-update
        and conflict experiments can re-point a system at a modified corpus
        without rebuilding its configuration. Subclasses that cache derived
        state MUST override `_clear_index_caches` to invalidate it.
        """
        import copy
        clone = copy.copy(self)  # shallow: config shared, index swapped
        clone.index = index
        clone._clear_index_caches()
        return clone

    def _clear_index_caches(self) -> None:
        """Invalidate any index-derived cached state. Overridden by subclasses."""
        # Array/None-valued caches must reset to None (absent attr would
        # re-trigger computation only if code uses getattr with default).
        for attr in ("_article_embeddings", "_embedding_norms"):
            if attr in self.__dict__:
                self.__dict__[attr] = None
        # Graph/structure caches are deleted outright.
        for attr in ("_graph", "_entity_index", "_chunk_entities", "_ppr_graph",
                     "_walk_edges", "graph", "embedding_norms",
                     "article_embeddings", "entity_index", "walk_edges"):
            if attr in self.__dict__:
                del self.__dict__[attr]

    def retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        return self.index.hybrid_retrieve(query, k)

    # -- prompt construction ------------------------------------------------
    def build_context_block(self, hits: list[RetrievalHit], budget: int = CONTEXT_BUDGET_TOKENS) -> str:
        return self._context_and_hits(hits, budget)[0]

    def _context_and_hits(
        self, hits: list[RetrievalHit], budget: int = CONTEXT_BUDGET_TOKENS,
    ) -> tuple[str, list[RetrievalHit]]:
        if isinstance(self.index, SharedAPIIndex):
            return pack_numbered_evidence(hits, budget)
        lines = []
        used = 0
        for i, h in enumerate(hits):
            tag = f"[E{i+1}]"
            snippet = h.text
            cost = count_tokens(snippet) + 8
            if used + cost > budget:
                snippet = truncate_to_budget(snippet, max(0, budget - used - 8))
                if not snippet.strip():
                    break
            lines.append(f"{tag} {snippet}")
            used += cost
            if used >= budget:
                break
        return "\n\n".join(lines), hits

    def mcq_prompt(self, record: QARecord, context_block: str) -> list[dict[str, str]]:
        # yes/no/maybe datasets (PubMedQA) use the tokens directly, not letters.
        is_ynm = set(record.choices.keys()) == {"yes", "no", "maybe"}
        if is_ynm:
            opts = "yes / no / maybe"
            answer_instr = "Answer with only one word: yes, no, or maybe."
            answer_line = "Answer (yes/no/maybe only):"
        else:
            opts = "\n".join(f"{k}. {v}" for k, v in record.choices.items())
            answer_instr = "Answer with only the single letter of the correct option."
            answer_line = "Answer (letter only):"
        if context_block.strip():
            system = (
                "You are a medical expert answering questions using the provided evidence. "
                "Use the evidence where relevant. " + answer_instr
            )
            user = f"Evidence:\n{context_block}\n\nQuestion: {record.question}\n\nOptions:\n{opts}\n\n{answer_line}"
        else:
            system = "You are a medical expert. " + answer_instr
            user = f"Question: {record.question}\n\nOptions:\n{opts}\n\n{answer_line}"
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    # -- answer extraction --------------------------------------------------
    @staticmethod
    def extract_choice(text: str, valid: list[str] | None = None) -> str:
        text = text.strip()
        if not text:
            return ""
        low = text.lower()
        is_ynm = valid is not None and set(valid) == {"yes", "no", "maybe"}
        # yes/no/maybe datasets: check tokens FIRST so "Yes" isn't read as letter Y.
        if is_ynm:
            for tok in ("yes", "no", "maybe"):
                if re.search(rf"\b{tok}\b", low):
                    return tok
            return ""
        # single letter at start
        m = re.match(r"^[\(\[]?([A-Z])[\)\].:\s]", text)
        if m:
            return m.group(1)
        # "The answer is X" / "answer: X"
        m = re.search(r"answer\s*(?:is|:)?\s*[\(\[]?([A-Z])[\)\].]?", text, re.IGNORECASE)
        if m:
            return m.group(1)
        # yes/no/maybe as fallback
        for tok in ("yes", "no", "maybe"):
            if re.search(rf"\b{tok}\b", low):
                return tok
        # bare first letter
        m = re.match(r"^([A-Z])\b", text)
        if m:
            return m.group(1)
        return text[:1].upper() if text else ""
    def answer_question(self, record: QARecord, k: int, generate) -> SystemOutput:
        query = record.question
        if record.dataset == "medhopqa":
            query = self._multihop_query(record)
        hits = self.retrieve(query, k)
        context_block, evidence = self._context_and_hits(hits)
        # PubMedQA/MedHopQA supply their own gold context; RAG still retrieves.
        if record.dataset == "medhopqa":
            messages = self._format_mcq_prompt(record, context_block)
        else:
            messages = self.mcq_prompt(record, context_block)
        raw = generate(messages)
        valid = list(record.choices.keys())
        choice = self.extract_choice(raw, valid)
        return SystemOutput(
            answer_text=raw, choice=choice, contexts=evidence,
            citations=[h.chunk_id for h in evidence],
        )


    def _format_mcq_prompt(self, record: QARecord, context_block: str) -> list[dict[str, str]]:
        # MedHopQA multi-hop: terse relational questions over drug/entity IDs.
        # The evidence abstracts each describe one entity (prefixed by its ID);
        # the model must synthesize across them. Frame the task explicitly.
        opts = "\n".join(f"{k}. {v}" for k, v in record.choices.items())
        system = (
            "You are a biomedical expert performing multi-hop reasoning. The evidence below "
            "contains several passages, each describing a biomedical entity (drug, protein, or disease) "
            "identified by a database ID. The question is a relational query about one entity. "
            "Read across the passages, follow the relationships, and determine which option entity "
            "correctly answers the relational question. Answer with only the single letter of the correct option."
        )
        if context_block.strip():
            user = f"Evidence:\n{context_block}\n\nQuestion: {record.question}\n\nOptions:\n{opts}\n\nAnswer (letter only):"
        else:
            user = f"Question: {record.question}\n\nOptions:\n{opts}\n\nAnswer (letter only):"
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]
    def _multihop_query(self, record: QARecord) -> str:
        return record.question

"""Plan a 30-attempt E1 BM25 dialogue pilot without sending model requests."""

import json
from hashlib import sha256

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_mirage
from benchmark.medical.infra import COMPLETION_MODEL, CONTEXT_BUDGET_TOKENS, TEMPERATURE
from benchmark.medical.retrievers.shared_api import SharedAPIIndex
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
from benchmark.medical.systems.baselines import BM25RAG
from benchmark.medical.systems.context import EVIDENCE_ENCODING, evidence_encoder


def plan() -> dict:
    index = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if index.corpus_fingerprint != _FROZEN_FINGERPRINT:
        raise ValueError("The medical base differs from the frozen corpus")
    datasets = load_mirage()
    if set(datasets) != {"medqa", "medmcqa", "mmlu_med", "pubmedqa", "bioasq"}:
        raise ValueError("The MIRAGE dataset set differs from the expected panel")
    system = BM25RAG(index)
    encoder = evidence_encoder()
    questions = []
    for name, records in sorted(datasets.items()):
        # Stable hash ordering avoids depending on source file row order.
        ordered = sorted(records, key=lambda r: sha256(json.dumps((name, r.qid), ensure_ascii=False).encode()).digest())
        if len(ordered) < 2:
            raise ValueError(f"Insufficient questions for {name}")
        for record in ordered[:2]:
            hits = system.retrieve(record.question, 5)
            block, included = system._context_and_hits(hits)
            messages = system.mcq_prompt(record, block)
            n_tokens = len(encoder.encode_ordinary(block))
            if len(included) > 5 or n_tokens > CONTEXT_BUDGET_TOKENS:
                raise ValueError("Pilot evidence exceeds its retrieval or token budget")
            questions.append({"dataset": name, "qid": record.qid, "evidence_chunk_ids": [h.chunk_id for h in included],
                              "evidence_tokens_o200k": n_tokens,
                              "prompt_sha256": sha256(json.dumps(messages, ensure_ascii=False).encode()).hexdigest()})
    return {"status": "offline_plan_only", "system": "bm25", "corpus_fingerprint": index.corpus_fingerprint,
            "generator_model": COMPLETION_MODEL, "temperature": TEMPERATURE, "evidence_encoding": EVIDENCE_ENCODING,
            "evidence_budget_tokens": CONTEXT_BUDGET_TOKENS, "top_k": 5, "repeats": 3,
            "selection": "two hash-ordered questions per MIRAGE dataset",
            "questions": questions, "scheduled_final_answer_attempts": len(questions) * 3,
            "dialogue_requests_sent": 0, "embedding_requests_sent": 0,
            "limitations": "Pilot only: no Ours comparison, no population inference and no full dataset cell."}


if __name__ == "__main__":
    print(json.dumps(plan(), indent=2, ensure_ascii=False))

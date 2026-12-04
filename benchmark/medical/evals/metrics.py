"""Evaluation metrics for the medical RAG benchmark.

Implements every metric named in the final matrix:
  E1: Accuracy, EM, F1
  E2: Recall@K, MRR@K, nDCG@10
  E3: Answer Accuracy, Evidence Recall, Complete Evidence Recall
  E4: Update Accuracy, Freshness Accuracy, Update Latency
  E5: Conflict Detection F1, Resolution Accuracy, Version Accuracy
  E6: Faithfulness, Citation Accuracy, Abstention Accuracy
"""

from __future__ import annotations

import re
import string
from collections import Counter
from typing import Iterable


# --- E1: QA accuracy / EM / F1 ----------------------------------------------

def accuracy(pred: str, gold: str) -> float:
    return 1.0 if normalize_answer(pred) == normalize_answer(gold) else 0.0


def normalize_answer(text: str) -> str:
    text = text.lower().strip()
    text = text.translate(str.maketrans("", "", string.punctuation))
    text = re.sub(r"\s+", " ", text)
    return text


def exact_match(pred: str, gold: str) -> float:
    return 1.0 if normalize_answer(pred) == normalize_answer(gold) else 0.0


def f1_score(pred: str, gold: str) -> float:
    pred_tokens = normalize_answer(pred).split()
    gold_tokens = normalize_answer(gold).split()
    common = Counter(pred_tokens) & Counter(gold_tokens)
    num_same = sum(common.values())
    if num_same == 0:
        return 0.0
    precision = num_same / max(1, len(pred_tokens))
    recall = num_same / max(1, len(gold_tokens))
    return 2 * precision * recall / max(1e-9, precision + recall)


# --- E2: retrieval metrics ---------------------------------------------------

def recall_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
    if not relevant:
        return 0.0
    hits = set(retrieved[:k]) & relevant
    return len(hits) / len(relevant)


def mrr_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
    for rank, doc in enumerate(retrieved[:k], start=1):
        if doc in relevant:
            return 1.0 / rank
    return 0.0


def dcg_at_k(relevances: list[float], k: int) -> float:
    return sum(rel / (1.0 if i == 0 else _log2(i + 1)) for i, rel in enumerate(relevances[:k]))


def ndcg_at_k(retrieved: list[str], graded_relevance: dict[str, int], k: int) -> float:
    rels = [float(graded_relevance.get(d, 0)) for d in retrieved[:k]]
    ideal = sorted((float(v) for v in graded_relevance.values()), reverse=True)[:k]
    if not ideal or sum(ideal) == 0:
        return 0.0
    actual = dcg_at_k(rels, k)
    best = dcg_at_k(ideal, k)
    return actual / best if best else 0.0


def _log2(x: float) -> float:
    import math
    return math.log2(x)


# --- E3: multi-hop evidence metrics -----------------------------------------

def evidence_recall(retrieved: list[str], gold_evidence: set[str]) -> float:
    if not gold_evidence:
        return 0.0
    return len(set(retrieved) & gold_evidence) / len(gold_evidence)


def complete_evidence_recall(retrieved: list[str], gold_evidence: set[str]) -> float:
    """1.0 only when ALL gold evidence pieces are retrieved."""
    if not gold_evidence:
        return 0.0
    return 1.0 if gold_evidence.issubset(set(retrieved)) else 0.0


# --- E4/E5/E6 scalar helpers are computed inline in their evaluators ---------

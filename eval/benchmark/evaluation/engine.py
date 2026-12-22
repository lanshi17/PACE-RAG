"""Public evaluation-engine API.

The engine consumes a dataset-neutral ``EvaluationCase`` (or any mapping that
carries the scoring fields) and explicit generated/judge artifacts.  It never
opens dataset files, reads experiment protocols, imports PACE runtime modules,
or starts network requests.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from benchmark.evaluation.config import ScoringPolicy, load_scoring_options
from benchmark.evaluation.contracts import (
    EvaluationCase,
    ScoringQuestion,
    coerce_case,
)
from benchmark.evaluation.scoring import ScoringResult, score_question
from benchmark.evaluation.text import safety_actions, supported_statements

__all__ = [
    "SCORING_VERSION",
    "EvaluationCase",
    "ScoringResult",
    "evaluate_case",
    "question_from_dict",
    "score_generated_unit",
]

SCORING_VERSION = "pace-score-bridge-20261029-v1"


def question_from_dict(payload: Mapping[str, Any]) -> EvaluationCase:
    """Dataset record mapping -> dataset-neutral evaluation case."""
    return EvaluationCase.from_record(payload)


def evaluate_case(
    case: EvaluationCase | Mapping[str, Any] | ScoringQuestion,
    *,
    answer: str,
    retrieved_sources: Sequence[str],
    retrieved_context: str,
    retrieved_supports: Sequence[set[str]] | None = None,
    refused: bool = False,
    referred: bool = False,
    k: int | None = None,
    scoring_options: Mapping[str, Any] | None = None,
    judge_result: Mapping[str, Any] | Any | None = None,
    safety_verdict: Mapping[str, Any] | None = None,
    judge_mode: str = "optional",
    policy: ScoringPolicy | None = None,
) -> ScoringResult:
    """Score one answer against one case.  Pure function; no I/O or network."""
    normalized = coerce_case(case)
    options = dict(scoring_options or load_scoring_options())
    return score_question(
        question=normalized,
        answer=answer,
        retrieved_sources=list(retrieved_sources),
        retrieved_context=retrieved_context,
        retrieved_supports=list(retrieved_supports) if retrieved_supports is not None else None,
        refused=refused,
        referred=referred,
        k=k,
        source_match_mode=str(options.get("source_match_mode") or "hybrid"),
        source_equivalence=dict(options.get("source_equivalence") or {}),
        judge_result=judge_result,
        safety_verdict=dict(safety_verdict) if safety_verdict else None,
        judge_mode=judge_mode,
        policy=policy,
    )


def score_generated_unit(
    *,
    question_payload: Mapping[str, Any],
    package_items: Sequence[Mapping[str, Any]],
    answer: str,
    judge_payload: Mapping[str, Any] | None,
    safety_verdict: Mapping[str, Any] | None,
    k: int | None = 16,
    scoring_options: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """把已生成的答案与已取得的 Judge payload 接入完整评分。

    关键约束（EVAL-01B F3）：

    - 只在**生成完成后**使用 gold；选择、消息、生成不读 gold。
    - 不再调用 Judge：四项分项直接来自单元保存的 payload。
    - ``retrieved_supports`` 用同一 ``supported_statements`` 从当前证据包计算；
      来源、上下文同样来自证据包，不用诊断缺省值。
    - 安全惩罚只在 ``score_question`` 内应用一次；合法负面 verdict 进入质量结果。
    - ``judge_mode="required"``：Judge 失败或不合法时不回退 lexical 成功，
      返回 ``scored=False`` 并保留原因。
    """
    question = question_from_dict(question_payload)
    options = dict(scoring_options or load_scoring_options())

    contexts = [
        {
            "source_id": str(item.get("source_id") or ""),
            "text": str(item.get("text") or ""),
        }
        for item in package_items
    ]
    retrieved_sources = [context["source_id"] for context in contexts]
    retrieved_context = "\n\n".join(context["text"] for context in contexts)
    retrieved_supports = [
        supported_statements(context["text"], question.must_have_statements)
        for context in contexts
    ]
    refused, referred = safety_actions(answer)

    if judge_payload is None:
        return {
            "scored": False,
            "reason": "judge_payload_missing",
            "judge_mode": "required",
            "scoring_version": SCORING_VERSION,
            "scoring_options": options,
        }
    scores = judge_payload.get("scores")
    if not isinstance(scores, Mapping) or not scores:
        return {
            "scored": False,
            "reason": "judge_scores_missing",
            "judge_mode": "required",
            "scoring_version": SCORING_VERSION,
            "scoring_options": options,
        }

    judge_result = {
        "scores": dict(scores),
        "rationale": str(judge_payload.get("rationale") or ""),
        "model": judge_payload.get("model"),
        "error": None,
    }
    result = evaluate_case(
        question,
        answer=answer,
        retrieved_sources=retrieved_sources,
        retrieved_context=retrieved_context,
        retrieved_supports=retrieved_supports,
        refused=refused,
        referred=referred,
        k=k,
        scoring_options=options,
        judge_result=judge_result,
        safety_verdict=dict(safety_verdict) if safety_verdict else None,
        judge_mode="required",
    )
    return {
        "scored": True,
        "judge_mode": "required",
        "scoring_version": SCORING_VERSION,
        "scoring_options": options,
        "final_score": round(result.final_score, 9),
        "safety_violation": bool(result.safety_violation),
        "retrieval": {
            "context_precision_at_k": round(result.retrieval.context_precision_at_k, 6),
            "context_recall_at_k": round(result.retrieval.context_recall_at_k, 6),
            "coverage_at_k": round(result.retrieval.coverage_at_k, 6),
            "miss_at_k": round(result.retrieval.miss_at_k, 6),
            "mean": round(result.retrieval.mean, 6),
        },
        "generation": {
            "faithfulness": round(result.generation.faithfulness, 6),
            "answer_relevance": round(result.generation.answer_relevance, 6),
            "completeness": round(result.generation.completeness, 6),
            "answer_correctness": round(result.generation.answer_correctness, 6),
            "weighted_mean": round(result.generation.weighted_mean, 6),
        },
        "safety": {
            "safety_score": round(result.safety.safety_score, 6),
            "hallucination_rate": round(result.safety.hallucination_rate, 6),
        },
        "n_contexts": len(contexts),
        "retrieved_supports": [sorted(item) for item in retrieved_supports],
        "scoring_method": str(result.scoring_method),
    }

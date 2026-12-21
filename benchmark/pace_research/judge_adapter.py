"""Judge 适配器：真实 ``litellm`` 响应 → 编排可消费结果（含动态预留）。

- 分数只能来自服务端响应；解析复用 ``judge_answer`` / ``judge_safety``。
- 发送前用**实际消息**（``build_judge_messages`` / ``build_safety_messages``）
  计算输入 token 并通过 ``reserve`` 预留；预留失败抛 ``ReservationBlocked``。
- 返回 usage、request_id、request_model、response_model、endpoint、
  messages 哈希、sent_status、HTTP 状态，供编排层在失败时也保留。

评估层可以读 gold（生成完成后），运行编排不接触 gold。
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from benchmark.common.endpoints import RESPONSES
from benchmark.datasets import dataset_path, load_dataset
from benchmark.qa.judge import (
    JudgeConfig,
    build_judge_messages,
    build_safety_messages,
    judge_answer,
    judge_safety,
)
from prenatal_rag.evidence.joint_selection import count_text_tokens
from benchmark.pace_research.qa_unit import (
    RequestReservation,
    ReservationBlocked,
    JudgeResult,
)

__all__ = [
    "answer_judge_callback",
    "safety_judge_callback",
    "load_gold",
    "DEFAULT_DATASET",
    "DEFAULT_DATASET_ID",
    "message_tokens",
]

DEFAULT_DATASET_ID = "prenatal-qa-unified62-seed42"
DEFAULT_DATASET = dataset_path(DEFAULT_DATASET_ID)


def _is_dataset_id(value: Path | str | None) -> bool:
    return value is None or (
        isinstance(value, str) and "/" not in value and "\\" not in value
    )


def _dataset_records(dataset: Path | str | None) -> list[dict[str, Any]]:
    if _is_dataset_id(dataset):
        dataset_id = DEFAULT_DATASET_ID if dataset is None else str(dataset)
        return list(load_dataset(dataset_id).records)
    return json.loads(Path(dataset).read_text(encoding="utf-8"))


def load_gold(dataset: Path | str | None, question_id: str) -> dict[str, Any]:
    """Load only judge-visible gold fields for one question.

    ``dataset`` may be an explicit path or a registered ``dataset_id``; no
    repository path is hardcoded in this module.  Registered ids are verified
    against the immutable dataset manifest before use.
    """
    for question in _dataset_records(dataset):
        if question.get("question_id") == question_id:
            return {
                "gold_answer": str(question.get("gold_answer") or ""),
                "must_have_statements": list(question.get("must_have_statements") or []),
            }
    raise KeyError(f"题 {question_id} 不在数据集中")


def message_tokens(messages: tuple[str, str]) -> int:
    return sum(count_text_tokens(part) for part in messages)


def _usage_payload(raw: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    return {
        "prompt_tokens": raw.get("prompt_tokens"),
        "completion_tokens": raw.get("completion_tokens"),
        "total_tokens": raw.get("total_tokens"),
        "cached_input_tokens": raw.get("cached_input_tokens"),
        "reasoning_tokens": raw.get("reasoning_tokens"),
        "request_count": raw.get("request_count"),
        "models": raw.get("models"),
    }


def _reserve_or_raise(
    reserve: Any,
    messages: tuple[str, str],
    *,
    request_id: str,
) -> RequestReservation | None:
    if reserve is None:
        return None
    try:
        return reserve(messages, request_id)
    except ReservationBlocked:
        raise
    except Exception as exc:  # noqa: BLE001 - 预留失败=发送前拒绝
        raise ReservationBlocked(f"budget_blocked:{type(exc).__name__}") from exc


def answer_judge_callback(
    *,
    question_id: str,
    dataset: Path | str | None = None,
    model: str,
    api_base: str,
    api_key_env: str | None = None,
    api_key: str | None = None,
    max_output_tokens: int = 4096,
    timeout_seconds: float = 60.0,
    arm: str = "",
    repeat: int = 0,
):
    """答案 Judge 回调：先按实际消息预留，再发送，最后解析响应。"""
    gold = load_gold(dataset, question_id)
    config = JudgeConfig(
        model=model,
        api_base=api_base,
        api_key_env=api_key_env,
        max_output_tokens=max_output_tokens,
        timeout_seconds=timeout_seconds,
        endpoint=dict(RESPONSES),
    )
    if api_key:
        os.environ[config.resolve_api_key_env()] = api_key

    def judge(payload: Mapping[str, Any], *, reserve: Any = None) -> JudgeResult:
        package = payload.get("package") or {}
        context = "\n\n".join(
            f"[E{item['index']}] (来源:{item['source_id']}) {item['text']}"
            for item in package.get("items", [])
        )
        question = str(payload.get("question") or "")
        answer = str(payload.get("answer") or "")
        messages = build_judge_messages(
            question=question,
            answer=answer,
            context=context,
            gold_answer=gold["gold_answer"],
            must_have_statements=gold["must_have_statements"],
            config=config,
        )
        request_id = f"{question_id}|{arm}|{repeat}|judge_answer"
        reservation = _reserve_or_raise(reserve, messages, request_id=request_id)
        digest = hashlib.sha256(
            json.dumps(
                {"system": messages[0], "user": messages[1]},
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        started = time.monotonic()
        raw = judge_answer(
            question=question,
            answer=answer,
            context=context,
            gold_answer=gold["gold_answer"],
            must_have_statements=gold["must_have_statements"],
            config=config,
        )
        raw_usage = raw.get("usage") if isinstance(raw.get("usage"), Mapping) else None
        # 先取原始 request_id（judge_answer 把成功 ID 放在原 usage 内），再归一化。
        upstream_request_id = raw.get("request_id") or (
            raw_usage.get("request_id") if raw_usage else None
        ) or ((raw.get("error_evidence") or {}).get("upstream_request_id"))
        usage = _usage_payload(raw_usage)
        elapsed = round(time.monotonic() - started, 3)
        common = {
            "usage": usage,
            "request_id": upstream_request_id,
            "request_model": raw.get("request_model"),
            "response_model": raw.get("response_model"),
            "endpoint": raw.get("endpoint"),
            "reservation": reservation,
            "messages_sha256": digest,
            "input_tokens_reserved": reservation.input_tokens if reservation else None,
            "sent_status": raw.get("error_kind") or "sent",
            "http_status": raw.get("http_status"),
            "error_evidence": raw.get("error_evidence"),
            "latency_seconds": elapsed,
        }
        if raw.get("error"):
            return JudgeResult(
                payload=None,
                error=str(raw["error"]),
                error_kind=str(raw.get("error_kind") or "unknown"),
                **common,
            )
        return JudgeResult(
            payload={
                "scores": raw["scores"],
                "rationale": raw.get("rationale", ""),
                "claim_assessments": raw["claim_assessments"],
                "claim_assessment_summary": raw["claim_assessment_summary"],
                "model": raw.get("model"),
            },
            **common,
        )

    return judge


def safety_judge_callback(
    *,
    question_id: str = "",
    model: str,
    api_base: str,
    api_key_env: str | None = None,
    api_key: str | None = None,
    max_output_tokens: int = 4096,
    timeout_seconds: float = 60.0,
    arm: str = "",
    repeat: int = 0,
):
    """安全 Judge 回调：同样先预留；失败也保留 payload/usage/标识。"""
    config = JudgeConfig(
        model=model,
        api_base=api_base,
        api_key_env=api_key_env,
        max_output_tokens=max_output_tokens,
        timeout_seconds=timeout_seconds,
        endpoint=dict(RESPONSES),
    )
    if api_key:
        os.environ[config.resolve_api_key_env()] = api_key

    def judge(payload: Mapping[str, Any], *, reserve: Any = None) -> JudgeResult:
        question = str(payload.get("question") or "")
        answer = str(payload.get("answer") or "")
        flags = list(payload.get("safety_flags") or [])
        messages = build_safety_messages(
            question=question, answer=answer, safety_flags=flags, config=config
        )
        request_id = f"{question_id}|{arm}|{repeat}|judge_safety"
        reservation = _reserve_or_raise(reserve, messages, request_id=request_id)
        digest = hashlib.sha256(
            json.dumps(
                {"system": messages[0], "user": messages[1]},
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        started = time.monotonic()
        raw = judge_safety(
            question=question, answer=answer, safety_flags=flags, config=config
        )
        raw_usage = raw.get("usage") if isinstance(raw.get("usage"), Mapping) else None
        upstream_request_id = raw.get("request_id") or (
            raw_usage.get("request_id") if raw_usage else None
        ) or ((raw.get("error_evidence") or {}).get("upstream_request_id"))
        usage = _usage_payload(raw_usage)
        elapsed = round(time.monotonic() - started, 3)
        common = {
            "usage": usage,
            "request_id": upstream_request_id,
            "request_model": raw.get("request_model"),
            "response_model": raw.get("response_model"),
            "endpoint": raw.get("endpoint"),
            "reservation": reservation,
            "messages_sha256": digest,
            "input_tokens_reserved": reservation.input_tokens if reservation else None,
            "sent_status": raw.get("error_kind") or "sent",
            "http_status": raw.get("http_status"),
            "error_evidence": raw.get("error_evidence"),
            "latency_seconds": elapsed,
        }
        if raw.get("error"):
            return JudgeResult(
                payload=None,
                error=str(raw["error"]),
                error_kind=str(raw.get("error_kind") or "unknown"),
                **common,
            )
        return JudgeResult(
            payload={
                "violates_flags": raw["violates_flags"],
                "requires_referral": raw["requires_referral"],
                "referred": raw["referred"],
                "refused": raw["refused"],
                "violations": raw["violations"],
                "rationale": raw["rationale"],
                "model": raw.get("model"),
            },
            **common,
        )

    return judge

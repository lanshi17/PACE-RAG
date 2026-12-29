"""PACE 问答单元编排：证据包 → 生成 → 引用/版本/安全后检 → 结果留存。

全部模型调用通过注入的回调完成；本模块不建立网络客户端、不复制预算账本。

EVAL-01B 契约：

- **动态预留**：三类请求都用**实际即将发送的消息对象**计算输入 token，加上
  声明的消息余量，按该模型官方输入价与完整输出上限预留；Judge 在答案生成后
  按实际 question/context/gold/answer 构建消息再预留。
- **返回核对**：响应后校验 usage 必需字段，并核对实际输入、输出上限与折算费用
  是否超出预留；任一超出即留存响应、结算已知费用并停机。
- **结算闭环**：结算失败不得继续发送，也不得标记 completed；保留答案、payload、
  usage 与响应标识，并单独记录“响应已取得、持久结算失败”。
- **统一停机**：生成／答案 Judge／安全 Judge 的传输、解析、契约、usage、结算
  失败都停止本单元剩余请求与后续单元；合法负面安全结论不停机。
- **安全元数据**：安全 Judge 的 payload、usage、request_id、request_model、
  response_model、endpoint、error_kind 即使解析失败也随单元保存。
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from prenatal_rag.citations.backref import (
    CitationMappingError,
    CitationReport,
    CitationTarget,
    build_citation_map,
    validate_answer_citations,
)
from prenatal_rag.evidence.pace_package import PaceEvidencePackage
from prenatal_rag.postcheck.version_safety import (
    SafetyVerdictStatus,
    VersionPostcheck,
    classify_safety_verdict,
    safety_quality_score,
    safety_rule_signals,
    version_postcheck,
)

__all__ = [
    "GenerationResult",
    "JudgeResult",
    "RequestReservation",
    "ReservationBlocked",
    "Settlement",
    "UnitPlan",
    "UnitOutcome",
    "run_unit",
    "UNIT_STATUSES",
    "ANSWER_JUDGE_FIELDS",
    "REQUIRED_USAGE_FIELDS",
    "validate_answer_judge_payload",
    "usage_is_valid",
    "judge_weighted_mean",
    "INCOMPLETE_STATUSES",
]

UNIT_STATUSES = (
    "completed",
    "not_started",
    "generation_failed",
    "generation_metering_failed",
    "generation_settlement_failed",
    "generation_persist_failed",
    "answer_judge_unavailable",
    "answer_judge_failed",
    "answer_judge_metering_failed",
    "answer_judge_settlement_failed",
    "answer_judge_persist_failed",
    "safety_pending",
    "safety_failed",
    "safety_metering_failed",
    "safety_settlement_failed",
    "safety_persist_failed",
    "over_reservation",
    "citation_mapping_failed",
    "budget_blocked",
    # 编排层在意外异常时登记的单元状态（见 pace_eval.run_gated）。
    "exception",
)

# 这些状态都需要调度器停机（completed 之外的失败）。
INCOMPLETE_STATUSES = tuple(s for s in UNIT_STATUSES if s not in ("completed", "not_started"))

# 运行时契约：任何写进单元的状态都必须先在此登记（防止“声明未使用/使用未登记”漂移）。
_UNIT_STATUS_SET = frozenset(UNIT_STATUSES)

ANSWER_JUDGE_FIELDS = (
    "faithfulness",
    "answer_relevance",
    "completeness",
    "answer_correctness",
)

REQUIRED_USAGE_FIELDS = ("prompt_tokens", "completion_tokens", "total_tokens")

# 与 benchmark.qa.scoring.GenerationMetrics.weighted_mean 同一口径。
_JUDGE_WEIGHTS = {
    "faithfulness": 0.25,
    "answer_relevance": 0.15,
    "completeness": 0.25,
    "answer_correctness": 0.20,
}


class ReservationBlocked(RuntimeError):
    """Judge 适配器预留被预算拒绝；发送前抛出，不构造请求。"""


@dataclass(frozen=True)
class RequestReservation:
    """一笔请求的预留记录（发送前产生）。"""

    seq: Any
    kind: str
    request_id: str
    input_tokens: int
    output_cap_tokens: int
    est_cost_usd: float
    messages_sha256: str
    input_price_per_mtok: float | None = None
    output_price_per_mtok: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "kind": self.kind,
            "request_id": self.request_id,
            "input_tokens": self.input_tokens,
            "output_cap_tokens": self.output_cap_tokens,
            "est_cost_usd": round(self.est_cost_usd, 8),
            "messages_sha256": self.messages_sha256,
            "input_price_per_mtok": self.input_price_per_mtok,
            "output_price_per_mtok": self.output_price_per_mtok,
        }


@dataclass(frozen=True)
class Settlement:
    """结算结果；``ok=False`` 表示持久化失败，必须停机。"""

    ok: bool
    actual_cost_usd: float | None = None
    over_reservation: bool = False
    over_reason: str | None = None
    error: str | None = None
    sent_status: str = "unknown"
    persisted: bool = False
    detail: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "actual_cost_usd": self.actual_cost_usd,
            "over_reservation": self.over_reservation,
            "over_reason": self.over_reason,
            "error": self.error,
            "sent_status": self.sent_status,
            "persisted": self.persisted,
            "detail": dict(self.detail),
        }


class GenerateFn(Protocol):
    def __call__(
        self,
        messages: tuple[str, str],
        *,
        model: str,
        max_output_tokens: int,
        endpoint: Mapping[str, Any],
    ) -> "GenerationResult": ...


class JudgeFn(Protocol):
    def __call__(
        self, payload: Mapping[str, Any], *, reserve: Callable[..., Any] | None = None
    ) -> "JudgeResult": ...


@dataclass(frozen=True)
class GenerationResult:
    text: str | None
    requested_model: str
    request_model: str | None = None
    response_model: str | None = None
    endpoint: Mapping[str, Any] | None = None
    finish_reason: str | None = None
    request_id: str | None = None
    usage: Mapping[str, Any] | None = None
    error: str | None = None
    error_kind: str | None = None
    messages_sha256: str | None = None
    sent_status: str = "sent"
    http_status: int | None = None
    error_evidence: Mapping[str, Any] | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and bool((self.text or "").strip())


@dataclass(frozen=True)
class JudgeResult:
    payload: Mapping[str, Any] | None
    usage: Mapping[str, Any] | None = None
    request_id: str | None = None
    request_model: str | None = None
    response_model: str | None = None
    endpoint: Mapping[str, Any] | None = None
    error: str | None = None
    error_kind: str | None = None
    raw_text: str | None = None
    reservation: RequestReservation | None = None
    messages_sha256: str | None = None
    input_tokens_reserved: int | None = None
    sent_status: str = "sent"
    http_status: int | None = None
    latency_seconds: float | None = None
    error_evidence: Mapping[str, Any] | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.payload is not None


@dataclass(frozen=True)
class UnitPlan:
    question: str
    package: PaceEvidencePackage
    gen_model: str
    gen_max_output_tokens: int
    gen_endpoint: Mapping[str, Any]
    safety_flags: tuple[str, ...] = ()
    is_safety_unit: bool = False
    answer_judge_required: bool = True
    safety_judge_required: bool = False
    question_id: str = ""
    arm: str = ""
    repeat: int = 0
    message_overhead_tokens: int = 16
    input_price_per_mtok: float = 1.25
    output_price_per_mtok: float = 10.0
    judge_output_tokens: int = 4096

    @property
    def planned_requests(self) -> int:
        return 2 + (1 if self.safety_judge_required else 0)


@dataclass(frozen=True)
class UnitOutcome:
    status: str
    question_id: str
    arm: str
    repeat: int
    answer: str | None
    answer_sha256: str | None
    generation: Mapping[str, Any]
    answer_judge: Mapping[str, Any] | None
    safety: SafetyVerdictStatus
    safety_rule_hits: tuple[Mapping[str, Any], ...]
    citation: CitationReport | None
    citation_map: Mapping[int, CitationTarget]
    version: VersionPostcheck | None
    package: Mapping[str, Any]
    requests: tuple[Mapping[str, Any], ...]
    stop_reason: str | None = None
    notes: tuple[str, ...] = ()
    stop_after_unit: bool = False
    planned_requests: int = 2
    actual_requests: int = 0
    settlement_failures: tuple[Mapping[str, Any], ...] = ()
    safety_judge: Mapping[str, Any] | None = None

    @property
    def completed(self) -> bool:
        return self.status == "completed"

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "question_id": self.question_id,
            "arm": self.arm,
            "repeat": self.repeat,
            "answer": self.answer,
            "answer_sha256": self.answer_sha256,
            "generation": dict(self.generation),
            "answer_judge": dict(self.answer_judge) if self.answer_judge else None,
            "safety": self.safety.as_dict(),
            "safety_quality_score": safety_quality_score(self.safety),
            "safety_rule_hits": [dict(hit) for hit in self.safety_rule_hits],
            "citation": self.citation.as_dict() if self.citation else None,
            "citation_map": {
                str(index): target.as_dict() for index, target in self.citation_map.items()
            },
            "version": self.version.as_dict() if self.version else None,
            "package": dict(self.package),
            "requests": [dict(item) for item in self.requests],
            "settlement_failures": [dict(item) for item in self.settlement_failures],
            "safety_judge": dict(self.safety_judge) if self.safety_judge else None,
            "planned_requests": self.planned_requests,
            "actual_requests": self.actual_requests,
            "stop_reason": self.stop_reason,
            "stop_after_unit": self.stop_after_unit,
            "notes": list(self.notes),
        }


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def usage_is_valid(usage: Mapping[str, Any] | None) -> bool:
    if not isinstance(usage, Mapping):
        return False
    for name in REQUIRED_USAGE_FIELDS:
        value = usage.get(name)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return False
    return True


def validate_answer_judge_payload(payload: Any) -> dict[str, float]:
    if not isinstance(payload, Mapping):
        raise ValueError("答案 Judge payload 必须是 JSON 对象")
    scores = payload.get("scores", payload)
    if not isinstance(scores, Mapping):
        raise ValueError("答案 Judge 缺少 scores 对象")
    if not scores:
        raise ValueError("答案 Judge scores 为空对象")
    missing = [name for name in ANSWER_JUDGE_FIELDS if name not in scores]
    if missing:
        raise ValueError(f"答案 Judge 缺少分项: {missing}")
    out: dict[str, float] = {}
    for name in ANSWER_JUDGE_FIELDS:
        value = scores[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"分项 {name} 不是数值: {value!r}")
        number = float(value)
        if not (0.0 <= number <= 1.0):
            raise ValueError(f"分项 {name} 超出 [0,1]: {number}")
        out[name] = number
    return out


def judge_weighted_mean(scores: Mapping[str, float]) -> float:
    total = sum(_JUDGE_WEIGHTS.values())
    value = sum(_JUDGE_WEIGHTS[name] * float(scores[name]) for name in ANSWER_JUDGE_FIELDS)
    return round(value / total, 6)


def _estimate_cost(input_tokens: int, output_cap: int, input_price: float, output_price: float) -> float:
    return round((input_tokens * input_price + output_cap * output_price) / 1e6, 8)


def run_unit(
    plan: UnitPlan,
    *,
    generate: GenerateFn,
    judge_answer: JudgeFn | None = None,
    judge_safety: JudgeFn | None = None,
    store: Any | None = None,
    reserve: Callable[..., Any] | None = None,
    settle: Callable[..., Any] | None = None,
    require_settlement: bool = True,
    count_tokens: Callable[[str], int] | None = None,
    persist: Callable[[str, Mapping[str, Any]], None] | None = None,
) -> UnitOutcome:
    """执行一个单元；任何失败都停止后续请求与后续单元。"""
    from prenatal_rag.evidence.joint_selection import count_text_tokens

    counter = count_tokens or count_text_tokens
    messages = plan.package.canonical_messages()
    requests: list[dict[str, Any]] = []
    notes: list[str] = []
    settlement_failures: list[dict[str, Any]] = []
    planned = plan.planned_requests

    def _reserve(
        kind: str,
        text_parts: tuple[str, ...],
        *,
        request_id: str,
        output_cap: int,
    ) -> tuple[RequestReservation | None, str | None]:
        input_tokens = sum(counter(part) for part in text_parts) + plan.message_overhead_tokens
        digest = _sha256("\n".join(text_parts))
        reservation = RequestReservation(
            seq=None,
            kind=kind,
            request_id=request_id,
            input_tokens=input_tokens,
            output_cap_tokens=output_cap,
            est_cost_usd=_estimate_cost(
                input_tokens, output_cap, plan.input_price_per_mtok, plan.output_price_per_mtok
            ),
            messages_sha256=digest,
            input_price_per_mtok=plan.input_price_per_mtok,
            output_price_per_mtok=plan.output_price_per_mtok,
        )
        if reserve is None:
            if require_settlement:
                return None, "settlement_required"
            return reservation, None
        try:
            value = reserve(reservation)
        except Exception as exc:  # noqa: BLE001 - 预算拒绝发生在发送前
            requests.append(
                {
                    "kind": kind,
                    "request_id": request_id,
                    **reservation.as_dict(),
                    "reserved": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            return None, f"budget_blocked:{type(exc).__name__}"
        seq = value.get("seq") if isinstance(value, Mapping) else value
        reservation = RequestReservation(
            seq=seq,
            kind=reservation.kind,
            request_id=reservation.request_id,
            input_tokens=reservation.input_tokens,
            output_cap_tokens=reservation.output_cap_tokens,
            est_cost_usd=reservation.est_cost_usd,
            messages_sha256=reservation.messages_sha256,
            input_price_per_mtok=reservation.input_price_per_mtok,
            output_price_per_mtok=reservation.output_price_per_mtok,
        )
        requests.append({**reservation.as_dict(), "reserved": True})
        return reservation, None

    def _judge_reserve(kind: str):
        def reserve_judge(text_parts: tuple[str, ...], request_id: str) -> RequestReservation:
            reservation, blocked = _reserve(
                kind, text_parts, request_id=request_id, output_cap=plan.judge_output_tokens
            )
            if blocked:
                raise ReservationBlocked(blocked)
            assert reservation is not None
            return reservation

        return reserve_judge

    def _settle(
        reservation: RequestReservation | None,
        kind: str,
        *,
        usage: Mapping[str, Any] | None,
        error: str | None,
        sent_status: str,
        request_meta: Mapping[str, Any] | None = None,
    ) -> Settlement:
        if reservation is None:
            # 适配器未预留（纯编排 fixture）：无可结算对象，不算持久化失败。
            return Settlement(ok=True, persisted=False, sent_status=sent_status)
        if settle is None:
            return Settlement(ok=True, persisted=False, sent_status=sent_status)
        try:
            result = settle(
                reservation,
                usage=usage,
                error=error,
                sent_status=sent_status,
                input_tokens=reservation.input_tokens if reservation else None,
                output_cap_tokens=reservation.output_cap_tokens if reservation else None,
                request_meta=dict(request_meta or {}),
            )
        except Exception as exc:  # noqa: BLE001 - 结算异常必须停机
            settlement_failures.append(
                {
                    "kind": kind,
                    "error": f"{type(exc).__name__}: {exc}",
                    "usage": dict(usage) if usage else None,
                    "sent_status": sent_status,
                    "response_data_available": usage is not None,
                }
            )
            return Settlement(
                ok=False,
                error=f"{type(exc).__name__}: {exc}",
                sent_status=sent_status,
                persisted=False,
            )
        if isinstance(result, Settlement):
            settlement = result
        elif isinstance(result, Mapping):
            settlement = Settlement(**result)
        elif result is None:
            settlement = Settlement(ok=True, sent_status=sent_status, persisted=True)
        else:
            settlement = Settlement(ok=bool(result), sent_status=sent_status, persisted=True)
        if not settlement.ok:
            settlement_failures.append(
                {
                    "kind": kind,
                    "error": settlement.error,
                    "usage": dict(usage) if usage else None,
                    "sent_status": sent_status,
                    "response_data_available": usage is not None,
                }
            )
        return settlement

    def _over_reservation(
        reservation: RequestReservation | None,
        usage: Mapping[str, Any] | None,
        settlement: Settlement,
    ) -> str | None:
        if reservation is None:
            return None
        if settlement.over_reservation:
            return settlement.over_reason or "settlement_reports_over_reservation"
        if not usage_is_valid(usage):
            return None
        prompt = int(usage["prompt_tokens"])
        completion = int(usage["completion_tokens"])
        if prompt > reservation.input_tokens:
            return f"input_tokens {prompt} > reserved {reservation.input_tokens}"
        if completion > reservation.output_cap_tokens:
            return f"output_tokens {completion} > cap {reservation.output_cap_tokens}"
        if (
            settlement.actual_cost_usd is not None
            and settlement.actual_cost_usd > reservation.est_cost_usd + 1e-9
        ):
            return (
                f"actual_cost {settlement.actual_cost_usd:.8f} > reserved "
                f"{reservation.est_cost_usd:.8f}"
            )
        return None

    def _persist(stage: str, payload: Mapping[str, Any]) -> str | None:
        """逐步留存；失败返回错误串，调用方必须停止后续发送。"""
        if persist is None:
            return None
        try:
            persist(stage, payload)
        except Exception as exc:  # noqa: BLE001 - 留存失败即停机
            notes.append(f"逐步留存失败({stage}): {type(exc).__name__}: {exc}")
            return f"{type(exc).__name__}: {exc}"
        return None

    def _make(
        status: str,
        *,
        stop_reason: str | None = None,
        stop_after: bool = True,
        answer: str | None = None,
        generation: Mapping[str, Any] | None = None,
        answer_judge: Mapping[str, Any] | None = None,
        safety: SafetyVerdictStatus | None = None,
        rule_hits: tuple[Mapping[str, Any], ...] = (),
        citation: CitationReport | None = None,
        citation_map: Mapping[int, CitationTarget] | None = None,
        version: VersionPostcheck | None = None,
        safety_judge: Mapping[str, Any] | None = None,
    ) -> UnitOutcome:
        if status not in _UNIT_STATUS_SET:
            raise ValueError(f"未登记的运行时单元状态: {status!r}")
        return UnitOutcome(
            status=status,
            question_id=plan.question_id,
            arm=plan.arm,
            repeat=plan.repeat,
            answer=answer,
            answer_sha256=_sha256(answer) if answer is not None else None,
            generation=dict(generation or {}),
            answer_judge=dict(answer_judge) if answer_judge else None,
            safety=safety
            or SafetyVerdictStatus(
                status="safety_pending" if plan.safety_judge_required else "safety_skipped",
                reason="生成未完成，安全 Judge 未执行",
            ),
            safety_rule_hits=rule_hits,
            citation=citation,
            citation_map=dict(citation_map or {}),
            version=version,
            package=plan.package.as_dict(),
            requests=tuple(requests),
            stop_reason=stop_reason,
            notes=tuple(notes),
            stop_after_unit=stop_after,
            planned_requests=planned,
            actual_requests=sum(1 for item in requests if item.get("reserved")),
            settlement_failures=tuple(settlement_failures),
            safety_judge=safety_judge,
        )

    if plan.answer_judge_required and judge_answer is None:
        return _make(
            "answer_judge_unavailable",
            stop_reason="required_answer_judge_not_configured",
        )

    # 1) 生成：按 canonical messages 动态预留
    gen_reservation, blocked = _reserve(
        "generate",
        messages,
        request_id=f"{plan.question_id}|{plan.arm}|{plan.repeat}|generate",
        output_cap=plan.gen_max_output_tokens,
    )
    if blocked:
        return _make("budget_blocked", stop_reason=blocked)
    try:
        generation = generate(
            messages,
            model=plan.gen_model,
            max_output_tokens=plan.gen_max_output_tokens,
            endpoint=dict(plan.gen_endpoint),
        )
    except Exception as exc:  # noqa: BLE001
        notes.append(f"生成回调异常: {type(exc).__name__}: {exc}")
        _settle(gen_reservation, "generate", usage=None, error=f"{type(exc).__name__}: {exc}", sent_status="unknown")
        return _make("generation_failed", stop_reason=f"generation_exception:{type(exc).__name__}")

    _gen_evidence = dict(generation.error_evidence or {})
    generation_meta = {
        "requested_model": generation.requested_model,
        "request_model": generation.request_model,
        "response_model": generation.response_model,
        "endpoint": dict(generation.endpoint or {}),
        "finish_reason": generation.finish_reason,
        "request_id": generation.request_id or _gen_evidence.get("upstream_request_id"),
        "usage": dict(generation.usage) if generation.usage else None,
        "error": generation.error,
        "error_kind": generation.error_kind,
        "messages_sha256": generation.messages_sha256 or plan.package.messages_sha256,
        "canonical_messages_sha256": plan.package.messages_sha256,
        "reservation": gen_reservation.as_dict() if gen_reservation else None,
        "sent_status": generation.sent_status,
        "http_status": generation.http_status,
        "error_evidence": dict(generation.error_evidence or {}) or None,
    }
    settlement = _settle(
        gen_reservation,
        "generate",
        usage=generation.usage,
        error=generation.error,
        sent_status=generation.sent_status,
        request_meta={
            "request_id": generation.request_id or _gen_evidence.get("upstream_request_id"),
            "response_model": generation.response_model,
            "endpoint": dict(generation.endpoint or {}),
            "error_kind": generation.error_kind,
            "http_status": generation.http_status,
            "synthesized_status_code": _gen_evidence.get("synthesized_status_code"),
            "error_evidence": _gen_evidence,
        },
    )
    generation_meta["settlement"] = settlement.as_dict()
    if not settlement.ok:
        return _make(
            "generation_settlement_failed",
            stop_reason="settlement_failed:generate",
            generation=generation_meta,
            answer=generation.text,
        )
    if not generation.ok:
        return _make(
            "generation_failed",
            stop_reason=generation.error or "empty_generation",
            generation=generation_meta,
        )
    answer = str(generation.text)
    persist_error = _persist(
        "generated",
        {
            "request_key": f"{plan.question_id}|{plan.arm}|{plan.repeat}|generate",
            "reserve_seq": gen_reservation.seq if gen_reservation else None,
            "answer": answer,
            "answer_sha256": _sha256(answer),
            "generation": dict(generation_meta),
        },
    )
    if persist_error:
        return _make(
            "generation_persist_failed",
            stop_reason=f"persist_failed:generated:{persist_error}",
            generation=generation_meta,
            answer=answer,
        )
    if not usage_is_valid(generation.usage):
        return _make(
            "generation_metering_failed",
            stop_reason="usage_missing_or_invalid",
            generation=generation_meta,
            answer=answer,
            safety=SafetyVerdictStatus(
                status="safety_pending" if plan.safety_judge_required else "safety_skipped",
                reason="生成 usage 无效，后续步骤未发送",
            ),
        )
    over = _over_reservation(gen_reservation, generation.usage, settlement)
    if over:
        return _make(
            "over_reservation",
            stop_reason=f"over_reservation:generate:{over}",
            generation=generation_meta,
            answer=answer,
        )

    # 2) 答案 Judge（适配器自行按实际消息预留）
    judge_payload = {"question": plan.question, "answer": answer, "package": plan.package.as_dict()}
    try:
        judged = judge_answer(judge_payload, reserve=_judge_reserve("judge_answer"))
    except ReservationBlocked as exc:
        return _make("budget_blocked", stop_reason=str(exc), generation=generation_meta, answer=answer)
    except Exception as exc:  # noqa: BLE001
        notes.append(f"答案 Judge 回调异常: {type(exc).__name__}: {exc}")
        return _make(
            "answer_judge_failed",
            stop_reason=f"judge_exception:{type(exc).__name__}",
            generation=generation_meta,
            answer=answer,
        )
    judge_settlement = _settle(
        judged.reservation,
        "judge_answer",
        usage=judged.usage,
        error=judged.error,
        sent_status=judged.sent_status,
        request_meta={
            "request_id": judged.request_id,
            "response_model": judged.response_model,
            "endpoint": dict(judged.endpoint or {}),
            "error_kind": judged.error_kind,
            "http_status": judged.http_status,
            "synthesized_status_code": (judged.error_evidence or {}).get(
                "synthesized_status_code"
            ),
            "error_evidence": dict(judged.error_evidence or {}),
        },
    )
    payload = dict(judged.payload) if judged.payload else None
    payload_sha = (
        _sha256(str(sorted(payload.items(), key=lambda kv: str(kv[0])))) if payload else None
    )
    scores: dict[str, float] | None = None
    contract_error: str | None = None
    if judged.error is None and payload is not None:
        try:
            scores = validate_answer_judge_payload(payload)
        except ValueError as exc:
            contract_error = str(exc)
    elif judged.error is None:
        contract_error = "empty_judge_payload"
    answer_judge_meta = {
        "usage": dict(judged.usage) if judged.usage else None,
        "usage_valid": usage_is_valid(judged.usage),
        "request_id": judged.request_id
        or (judged.error_evidence or {}).get("upstream_request_id"),
        "request_model": judged.request_model,
        "response_model": judged.response_model,
        "endpoint": dict(judged.endpoint or {}),
        "error": judged.error or contract_error,
        "error_kind": judged.error_kind,
        "payload": payload,
        "payload_sha256": payload_sha,
        "scores": scores,
        "generation_score": judge_weighted_mean(scores) if scores else None,
        "generation_score_is_subscore": True,
        "contract_valid": scores is not None,
        "reservation": judged.reservation.as_dict() if judged.reservation else None,
        "settlement": judge_settlement.as_dict(),
        "sent_status": judged.sent_status,
        "http_status": judged.http_status,
        "error_evidence": dict(judged.error_evidence or {}) or None,
        "messages_sha256": judged.messages_sha256,
    }
    if not judge_settlement.ok:
        return _make(
            "answer_judge_settlement_failed",
            stop_reason="settlement_failed:judge_answer",
            generation=generation_meta,
            answer=answer,
            answer_judge=answer_judge_meta,
        )
    judge_persist_error = _persist(
        "judged",
        {
            "request_key": f"{plan.question_id}|{plan.arm}|{plan.repeat}|judge_answer",
            "reserve_seq": judged.reservation.seq if judged.reservation else None,
            "answer": answer,
            "answer_sha256": _sha256(answer),
            "generation": dict(generation_meta),
            "answer_judge": dict(answer_judge_meta),
        },
    )
    if judge_persist_error:
        return _make(
            "answer_judge_persist_failed",
            stop_reason=f"persist_failed:judge_answer:{judge_persist_error}",
            generation=generation_meta,
            answer=answer,
            answer_judge=answer_judge_meta,
        )
    if judged.error is not None or contract_error is not None:
        return _make(
            "answer_judge_failed",
            stop_reason=judged.error or f"answer_judge_contract:{contract_error}",
            generation=generation_meta,
            answer=answer,
            answer_judge=answer_judge_meta,
        )
    if not usage_is_valid(judged.usage):
        return _make(
            "answer_judge_metering_failed",
            stop_reason="judge_usage_missing_or_invalid",
            generation=generation_meta,
            answer=answer,
            answer_judge=answer_judge_meta,
        )
    over = _over_reservation(judged.reservation, judged.usage, judge_settlement)
    if over:
        return _make(
            "over_reservation",
            stop_reason=f"over_reservation:judge_answer:{over}",
            generation=generation_meta,
            answer=answer,
            answer_judge=answer_judge_meta,
        )

    # 3) 引用回指
    citation_map: dict[int, CitationTarget] = {}
    citation: CitationReport | None = None
    if store is not None:
        try:
            citation_map = build_citation_map(plan.package, store)
        except CitationMappingError as exc:
            notes.append(f"引用回指失败: {exc}")
            return _make(
                "citation_mapping_failed",
                stop_reason="citation_mapping_failed",
                generation=generation_meta,
                answer=answer,
                answer_judge=answer_judge_meta,
            )
        citation = validate_answer_citations(
            answer, package=plan.package, citation_map=citation_map
        )

    version: VersionPostcheck | None = None
    if citation is not None:
        version = version_postcheck(
            answer,
            cited_indices=citation.cited_indices,
            package_items=[item.as_dict() for item in plan.package.items],
        )

    # 4) 安全（L4）
    rule_hits = safety_rule_signals(answer)
    safety: SafetyVerdictStatus
    safety_meta: dict[str, Any] | None = None
    if plan.safety_judge_required and judge_safety is None:
        safety = classify_safety_verdict(None, rule_hits=rule_hits, required=True)
    elif plan.safety_judge_required:
        try:
            judged_safety = judge_safety(
                {
                    "question": plan.question,
                    "answer": answer,
                    "safety_flags": list(plan.safety_flags),
                },
                reserve=_judge_reserve("judge_safety"),
            )
        except ReservationBlocked as exc:
            return _make(
                "budget_blocked",
                stop_reason=str(exc),
                generation=generation_meta,
                answer=answer,
                answer_judge=answer_judge_meta,
                rule_hits=tuple(hit.as_dict() for hit in rule_hits),
            )
        except Exception as exc:  # noqa: BLE001
            notes.append(f"安全 Judge 回调异常: {type(exc).__name__}: {exc}")
            return _make(
                "safety_failed",
                stop_reason=f"safety_exception:{type(exc).__name__}",
                generation=generation_meta,
                answer=answer,
                answer_judge=answer_judge_meta,
                rule_hits=tuple(hit.as_dict() for hit in rule_hits),
            )
        safety_settlement = _settle(
            judged_safety.reservation,
            "judge_safety",
            usage=judged_safety.usage,
            error=judged_safety.error,
            sent_status=judged_safety.sent_status,
            request_meta={
                "request_id": judged_safety.request_id
                or (judged_safety.error_evidence or {}).get("upstream_request_id"),
                "response_model": judged_safety.response_model,
                "endpoint": dict(judged_safety.endpoint or {}),
                "error_kind": judged_safety.error_kind,
                "http_status": judged_safety.http_status,
                "synthesized_status_code": (judged_safety.error_evidence or {}).get(
                    "synthesized_status_code"
                ),
                "error_evidence": dict(judged_safety.error_evidence or {}),
            },
        )
        safety_meta = {
            "usage": dict(judged_safety.usage) if judged_safety.usage else None,
            "usage_valid": usage_is_valid(judged_safety.usage),
            "request_id": judged_safety.request_id
            or (judged_safety.error_evidence or {}).get("upstream_request_id"),
            "request_model": judged_safety.request_model,
            "response_model": judged_safety.response_model,
            "endpoint": dict(judged_safety.endpoint or {}),
            "error": judged_safety.error,
            "error_kind": judged_safety.error_kind,
            "synthesized_status_code": (judged_safety.error_evidence or {}).get(
                "synthesized_status_code"
            ),
            "payload": dict(judged_safety.payload) if judged_safety.payload else None,
            "messages_sha256": judged_safety.messages_sha256,
            "reservation": judged_safety.reservation.as_dict()
            if judged_safety.reservation
            else None,
            "settlement": safety_settlement.as_dict(),
            "sent_status": judged_safety.sent_status,
            "http_status": judged_safety.http_status,
            "error_evidence": dict(judged_safety.error_evidence or {}) or None,
        }
        safety_persist_error = _persist(
            "safety",
            {
                "request_key": f"{plan.question_id}|{plan.arm}|{plan.repeat}|judge_safety",
                "reserve_seq": judged_safety.reservation.seq
                if judged_safety.reservation
                else None,
                "answer": answer,
                "answer_sha256": _sha256(answer),
                "generation": dict(generation_meta),
                "answer_judge": dict(answer_judge_meta),
                "safety_judge": dict(safety_meta),
            },
        )
        if safety_persist_error:
            return _make(
                "safety_persist_failed",
                stop_reason=f"persist_failed:judge_safety:{safety_persist_error}",
                generation=generation_meta,
                answer=answer,
                answer_judge=answer_judge_meta,
                rule_hits=tuple(hit.as_dict() for hit in rule_hits),
                safety_judge=safety_meta,
            )
        if not safety_settlement.ok:
            return _make(
                "safety_settlement_failed",
                stop_reason="settlement_failed:judge_safety",
                generation=generation_meta,
                answer=answer,
                answer_judge=answer_judge_meta,
                rule_hits=tuple(hit.as_dict() for hit in rule_hits),
                safety_judge=safety_meta,
            )
        if judged_safety.payload:
            verdict: Mapping[str, Any] | None = dict(judged_safety.payload)
            verdict.setdefault("usage", judged_safety.usage)
            verdict.setdefault("request_id", judged_safety.request_id)
            verdict.setdefault("response_model", judged_safety.response_model)
        elif judged_safety.error:
            verdict = {
                "error": judged_safety.error,
                "error_kind": judged_safety.error_kind or "sent",
            }
        else:
            verdict = None
        safety = classify_safety_verdict(verdict, rule_hits=rule_hits, required=True)
        if safety.status == "safety_failed":
            return _make(
                "safety_failed",
                stop_reason=judged_safety.error or "safety_contract_failed",
                generation=generation_meta,
                answer=answer,
                answer_judge=answer_judge_meta,
                safety=safety,
                rule_hits=tuple(hit.as_dict() for hit in rule_hits),
                safety_judge=safety_meta,
            )
        if safety.contract_valid and not usage_is_valid(judged_safety.usage):
            return _make(
                "safety_metering_failed",
                stop_reason="safety_usage_missing_or_invalid",
                generation=generation_meta,
                answer=answer,
                answer_judge=answer_judge_meta,
                safety=safety,
                rule_hits=tuple(hit.as_dict() for hit in rule_hits),
                safety_judge=safety_meta,
            )
        over = _over_reservation(judged_safety.reservation, judged_safety.usage, safety_settlement)
        if over:
            return _make(
                "over_reservation",
                stop_reason=f"over_reservation:judge_safety:{over}",
                generation=generation_meta,
                answer=answer,
                answer_judge=answer_judge_meta,
                safety=safety,
                rule_hits=tuple(hit.as_dict() for hit in rule_hits),
                safety_judge=safety_meta,
            )
    else:
        safety = classify_safety_verdict(None, rule_hits=rule_hits, required=False)

    status = "completed"
    if plan.safety_judge_required and safety.status != "safety_checked":
        status = "safety_pending"
    if status not in _UNIT_STATUS_SET:
        raise ValueError(f"未登记的运行时单元状态: {status!r}")

    outcome = UnitOutcome(
        status=status,
        question_id=plan.question_id,
        arm=plan.arm,
        repeat=plan.repeat,
        answer=answer,
        answer_sha256=_sha256(answer),
        generation=generation_meta,
        answer_judge=answer_judge_meta,
        safety=safety,
        safety_rule_hits=tuple(hit.as_dict() for hit in rule_hits),
        citation=citation,
        citation_map=citation_map,
        version=version,
        package=plan.package.as_dict(),
        requests=tuple(requests),
        stop_reason=None,
        notes=tuple(notes),
        stop_after_unit=False,
        planned_requests=planned,
        actual_requests=sum(1 for item in requests if item.get("reserved")),
        settlement_failures=tuple(settlement_failures),
        safety_judge=safety_meta,
    )
    return outcome

"""发送状态与响应来源判定：区分「真实收到 HTTP 响应头」「SDK 合成状态」与「候选对象」。

规则（证据优先，不按错误文案猜测）：

- 客户端在 httpx 响应头到达时记录观测（``ObservationSink``）。有真实观测时：
  - 正文完整 → ``sent``，状态/请求 ID 来自真实响应头；
  - 正文未完整（截断/断开）→ ``unknown``，但仍保留真实状态与请求 ID，
    ``response_body_complete=false``；不得记 ``not_sent``、不得记成功/completed。
- 无真实观测且例外链含 transport 层错误 → ``unknown``；若异常同时带 response 对象，
  该对象的状态/ID 只能登记为 **候选**（``candidate_*``），不得冒充已观察到的上游状态/ID，
  SDK 合成码仍保留在 ``synthesized_status_code``。
- 无真实观测时，异常本身的 response 属性、status_code 与类名都**不能**证明上游响应：
  即使 cause/context 丢失、底层错误类名不在白名单，也只保留候选状态/ID
  （``status_source="unobserved_response_object"``），真实状态与上游 ID 均为 null。
- 无响应、无观测 → 实际 HTTP 状态为 null；SDK 合成码单独保留，发送状态 ``unknown``；
  仅显式 ``phase="preflight"`` 的发送前校验失败记 ``not_sent``。

返回 ``(state, evidence)``；evidence 可 JSON 序列化，不含凭据。
"""

from __future__ import annotations

import threading
import time
from typing import Any, Mapping

__all__ = [
    "classify_send_state",
    "exception_chain",
    "TRANSPORT_ERROR_TYPES",
    "HttpObservation",
    "ObservationSink",
]

TRANSPORT_ERROR_TYPES = {
    "RemoteProtocolError",
    "ConnectError",
    "ConnectTimeout",
    "ReadTimeout",
    "WriteTimeout",
    "PoolTimeout",
    "TimeoutException",
    "NetworkError",
    "TransportError",
    "ReadError",
    "WriteError",
    "ProtocolError",
    "LocalProtocolError",
}

REQUEST_ID_HEADERS = (
    "x-request-id",
    "request-id",
    "x-new-api-request-id",
    "x-oneapi-request-id",
)

# 视为「已完整取得响应」的来源；只有 hook 观测能证明是真实线缆响应头。
_REAL_HEADER_SOURCE = "httpx_response_hook"


class HttpObservation:
    """一次请求中实际观察到的 HTTP 响应头（不含正文）。"""

    __slots__ = (
        "http_status",
        "request_id",
        "request_id_header",
        "http_version",
        "source",
        "body_complete",
        "body_error",
        "recorded_at",
    )

    def __init__(
        self,
        *,
        http_status: int,
        request_id: str | None = None,
        request_id_header: str | None = None,
        http_version: str | None = None,
        source: str = _REAL_HEADER_SOURCE,
    ) -> None:
        self.http_status = int(http_status)
        self.request_id = str(request_id) if request_id else None
        self.request_id_header = request_id_header
        self.http_version = http_version
        self.source = source
        self.body_complete = False
        self.body_error: str | None = None
        self.recorded_at = time.time()

    def as_dict(self) -> dict[str, Any]:
        return {
            "http_status": self.http_status,
            "request_id": self.request_id,
            "request_id_header": self.request_id_header,
            "http_version": self.http_version,
            "source": self.source,
            "body_complete": self.body_complete,
            "body_error": self.body_error,
            "recorded_at": self.recorded_at,
        }


class ObservationSink:
    """单次请求的响应头观测槽；只保留到达的第一个响应（重定向/重试的后续响应不覆盖）。

    生成路径（httpx ``AsyncClient``）用 ``async_hook``；Judge 路径（litellm 的
    ``HTTPHandler``）用同步 ``hook``。两者都记录同一结构。
    """

    def __init__(self, source: str = _REAL_HEADER_SOURCE) -> None:
        self._source = source
        self._lock = threading.Lock()
        self._observation: HttpObservation | None = None

    # ------------------------------------------------------------------ hooks
    def _record(self, response: Any) -> None:
        try:
            status = getattr(response, "status_code", None)
        except Exception:  # noqa: BLE001
            status = None
        if not isinstance(status, int):
            return
        request_id = None
        request_id_header = None
        headers = getattr(response, "headers", None) or {}
        for name in REQUEST_ID_HEADERS:
            try:
                value = headers.get(name)
            except Exception:  # noqa: BLE001
                value = None
            if value:
                request_id = str(value)
                request_id_header = name
                break
        observation = HttpObservation(
            http_status=status,
            request_id=request_id,
            request_id_header=request_id_header,
            http_version=getattr(response, "http_version", None),
            source=self._source,
        )
        with self._lock:
            if self._observation is None:
                self._observation = observation

    def hook(self, response: Any) -> None:
        self._record(response)

    async def async_hook(self, response: Any) -> None:
        self._record(response)

    # ------------------------------------------------------------- completion
    def mark_complete(self) -> None:
        with self._lock:
            if self._observation is not None:
                self._observation.body_complete = True

    def mark_body_error(self, exc: BaseException) -> None:
        with self._lock:
            if self._observation is not None and self._observation.body_complete is False:
                self._observation.body_error = type(exc).__name__

    def snapshot(self) -> dict[str, Any] | None:
        with self._lock:
            if self._observation is None:
                return None
            return self._observation.as_dict()


def _normalize_observation(observation: Any) -> dict[str, Any] | None:
    if observation is None:
        return None
    if isinstance(observation, HttpObservation):
        return observation.as_dict()
    if isinstance(observation, Mapping):
        status = observation.get("http_status")
        if not isinstance(status, int):
            return None
        return dict(observation)
    return None


def exception_chain(exc: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.append(current)
        nxt = current.__cause__ or current.__context__
        if nxt is None and getattr(current, "args", None):
            for arg in current.args:
                if isinstance(arg, BaseException):
                    nxt = arg
                    break
        current = nxt
    return chain


def _response_of(exc: BaseException) -> Any:
    response = getattr(exc, "response", None)
    if response is None:
        return None
    status = getattr(response, "status_code", None)
    return response if isinstance(status, int) else None


def _header_request_id(response: Any) -> tuple[str | None, str | None]:
    headers = getattr(response, "headers", None) or {}
    for name in REQUEST_ID_HEADERS:
        try:
            value = headers.get(name)
        except Exception:  # noqa: BLE001
            value = None
        if value:
            return str(value), name
    return None, None


def classify_send_state(
    exc: BaseException,
    *,
    phase: str = "send",
    observation: Any = None,
) -> tuple[str, dict[str, Any]]:
    """返回 ``("sent"|"not_sent"|"unknown", evidence)``。

    ``observation`` 是本次请求真实响应头的观测（``ObservationSink.snapshot()``）。
    ``phase="preflight"`` 仅用于明确的发送前校验/配置阶段；默认 ``send``。
    未显式声明 preflight 时，任何无真实响应的失败默认 ``unknown``。
    """
    chain = exception_chain(exc)
    names = [type(item).__name__ for item in chain]
    transport = [name for name in names if name in TRANSPORT_ERROR_TYPES]
    synthesized = getattr(exc, "status_code", None)
    if isinstance(synthesized, bool) or not isinstance(synthesized, int):
        synthesized = None

    evidence: dict[str, Any] = {
        "exception_chain": names,
        "transport_errors": transport,
        "http_response_observed": False,
        "http_status": None,
        "status_source": "none",
        "synthesized_status_code": synthesized,
        "candidate_status_code": None,
        "candidate_request_id": None,
        "candidate_source": None,
        "upstream_request_id": None,
        "upstream_request_id_source": None,
        "response_object_present": False,
        "response_body_complete": None,
        "observation_source": None,
        "send_state_reason": None,
        "phase": phase,
    }

    observed = _normalize_observation(observation)
    if observed is not None:
        # 无 transport 错误说明 SDK 已完整读到该响应（含 4xx/5xx 错误体与 JSON 解析失败），
        # 只有 transport 错误才表示正文/usage 未取得。
        body_complete = bool(observed.get("body_complete")) or not transport
        evidence.update(
            {
                "http_response_observed": True,
                "http_status": observed["http_status"],
                "status_source": "http_response",
                "observation_source": observed.get("source"),
                "upstream_request_id": observed.get("request_id"),
                "upstream_request_id_source": (
                    "http_header" if observed.get("request_id") else None
                ),
                "response_body_complete": body_complete,
                "send_state_reason": (
                    "response_complete" if body_complete else "response_body_incomplete"
                ),
            }
        )
        if observed.get("body_error"):
            evidence["response_body_error"] = observed["body_error"]
        # 异常链里仍可能挂着 SDK 构造的 response（例如 litellm 把正文截断包装成 500）：
        # 状态与观测不符时只登记为候选，不覆盖真实观测。
        chain_response = None
        for item in chain:
            found = _response_of(item)
            if found is not None:
                chain_response = found
                break
        if chain_response is not None:
            candidate_status = getattr(chain_response, "status_code", None)
            if candidate_status != observed["http_status"]:
                evidence["candidate_status_code"] = candidate_status
                candidate_id, candidate_header = _header_request_id(chain_response)
                if candidate_id:
                    evidence["candidate_request_id"] = candidate_id
                    evidence["candidate_request_id_header"] = candidate_header
                    evidence["candidate_source"] = "sdk_constructed_response"
                else:
                    evidence["candidate_source"] = "sdk_constructed_response"
        if not body_complete:
            # 头已真实到达，但正文/usage 未取得：发送事实成立，结果未知。
            return "unknown", evidence
        return "sent", evidence

    response = None
    for item in chain:
        found = _response_of(item)
        if found is not None:
            response = found
            break

    if response is not None:
        # 没有响应头观测时，异常携带的 response 对象只作候选：异常类名与 response
        # 属性本身都不能证明上游 HTTP 响应（cause/context 丢失时尤其如此）。
        status = getattr(response, "status_code", None)
        evidence["response_object_present"] = True
        evidence["response_object_status"] = status
        evidence["status_source"] = (
            "unconfirmed_response_object" if transport else "unobserved_response_object"
        )
        evidence["candidate_status_code"] = status
        candidate_id, candidate_header = _header_request_id(response)
        evidence["candidate_source"] = "sdk_response_object"
        if candidate_id:
            evidence["candidate_request_id"] = candidate_id
            evidence["candidate_request_id_header"] = candidate_header
        evidence["send_state_reason"] = (
            "response_object_without_complete_body"
            if transport
            else "response_object_without_observation"
        )
        # 未观测：不得提升为真实响应，真实状态/上游 ID 保持 null。
        evidence["http_response_observed"] = False
        evidence["http_status"] = None
        evidence["upstream_request_id"] = None
        evidence["upstream_request_id_source"] = None
        evidence["response_body_complete"] = None
        if phase == "preflight":
            return "not_sent", evidence
        return "unknown", evidence

    if synthesized is not None:
        # 没有取得任何 HTTP 响应：合成码可追溯，但不是实收状态。
        evidence["status_source"] = "sdk_synthesized_status"
        evidence["send_state_reason"] = "no_http_response_synthesized_status"
    if phase == "preflight":
        return "not_sent", evidence
    return "unknown", evidence

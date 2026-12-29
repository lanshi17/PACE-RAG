"""受控单次补全(零隐藏重试):SDK ``max_retries=0``,不使用 lightrag/litellm 包装层。

调用方必须先用预算账本扣占再调用本函数;本函数每次调用**恰好发出一次** HTTP 请求。
返回文本、模型、usage、结束原因与请求标识;usage 缺失时字段为 None(不填 0)。

当前批次固定使用 Responses API(``POST /v1/responses``)。usage 统一映射为
``prompt_tokens`` / ``completion_tokens`` / ``total_tokens``,供既有的逐笔
计价与预留核对复用;原始 ``input_tokens`` / ``output_tokens`` 不再另立口径。
"""

from __future__ import annotations

import os
from typing import Any, Mapping

import httpx
from openai import AsyncOpenAI

from benchmark.common.endpoints import RESPONSES, require_endpoint
from benchmark.common.proxy_env import (
    httpx_proxy_options,
    is_loopback_url,
)


def build_client(
    *,
    base_url: str | None,
    api_key: str,
    timeout_seconds: float = 600.0,
    observation: Any = None,
) -> AsyncOpenAI:
    """构造禁用 SDK 重试的客户端(不读取任何隐式重试配置)。

    ``observation`` 为 ``transport.ObservationSink``:传入时用 httpx 事件钩子
    记录真实响应头。仅 loopback 禁用环境代理（保证夹具不经代理，并规避本机
    代理变量解析问题）；远端路由仍沿用 httpx 默认的 proxy 语义。
    """
    kwargs: dict[str, Any] = {
        "base_url": base_url or None,
        "api_key": api_key,
        "max_retries": 0,
        "timeout": timeout_seconds,
    }
    if observation is not None:
        # Some configured OpenAI-compatible relays close verified TLS
        # connections before returning an HTTP response (observed as
        # SSLEOFError). Keep verification enabled by default; an operator may
        # explicitly opt into the relay's curl-compatible mode with
        # RAG_TLS_VERIFY=false. The choice is process-local and never inferred
        # from a transient request failure.
        verify_tls = os.getenv("RAG_TLS_VERIFY", "true").strip().casefold() not in {
            "0",
            "false",
            "no",
            "off",
        }
        # The relay is sampled with long, deliberately paced gaps between
        # requests.  Its upstream may close an idle TLS socket during that
        # gap; retaining httpx's default keep-alive pool then turns the next
        # request into a misleading RemoteProtocolError/SSLEOFError before
        # any HTTP response exists.  Disable idle reuse for the remote relay
        # in both TLS modes so every paced request starts a fresh connection.
        # This preserves certificate verification and avoids hidden retries.
        limits = httpx.Limits(max_connections=10, max_keepalive_connections=0)
        # In this workspace inherited SOCKS/HTTP proxy variables have produced
        # intermittent EndOfStream/SSLEOFError failures on the relay.  Direct
        # TLS is the safe default; an operator who explicitly requires the
        # configured proxy can opt in without disabling certificate checks.
        use_env_proxy = os.getenv("RAG_USE_ENV_PROXY", "false").strip().casefold() in {
            "1", "true", "yes", "on",
        }
        http_kwargs: dict[str, Any] = {
            "timeout": timeout_seconds,
            "verify": verify_tls,
            "event_hooks": {"response": [observation.async_hook]},
            **httpx_proxy_options(base_url, trust_env=use_env_proxy),
        }
        if limits is not None:
            # AsyncClient's default limits are applied only when the keyword
            # is omitted; passing None reaches httpcore and breaks local
            # fixtures on some httpx versions.
            http_kwargs["limits"] = limits
        kwargs["http_client"] = httpx.AsyncClient(**http_kwargs)
    else:
        # Always bind loopback clients directly: inherited proxy variables and
        # bracketed IPv6 NO_PROXY entries must neither redirect fixtures nor
        # crash httpx during client construction.  Remote clients preserve
        # environment-proxy semantics through explicit proxy resolution.
        trust_env = not is_loopback_url(base_url)
        http_kwargs = {
            "timeout": timeout_seconds,
            **httpx_proxy_options(base_url, trust_env=trust_env),
        }
        kwargs["http_client"] = httpx.AsyncClient(**http_kwargs)
    return AsyncOpenAI(**kwargs)


def _response_text(response: Any) -> str:
    """Responses API 的文本输出;优先官方 ``output_text``,否则解析 output 块。"""
    text = getattr(response, "output_text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()
    parts: list[str] = []
    for item in getattr(response, "output", None) or []:
        if getattr(item, "type", None) != "message":
            continue
        for block in getattr(item, "content", None) or []:
            if getattr(block, "type", None) == "output_text":
                value = getattr(block, "text", None)
                if value:
                    parts.append(str(value))
    return "".join(parts).strip()


def _response_usage(response: Any) -> dict[str, Any] | None:
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    prompt = getattr(usage, "input_tokens", None)
    completion = getattr(usage, "output_tokens", None)
    total = getattr(usage, "total_tokens", None)
    if total is None and prompt is not None and completion is not None:
        total = prompt + completion
    result: dict[str, Any] = {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total,
    }
    input_details = getattr(usage, "input_tokens_details", None)
    if isinstance(input_details, dict):
        cached = input_details.get("cached_tokens")
    else:
        cached = getattr(input_details, "cached_tokens", None) if input_details is not None else None
    if cached is not None:
        result["cached_input_tokens"] = cached
    output_details = getattr(usage, "output_tokens_details", None)
    if isinstance(output_details, dict):
        reasoning = output_details.get("reasoning_tokens")
    else:
        reasoning = (
            getattr(output_details, "reasoning_tokens", None)
            if output_details is not None
            else None
        )
    if reasoning is not None:
        # 仅登记;输出 token 已包含推理 token,折算成本不重复加算。
        result["reasoning_tokens"] = reasoning
    return result


def _response_finish_reason(response: Any) -> str | None:
    status = getattr(response, "status", None)
    if status == "incomplete":
        details = getattr(response, "incomplete_details", None)
        return getattr(details, "reason", None) or status
    return status


async def complete_once(
    client: AsyncOpenAI,
    *,
    model: str,
    system_prompt: str,
    user_prompt: str,
    max_output_tokens: int,
    endpoint: Mapping[str, Any] | None = None,
    text_format: Mapping[str, Any] | None = None,
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    """恰好一次 ``POST /v1/responses`` 请求。

    ``endpoint`` 为批次规格声明的接口;非 Responses 时在发送前拒绝,不构造请求。
    返回 ``request_model``(实际发送)与 ``response_model``(响应回读)。
    """
    require_endpoint(endpoint or RESPONSES, RESPONSES, "generate")
    request: dict[str, Any] = {
        "model": model,
        "input": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "max_output_tokens": max_output_tokens,
    }
    if text_format is not None:
        request["text"] = {"format": dict(text_format)}
    if reasoning_effort is not None:
        if reasoning_effort not in {"minimal", "low", "medium", "high"}:
            raise ValueError(f"unsupported reasoning effort: {reasoning_effort!r}")
        request["reasoning"] = {"effort": reasoning_effort}
    resp = await client.responses.create(
        **request,
    )
    response_model = getattr(resp, "model", None)
    return {
        "text": _response_text(resp),
        "model": response_model or model,
        "request_model": model,
        "response_model": response_model,
        "endpoint": dict(RESPONSES),
        "finish_reason": _response_finish_reason(resp),
        "request_id": getattr(resp, "_request_id", None) or getattr(resp, "id", None),
        "usage": _response_usage(resp),
    }

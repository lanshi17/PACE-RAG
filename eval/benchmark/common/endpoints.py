"""网关接口(endpoint)声明与比对(零 API)。

生成与 Judge 都必须显式声明 ``method`` + ``path``;验收规格、逐请求账本和
本地 HTTP 捕获共用这里的常量,避免"代码走 A、规格写 B"的漂移。
"""

from __future__ import annotations

from typing import Any, Mapping

CHAT_COMPLETIONS: dict[str, str] = {"method": "POST", "path": "/v1/chat/completions"}
RESPONSES: dict[str, str] = {"method": "POST", "path": "/v1/responses"}


class EndpointMismatch(RuntimeError):
    """实际/声明的接口与固定规格不一致;必须在发送前拒绝。"""


def normalize_endpoint(value: Mapping[str, Any] | None) -> dict[str, str] | None:
    """规范化 ``{"method","path"}``;缺字段或空值返回 ``None``。"""
    if not value:
        return None
    method = str(value.get("method", "")).strip().upper()
    path = str(value.get("path", "")).strip()
    if not method or not path:
        return None
    return {"method": method, "path": path}


def endpoints_match(actual: Mapping[str, Any] | None, expected: Mapping[str, Any] | None) -> bool:
    normalized_actual = normalize_endpoint(actual)
    normalized_expected = normalize_endpoint(expected)
    return normalized_actual is not None and normalized_actual == normalized_expected


def require_endpoint(
    actual: Mapping[str, Any] | None,
    expected: Mapping[str, Any] | None,
    label: str,
) -> dict[str, str]:
    """核对接口;不一致抛 ``EndpointMismatch``(调用方须在发送前处理)。"""
    if not endpoints_match(actual, expected):
        raise EndpointMismatch(
            f"{label} endpoint 不符: actual={normalize_endpoint(actual)!r} "
            f"expected={normalize_endpoint(expected)!r}"
        )
    normalized = normalize_endpoint(expected)
    assert normalized is not None
    return normalized

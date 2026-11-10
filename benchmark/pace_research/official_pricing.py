"""OpenAI 官方 Standard API 标价与折算成本(零 API)。

金额名称固定为“按 OpenAI 官方价折算成本”,与中转站实际账单区分:
- 官方来源、查询日期、Standard 档位与模型 URL 均写入 ``price_source_payload``;
- 公式: ``[(输入-缓存输入)*输入价 + 缓存输入*缓存价 + 输出*输出价] / 1e6``;
- 输出 token 已包含推理 token,不重复加算;
- usage 缺失 => 费用未知;
- 缓存明细缺失 => 全输入按普通价计算,标记为“未扣缓存折扣的估算上界”。
"""

from __future__ import annotations

from typing import Any

OFFICIAL_TIER = "Standard"
OFFICIAL_QUERIED_AT = "2026-10-26"
COST_LABEL = "按 OpenAI 官方价折算成本"
UPPER_BOUND_LABEL = "按 OpenAI 官方价折算成本（未扣缓存折扣的估算上界）"
UNKNOWN_LABEL = "费用未知"

# USD / 1M tokens
OFFICIAL_PRICING: dict[str, dict[str, Any]] = {
    "gpt-5-mini": {
        "input": 0.25,
        "cached_input": 0.025,
        "output": 2.0,
        "url": "https://developers.openai.com/api/docs/models/gpt-5-mini",
    },
    "gpt-5": {
        "input": 1.25,
        "cached_input": 0.125,
        "output": 10.0,
        "url": "https://developers.openai.com/api/docs/models/gpt-5",
    },
    # gpt-6-luna:stable is intentionally recorded as unresolved.  No official
    # OpenAI model/price page or production route is present in this repo;
    # keeping the identity here makes offline specs auditable without
    # inventing a price.
    "gpt-6-luna:stable": {
        "input": None,
        "cached_input": None,
        "output": None,
        "url": None,
        "pricing_status": "unresolved",
        "provider": None,
        "route": None,
        "credential_env": None,
    },
}

MODEL_REGISTRY: dict[str, dict[str, Any]] = {
    "gpt-5": {
        "status": "production_registered",
        "provider": "openai",
        "endpoint": {"method": "POST", "path": "/v1/responses"},
    },
    "gpt-5-mini": {
        "status": "production_registered",
        "provider": "openai",
        "endpoint": {"method": "POST", "path": "/v1/responses"},
    },
    "gpt-6-luna:stable": {
        "status": "identified_unresolved",
        "provider": None,
        "endpoint": {"method": "POST", "path": "/v1/responses"},
        "route": None,
        "credential_env": None,
        "blocking_reason": "provider/route/credential_env/official pricing are not registered",
    },
}


def official_price_for(model: str | None) -> dict[str, Any] | None:
    if not model:
        return None
    return OFFICIAL_PRICING.get(str(model))


def price_source_payload() -> dict[str, Any]:
    """写入规格/报告/对账的官方价来源(每次返回新对象,避免调用方互改)。"""
    return {
        "provider": "OpenAI",
        "api_tier": OFFICIAL_TIER,
        "queried_at": OFFICIAL_QUERIED_AT,
        "currency": "USD",
        "unit": "per_million_tokens",
        "cost_label": COST_LABEL,
        "upper_bound_label": UPPER_BOUND_LABEL,
        "models": {
            name: {
                "input": info["input"],
                "cached_input": info["cached_input"],
                "output": info["output"],
                "url": info["url"],
            }
            for name, info in OFFICIAL_PRICING.items()
        },
        "note": "按 OpenAI 官方 Standard API 标价折算,不代表中转站实际账单。",
    }


def resolve_cached_input_price(
    model: str | None, input_price: float, explicit: float | None = None
) -> float | None:
    """显式缓存价优先;否则取官方价;未知模型返回 None(有缓存明细时费用未知)。"""
    if explicit is not None:
        return float(explicit)
    info = official_price_for(model)
    if info is not None and isinstance(info.get("cached_input"), (int, float)):
        return float(info["cached_input"])
    return None


def price_matches_official(
    model: str | None,
    *,
    input_price: float,
    cached_input_price: float | None,
    output_price: float,
) -> bool | None:
    """三个单价是否与官方 Standard 一致;未知模型返回 None。"""
    info = official_price_for(model)
    if info is None or not all(isinstance(info.get(k), (int, float)) for k in ("input", "cached_input", "output")):
        return None
    if cached_input_price is None:
        return False
    return (
        abs(float(input_price) - float(info["input"])) < 1e-12
        and abs(float(cached_input_price) - float(info["cached_input"])) < 1e-12
        and abs(float(output_price) - float(info["output"])) < 1e-12
    )


def extract_cached_input_tokens(usage: dict[str, Any] | None) -> tuple[int | None, bool]:
    """返回 (缓存输入 token, 明细是否存在)。

    兼容 ``cached_input_tokens``、``cached_tokens`` 与
    ``input_tokens_details.cached_tokens`` / ``prompt_tokens_details.cached_tokens``。
    """
    if not isinstance(usage, dict):
        return None, False
    for key in ("cached_input_tokens", "cached_tokens"):
        if usage.get(key) is not None:
            return usage[key], True
    for nested in ("input_tokens_details", "prompt_tokens_details"):
        details = usage.get(nested)
        if isinstance(details, dict) and details.get("cached_tokens") is not None:
            return details["cached_tokens"], True
    return None, False


def compute_official_cost(
    usage: dict[str, Any] | None,
    *,
    input_price: float,
    cached_input_price: float | None,
    output_price: float,
) -> dict[str, Any]:
    """按官方公式折算单次请求成本;返回金额、标签与缓存口径。"""
    if not usage:
        return _unknown("usage_missing", input_price, cached_input_price, output_price)
    prompt = usage.get("prompt_tokens")
    completion = usage.get("completion_tokens")
    if not isinstance(prompt, (int, float)) or not isinstance(completion, (int, float)):
        return _unknown("usage_tokens_missing", input_price, cached_input_price, output_price)
    if prompt < 0 or completion < 0:
        return _unknown("usage_tokens_negative", input_price, cached_input_price, output_price)

    cached, cache_present = extract_cached_input_tokens(usage)
    if not cache_present:
        # 缓存明细缺失:全输入按普通价,只能作为未扣折扣的估算上界。
        cost = (float(prompt) * float(input_price) + float(completion) * float(output_price)) / 1e6
        return {
            "cost_usd": round(cost, 8),
            "unknown": False,
            "reason": None,
            "label": UPPER_BOUND_LABEL,
            "cost_basis": "openai_official_standard_upper_bound",
            "input_tokens": prompt,
            "output_tokens": completion,
            "cached_input_tokens": None,
            "cache_detail_present": False,
            "upper_bound": True,
            "input_price_per_mtok": float(input_price),
            "cached_input_price_per_mtok": (
                float(cached_input_price) if cached_input_price is not None else None
            ),
            "output_price_per_mtok": float(output_price),
        }

    if cached_input_price is None:
        return _unknown(
            "cached_input_price_missing", input_price, cached_input_price, output_price
        )
    if not isinstance(cached, (int, float)) or isinstance(cached, bool):
        return _unknown("cached_input_tokens_invalid", input_price, cached_input_price, output_price)
    if cached < 0 or cached > prompt:
        return _unknown("cached_input_tokens_out_of_range", input_price, cached_input_price, output_price)

    uncached = float(prompt) - float(cached)
    cost = (
        uncached * float(input_price)
        + float(cached) * float(cached_input_price)
        + float(completion) * float(output_price)
    ) / 1e6
    return {
        "cost_usd": round(cost, 8),
        "unknown": False,
        "reason": None,
        "label": COST_LABEL,
        "cost_basis": "openai_official_standard",
        "input_tokens": prompt,
        "output_tokens": completion,
        "cached_input_tokens": cached,
        "cache_detail_present": True,
        "upper_bound": False,
        "input_price_per_mtok": float(input_price),
        "cached_input_price_per_mtok": float(cached_input_price),
        "output_price_per_mtok": float(output_price),
    }


def _unknown(
    reason: str,
    input_price: float,
    cached_input_price: float | None,
    output_price: float,
) -> dict[str, Any]:
    return {
        "cost_usd": None,
        "unknown": True,
        "reason": reason,
        "label": UNKNOWN_LABEL,
        "cost_basis": "unknown",
        "input_tokens": None,
        "output_tokens": None,
        "cached_input_tokens": None,
        "cache_detail_present": False,
        "upper_bound": False,
        "input_price_per_mtok": float(input_price),
        "cached_input_price_per_mtok": (
            float(cached_input_price) if cached_input_price is not None else None
        ),
        "output_price_per_mtok": float(output_price),
    }

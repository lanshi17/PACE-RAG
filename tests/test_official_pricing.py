"""OpenAI 官方价折算公式的零 API 测试。"""

from __future__ import annotations

from benchmark.pace_research.official_pricing import (
    COST_LABEL,
    MODEL_REGISTRY,
    OFFICIAL_PRICING,
    UPPER_BOUND_LABEL,
    compute_official_cost,
    extract_cached_input_tokens,
    official_price_for,
    price_matches_official,
    price_source_payload,
)

GPT5 = {"input_price": 1.25, "cached_input_price": 0.125, "output_price": 10.0}
GPT5_MINI = {"input_price": 0.25, "cached_input_price": 0.025, "output_price": 2.0}


def test_gpt5_cached_cost_matches_acceptance_example():
    """验收锚点:1,000 输入(其中缓存 400)+ 100 输出 = $0.0018。"""
    result = compute_official_cost(
        {"prompt_tokens": 1000, "cached_input_tokens": 400, "completion_tokens": 100},
        **GPT5,
    )
    assert result["cost_usd"] == 0.0018
    assert result["unknown"] is False
    assert result["label"] == COST_LABEL
    assert result["cached_input_tokens"] == 400
    assert result["cache_detail_present"] is True
    assert result["upper_bound"] is False


def test_cache_zero_uses_ordinary_input_price():
    result = compute_official_cost(
        {"prompt_tokens": 1000, "cached_input_tokens": 0, "completion_tokens": 100},
        **GPT5,
    )
    assert result["cost_usd"] == 0.00225
    assert result["cache_detail_present"] is True
    assert result["upper_bound"] is False


def test_cache_detail_missing_is_upper_bound():
    result = compute_official_cost(
        {"prompt_tokens": 1000, "completion_tokens": 100},
        **GPT5,
    )
    assert result["cost_usd"] == 0.00225
    assert result["cache_detail_present"] is False
    assert result["upper_bound"] is True
    assert result["label"] == UPPER_BOUND_LABEL


def test_usage_missing_is_unknown():
    result = compute_official_cost(None, **GPT5)
    assert result["cost_usd"] is None
    assert result["unknown"] is True
    assert result["label"] == "费用未知"
    assert result["reason"] == "usage_missing"

    result = compute_official_cost({"prompt_tokens": 1000}, **GPT5)
    assert result["cost_usd"] is None
    assert result["reason"] == "usage_tokens_missing"


def test_gpt5_mini_cached_cost():
    result = compute_official_cost(
        {"prompt_tokens": 1000, "cached_input_tokens": 400, "completion_tokens": 100},
        **GPT5_MINI,
    )
    assert result["cost_usd"] == 0.00036


def test_nested_cached_details_are_supported():
    usage = {
        "prompt_tokens": 1000,
        "completion_tokens": 100,
        "input_tokens_details": {"cached_tokens": 400},
    }
    cached, present = extract_cached_input_tokens(usage)
    assert (cached, present) == (400, True)
    assert compute_official_cost(usage, **GPT5)["cost_usd"] == 0.0018


def test_cached_tokens_out_of_range_is_unknown():
    result = compute_official_cost(
        {"prompt_tokens": 1000, "cached_input_tokens": 1001, "completion_tokens": 100},
        **GPT5,
    )
    assert result["cost_usd"] is None
    assert result["unknown"] is True
    assert result["reason"] == "cached_input_tokens_out_of_range"


def test_reasoning_tokens_are_not_added_again():
    """输出 token 已包含推理 token;费用只按 completion_tokens 计。"""
    result = compute_official_cost(
        {
            "prompt_tokens": 1000,
            "cached_input_tokens": 400,
            "completion_tokens": 100,
            "reasoning_tokens": 80,
        },
        **GPT5,
    )
    assert result["cost_usd"] == 0.0018


def test_price_matches_official():
    assert price_matches_official(
        "gpt-5", input_price=1.25, cached_input_price=0.125, output_price=10.0
    ) is True
    assert price_matches_official(
        "gpt-5", input_price=1.25, cached_input_price=0.125, output_price=9.0
    ) is False
    assert price_matches_official(
        "unknown-model", input_price=1.0, cached_input_price=None, output_price=2.0
    ) is None


def test_price_source_records_urls_date_and_tier():
    source = price_source_payload()
    assert source["provider"] == "OpenAI"
    assert source["api_tier"] == "Standard"
    assert source["queried_at"] == "2026-11-15"
    assert source["models"]["gpt-5"]["url"] == "https://developers.openai.com/api/docs/models/gpt-5"
    assert source["models"]["gpt-5-mini"]["cached_input"] == 0.025


def test_gpt41_mini_is_registered_with_verified_standard_price():
    price = official_price_for("gpt-4.1-mini")
    assert price == {
        "input": 0.4,
        "cached_input": 0.1,
        "output": 1.6,
        "url": "https://developers.openai.com/api/docs/models/gpt-4.1-mini",
        "documentation_status": "Deprecated",
        "default_snapshot": "gpt-4.1-mini-2025-04-14",
    }
    assert MODEL_REGISTRY["gpt-4.1-mini"]["provider"] == "openai"
    assert MODEL_REGISTRY["gpt-4.1-mini"]["endpoint"] == {"method": "POST", "path": "/v1/responses"}
    assert MODEL_REGISTRY["gpt-4.1-mini"]["status"] == "deprecated_but_listed"
    assert OFFICIAL_PRICING["gpt-4.1-mini"]["cached_input"] == 0.1


def test_gpt4o_mini_is_registered_with_verified_standard_price():
    price = official_price_for("gpt-4o-mini")
    assert price == {
        "input": 0.15,
        "cached_input": 0.075,
        "output": 0.6,
        "url": "https://developers.openai.com/api/docs/models/gpt-4o-mini",
    }
    assert MODEL_REGISTRY["gpt-4o-mini"]["provider"] == "openai"
    assert MODEL_REGISTRY["gpt-4o-mini"]["endpoint"] == {"method": "POST", "path": "/v1/responses"}


def test_gpt41_mini_official_cost_uses_registered_price():
    result = compute_official_cost(
        {"prompt_tokens": 1000, "cached_input_tokens": 400, "completion_tokens": 100},
        input_price=0.4,
        cached_input_price=0.1,
        output_price=1.6,
    )
    assert result["cost_usd"] == 0.00044


def test_generation_usage_preserves_cached_and_reasoning_tokens():
    from types import SimpleNamespace

    from benchmark.pace_research.llm_client import _response_usage

    response = SimpleNamespace(
        usage=SimpleNamespace(
            input_tokens=1000,
            output_tokens=100,
            total_tokens=1100,
            input_tokens_details={"cached_tokens": 400},
            output_tokens_details={"reasoning_tokens": 80},
        )
    )
    usage = _response_usage(response)
    assert usage["prompt_tokens"] == 1000
    assert usage["completion_tokens"] == 100
    assert usage["cached_input_tokens"] == 400
    assert usage["reasoning_tokens"] == 80


def test_judge_usage_preserves_cached_tokens():
    from types import SimpleNamespace

    from benchmark.qa.judge import _usage_from_response

    response = SimpleNamespace(
        usage=SimpleNamespace(
            input_tokens=1000,
            output_tokens=100,
            total_tokens=1100,
            input_tokens_details={"cached_tokens": 400},
        ),
        _hidden_params={},
    )
    usage = _usage_from_response(response, "gpt-5")
    assert usage["prompt_tokens"] == 1000
    assert usage["completion_tokens"] == 100
    assert usage["cached_input_tokens"] == 400


def test_build_spec_records_official_cache_prices():
    from types import SimpleNamespace

    from benchmark.pace_research.run_three_arm_smoke import build_spec

    cfg = SimpleNamespace(
        gen_model="gpt-5",
        judge_model="gpt-5",
        route={"provider": "openai", "api_base": "https://linxi.chat/v1", "judge_api_base": "https://linxi.chat/v1"},
    )
    args = SimpleNamespace(
        n_questions=1, token_budget=8192, max_per_source=2, k=16, mmr_lambda=0.7,
        repeats=1, batch_max_requests=6, cost_cap_usd=1.0,
        gen_input_price_per_mtok=1.25, gen_cached_input_price_per_mtok=None,
        gen_output_price_per_mtok=10.0,
        judge_input_price_per_mtok=1.25, judge_cached_input_price_per_mtok=None,
        judge_output_price_per_mtok=10.0,
        max_output_tokens=2048, judge_output_tokens=2048,
        message_overhead_tokens=16, gen_max_attempts=1,
    )
    spec = build_spec(args, cfg)
    assert spec["gen_cached_input_price_per_mtok"] == 0.125
    assert spec["judge_cached_input_price_per_mtok"] == 0.125
    assert spec["price_matches_official"] == {"generate": True, "judge": True}
    assert spec["price_source"]["api_tier"] == "Standard"
    assert spec["price_source"]["models"]["gpt-5"]["url"].endswith("/gpt-5")

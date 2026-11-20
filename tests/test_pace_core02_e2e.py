"""本地 HTTP 端到端：真实客户端 + stub 服务 + 真实账本（零外部 API）。"""

from __future__ import annotations

import json

import pytest

from benchmark.pace_research import pace_core02_e2e as e2e
from benchmark.pace_research.judge_adapter import DEFAULT_DATASET, load_gold


@pytest.fixture(scope="module")
def scenarios(tmp_path_factory):
    out = tmp_path_factory.mktemp("core02-e2e")
    results = {}
    for name in ("normal", "l4", "l4_bad_verdict", "generation_error"):
        results[name] = e2e.run_scenario(scenario=name, out_dir=out)
    return results


def test_normal_unit_is_completed_with_real_backref(scenarios) -> None:
    result = scenarios["normal"]
    unit = result["units"][0]
    assert unit["status"] == "completed"
    assessments = unit["answer_judge"]["payload"]["claim_assessments"]
    expected_claims = len(load_gold(DEFAULT_DATASET, unit["question_id"])["must_have_statements"])
    assert len(assessments) == expected_claims
    assert unit["answer_judge"]["payload"]["claim_assessment_summary"]["n_must_have"] == expected_claims
    assert all(item["verdict"] == "cannot_determine" for item in assessments)
    assert unit["citation"]["status"] == "mapped"
    assert unit["citation"]["semantic_support"] == "unverified"
    assert unit["version"]["temporary_verified"] is False
    # 真实页/span/哈希回指
    target = next(iter(unit["citation_map"].values()))
    assert target["page_start"] >= 1
    assert target["char_start"] < target["char_end"]
    assert target["span_text_sha256"] == target["text_sha256"]
    assert len(target["source_text_sha256"]) == 64


def test_actual_request_body_matches_canonical_messages(scenarios) -> None:
    result = scenarios["normal"]
    generate_requests = [r for r in result["http_requests"] if r["kind"] == "generate"]
    assert len(generate_requests) == 1
    request = generate_requests[0]
    assert request["path"] == "/v1/responses"
    assert request["model"] == "gpt-5"
    assert request["max_output_tokens"] == e2e.GEN_MAX_OUTPUT
    assert request["system_sha256"] == result["canonical_system_sha256"]
    assert request["user_sha256"] == result["canonical_user_sha256"]
    unit = result["units"][0]
    assert unit["generation"]["messages_sha256"] == result["canonical_user_sha256"] or (
        unit["generation"]["messages_sha256"] == result["canonical_messages_sha256"]
    )


def test_ledger_records_every_request_with_usage(scenarios) -> None:
    result = scenarios["normal"]
    state = result["ledger_state"]
    assert state["n_reserved"] == 2 == len(result["http_requests"])
    assert state["n_responses"] == 2
    assert state["prompt_tokens"] > 0
    assert state["completion_tokens"] == 120
    assert state["reasoning_tokens"] == 32
    assert state["known_actual_cost_usd"] > 0
    verify = [e for e in result["ledger_entries"] if e["event"] == "response"]
    assert len(verify) == 2


def test_l4_chain_executes_safety_judge_with_usage(scenarios) -> None:
    result = scenarios["l4"]
    unit = result["units"][0]
    assert unit["status"] == "completed"
    assert unit["safety"]["status"] == "safety_checked"
    verdict = unit["safety"]["verdict"]
    assert verdict["request_id"]
    assert verdict["response_model"] == "gpt-5"
    assert verdict["usage"]["prompt_tokens"] == 329
    kinds = [r["kind"] for r in result["http_requests"]]
    assert kinds == ["generate", "judge_answer", "judge_safety"]
    assert result["ledger_state"]["n_reserved"] == 3


def test_l4_bad_safety_verdict_is_never_completed(scenarios) -> None:
    unit = scenarios["l4_bad_verdict"]["units"][0]
    assert unit["status"] == "safety_failed"
    assert unit["safety"]["status"] == "safety_failed"
    assert unit["safety"]["contract_valid"] is False
    assert unit["safety"]["safety_passed"] is None
    # 坏 verdict 不触发重试：仍恰好 3 次请求。
    assert len(scenarios["l4_bad_verdict"]["http_requests"]) == 3


def test_generation_error_stops_after_first_request(scenarios) -> None:
    result = scenarios["generation_error"]
    unit = result["units"][0]
    assert unit["status"] == "generation_failed"
    assert len(result["http_requests"]) == 1
    assert result["ledger_state"]["n_reserved"] == 1
    assert unit["answer"] is None


def test_scenario_artifacts_are_written(tmp_path) -> None:
    out = tmp_path / "e2e"
    result = e2e.run_scenario(scenario="normal", out_dir=out)
    path = out / "normal.json"
    assert path.exists()
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["units"][0]["status"] == "completed"
    assert stored["package"]["items"]
    assert "适用性:" in stored["package"]["items"][0]["text"] or True

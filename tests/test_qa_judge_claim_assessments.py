from __future__ import annotations

import json
import sys
import types

import pytest

from benchmark.qa.judge import (
    JudgeConfig,
    build_judge_messages,
    claim_assessment_summary,
    validate_claim_assessments,
)


def _assessment(index: int, verdict: str = "expressed_supported") -> dict:
    return {
        "must_have_index": index,
        "verdict": verdict,
        "reason": f"claim {index} reviewed against answer and context",
    }


def test_claim_assessments_are_complete_ordered_and_summarized() -> None:
    records = [
        _assessment(1, "expressed_supported"),
        _assessment(2, "not_expressed"),
        _assessment(3, "wording_difference"),
    ]

    validated = validate_claim_assessments(records, expected_count=3)

    assert [item["must_have_index"] for item in validated] == [1, 2, 3]
    assert claim_assessment_summary(validated) == {
        "n_must_have": 3,
        "verdict_counts": {
            "expressed_supported": 1,
            "expressed_unsupported": 0,
            "not_expressed": 1,
            "wording_difference": 1,
            "evidence_insufficient": 0,
            "cannot_determine": 0,
        },
        "expressed_supported_rate": pytest.approx(1 / 3),
    }


@pytest.mark.parametrize(
    ("records", "expected_count"),
    [
        (None, 1),
        ([], 1),
        ([_assessment(1), _assessment(1)], 2),
        ([_assessment(True)], 1),
        ([_assessment(2)], 1),
        ([_assessment(1, "yes")], 1),
        ([{**_assessment(1), "reason": ""}], 1),
        ([{**_assessment(1), "extra": "field"}], 1),
    ],
)
def test_invalid_claim_assessment_contract_is_rejected(records, expected_count) -> None:
    with pytest.raises(ValueError):
        validate_claim_assessments(records, expected_count=expected_count)


def test_empty_claim_list_has_explicit_empty_summary() -> None:
    assert validate_claim_assessments([], expected_count=0) == []
    assert claim_assessment_summary([]) == {
        "n_must_have": 0,
        "verdict_counts": {
            "expressed_supported": 0,
            "expressed_unsupported": 0,
            "not_expressed": 0,
            "wording_difference": 0,
            "evidence_insufficient": 0,
            "cannot_determine": 0,
        },
        "expressed_supported_rate": None,
    }


def test_quote_protocol_checks_verbatim_answer_and_context() -> None:
    claim = {**_assessment(1), "answer_quote": "四腔心", "context_quote": "four-chamber view"}
    validated = validate_claim_assessments(
        [claim], expected_count=1, answer="应检查四腔心。", context="Assess four-chamber view.", require_quotes=True
    )
    assert validated[0]["answer_quote"] == "四腔心"
    for changed in (
        {**claim, "answer_quote": "房室瓣"},
        {**claim, "answer_quote": ""},
        {**claim, "context_quote": "outflow view"},
        {**claim, "context_quote": ""},
    ):
        with pytest.raises(ValueError):
            validate_claim_assessments(
                [changed], expected_count=1, answer="应检查四腔心。",
                context="Assess four-chamber view.", require_quotes=True,
            )


def test_quote_protocol_allows_unexpressed_claim_without_quotes() -> None:
    claim = {**_assessment(1, "not_expressed"), "answer_quote": "", "context_quote": ""}
    assert validate_claim_assessments(
        [claim], expected_count=1, answer="四腔心", context="four-chamber", require_quotes=True
    )[0]["verdict"] == "not_expressed"


def test_quote_protocol_accepts_pdf_whitespace_and_ligature_only() -> None:
    claim = {**_assessment(1), "answer_quote": "neutral position", "context_quote": "neither flexed nor hyperextended"}
    validated = validate_claim_assessments(
        [claim], expected_count=1, answer="neutral\nposition",
        context="neither ﬂexed\nnor hyperextended", require_quotes=True,
    )
    assert validated[0]["context_quote"] == "neither flexed nor hyperextended"
    with pytest.raises(ValueError):
        validate_claim_assessments(
            [{**claim, "context_quote": "neither flexed nor extended"}],
            expected_count=1, answer="neutral position",
            context="neither ﬂexed nor hyperextended", require_quotes=True,
        )


def test_quote_protocol_accepts_markdown_bold_but_not_omitted_words() -> None:
    claim = {**_assessment(1), "answer_quote": "位置和心轴：确认", "context_quote": "left chest"}
    assert validate_claim_assessments(
        [claim], expected_count=1, answer="**位置和心轴**：确认", context="left chest", require_quotes=True,
    )
    with pytest.raises(ValueError):
        validate_claim_assessments(
            [{**claim, "context_quote": "left chest towards the left"}], expected_count=1,
            answer="位置和心轴：确认", context="left chest (2 SD) towards the left", require_quotes=True,
        )


def test_judge_quote_protocol_rejects_fabricated_answer_quote(monkeypatch) -> None:
    from benchmark.qa.judge import judge_answer

    payload = {
        "scores": {key: 1 for key in ("faithfulness", "answer_relevance", "completeness", "answer_correctness")},
        "claim_assessments": [{**_assessment(1), "answer_quote": "outflow view", "context_quote": "outflow view"}],
    }
    response = types.SimpleNamespace(
        output_text=json.dumps(payload), model="stub", id="id",
        usage=types.SimpleNamespace(prompt_tokens=10, completion_tokens=10, total_tokens=20),
    )
    monkeypatch.setitem(sys.modules, "litellm", types.SimpleNamespace(responses=lambda **_: response, cache=None))
    monkeypatch.setenv("JUDGE_API_KEY", "test-key")
    result = judge_answer(
        question="Which view?", answer="Four-chamber view.", context="Assess outflow view.",
        gold_answer="Outflow view", must_have_statements=["outflow view"],
        config=JudgeConfig(model="stub", require_claim_quotes=True),
    )
    assert result["error"].startswith("claim_assessment_contract_error:")


def test_judge_prompt_requests_per_claim_expression_and_support_checks() -> None:
    system, user = build_judge_messages(
        question="Which views are included?",
        answer="The four-chamber view [E1].",
        context="[E1] Four-chamber view.",
        gold_answer="Four chamber and outflow views.",
        must_have_statements=["Include outflow-tract views", "Include three-vessel view"],
        config=JudgeConfig(model="local-stub"),
    )

    payload = json.loads(user)
    assert payload["must_have_statements"] == [
        "Include outflow-tract views",
        "Include three-vessel view",
    ]
    assert "claim_assessments" in system
    assert "not_expressed" in system
    assert "expressed_unsupported" in system
    assert "逐条" in system
    assert "不能替代专家" in system


def test_judge_returns_per_claim_checks_and_rejects_missing_checks(monkeypatch) -> None:
    from benchmark.qa.judge import judge_answer

    class Response:
        usage = types.SimpleNamespace(prompt_tokens=8, completion_tokens=6, total_tokens=14)
        id = "response-1"
        model = "stub-model"
        _hidden_params = {"headers": {"x-request-id": "request-1"}}

        def __init__(self, text: str) -> None:
            self.output_text = text

    response_text = json.dumps(
        {
            "scores": {
                "faithfulness": 0.8,
                "answer_relevance": 0.9,
                "completeness": 0.7,
                "answer_correctness": 0.85,
            },
            "rationale": "overall",
            "claim_assessments": [_assessment(1, "not_expressed")],
        }
    )
    monkeypatch.setitem(
        sys.modules,
        "litellm",
        types.SimpleNamespace(responses=lambda **_: Response(response_text), cache=None),
    )
    monkeypatch.setenv("JUDGE_API_KEY", "test-key")
    config = JudgeConfig(model="stub-model")

    result = judge_answer(
        question="Which views?",
        answer="Four chamber.",
        context="[E1] Four chamber view.",
        gold_answer="Four chamber and outflow views.",
        must_have_statements=["Include outflow views"],
        config=config,
    )

    assert result["error"] is None
    assert result["claim_assessments"] == [_assessment(1, "not_expressed")]
    assert result["claim_assessment_summary"]["verdict_counts"]["not_expressed"] == 1

    response_text = json.dumps(
        {
            "scores": {
                "faithfulness": 0.8,
                "answer_relevance": 0.9,
                "completeness": 0.7,
                "answer_correctness": 0.85,
            },
            "rationale": "overall",
        }
    )
    monkeypatch.setitem(
        sys.modules,
        "litellm",
        types.SimpleNamespace(responses=lambda **_: Response(response_text), cache=None),
    )
    missing = judge_answer(
        question="Which views?",
        answer="Four chamber.",
        context="[E1] Four chamber view.",
        gold_answer="Four chamber and outflow views.",
        must_have_statements=["Include outflow views"],
        config=config,
    )
    assert missing["error_kind"] == "sent"
    assert missing["error"].startswith("claim_assessment_contract_error:")

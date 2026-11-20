from __future__ import annotations

import pytest

from benchmark.pace_research.coverage_repair_pilot import (
    PILOT_QUESTION_IDS,
    build_repair_messages,
    build_judge_continuation_request_plan,
    pending_continuation_questions,
    parse_repair_payload,
)
from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V4


def test_repair_messages_use_only_question_context_and_draft() -> None:
    system, user = build_repair_messages(
        question="What should be checked?",
        evidence="[E1] The selected guideline passage.",
        draft="Check the first item [E1].",
    )

    assert PACE_SYSTEM_PROMPT_V4 in system
    assert "最小修改" in system
    assert "只补充证据直接支持" in system
    assert "What should be checked?" in user
    assert "[E1] The selected guideline passage." in user
    assert "Check the first item [E1]." in user
    assert "must_have_statements" not in user
    assert "gold_answer" not in user


def test_repair_payload_requires_answer_and_cited_changes() -> None:
    payload = parse_repair_payload(
        '{"revised_answer":"检查胎儿头部 [E1]。","changes":['
        '{"change":"added","claim":"头部检查","evidence_ids":["E1"]}]}'
    )

    assert payload["revised_answer"] == "检查胎儿头部 [E1]。"
    assert payload["changes"][0]["evidence_ids"] == ["E1"]

    with pytest.raises(ValueError, match="revised_answer"):
        parse_repair_payload('{"changes":[]}')
    with pytest.raises(ValueError, match="evidence_ids"):
        parse_repair_payload(
            '{"revised_answer":"修改后答案。","changes":['
            '{"change":"added","claim":"未经引用的主张","evidence_ids":[]}]}'
        )


def test_pilot_question_set_is_small_and_diagnostic_only() -> None:
    assert len(PILOT_QUESTION_IDS) == 8
    assert len(set(PILOT_QUESTION_IDS)) == 8


def test_judge_continuation_plan_reuses_repairs_and_only_plans_judging() -> None:
    cases = [{
        "question_id": "Q1",
        "question": "Question?",
        "evidence_items": [{"source_id": "S1", "text": "Evidence."}],
        "revised_answer": "Repaired answer [E1].",
        "l4_safety": True,
    }]
    dataset = {"Q1": {"gold_answer": "Gold", "must_have_statements": ["Fact"], "safety_flags": ["flag"]}}

    plan = build_judge_continuation_request_plan(
        cases,
        dataset,
        judge_model="gpt-5",
        judge_output_tokens=5000,
    )

    assert [row["kind"] for row in plan] == ["judge_answer", "judge_safety"]
    assert [row["max_output_tokens"] for row in plan] == [5000, 1200]
    assert all(row["reserved_cost_usd"] > 0 for row in plan)


def test_resume_skips_scored_and_unknown_send_failure_questions() -> None:
    pending = pending_continuation_questions(
        ["Q1", "Q2", "Q3", "Q4"],
        completed_question_ids={"Q1"},
        failed_question_ids={"Q2"},
    )

    assert pending == ["Q3", "Q4"]

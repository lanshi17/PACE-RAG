"""Tests for the fail-closed v7 development-pilot plan."""

from __future__ import annotations

import json
from collections import Counter

import pytest

from pace_rag_eval.development_pilot import (
    assert_execution_allowed,
    build_plan,
    main,
    render_markdown,
)


def test_development_pilot_plan_matches_frozen_v7_capacity() -> None:
    plan = build_plan()

    assert plan["date"] == "2026-12-23"
    assert plan["status"] == "planned_ready_for_execution"
    assert plan["executable"] is True
    assert plan["external_requests"] == 0
    assert plan["hidden_execution_allowed"] is False
    assert plan["execution_gate"]["ready"] is True
    assert plan["counts"] == {
        "eligible_families": 7,
        "questions": 21,
        "pairs": 63,
        "scheduled_slots": 126,
        "generation_calls_including_one_correction_max": 252,
        "answer_initial_reviews_max": 252,
        "answer_arbitrations_max": 126,
        "arm_slots": {"P": 63, "S": 63},
        "task_families": {"CE": 1, "GA": 1, "PM": 2, "UN": 2, "VC": 1},
        "source_components_if_any_shared_link": 6,
    }


def test_development_pilot_keeps_exclusions_and_blocked_placeholder() -> None:
    plan = build_plan()

    eligible = {row["family"] for row in plan["eligible_families"]}
    assert eligible == {
        "R2-DEV-GA-02",
        "R2-DEV-PM-01",
        "R2-DEV-PM-02",
        "R2-DEV-UN-01",
        "R2-DEV-UN-02",
        "R2-DEV-VC-01",
        "R2-DEV-CE-01",
    }
    assert {row["scenario_family_id"] for row in plan["excluded_families"]} == {
        "R2-DEV-GA-01",
        "R2-DEV-CE-02",
    }
    assert [row["family"] for row in plan["blocked_placeholders"]] == ["R2-DEV-VC-02"]
    assert plan["blocked_placeholders"][0]["variants"] == 0


def test_development_pilot_schedule_covers_every_family_variant_and_arm() -> None:
    plan = build_plan()
    schedule = plan["schedule"]

    assert schedule["pair_count"] == 63
    assert len(schedule["pair_records"]) == 63
    assert len(schedule["slots"]) == 126
    assert schedule["balance"]["pairs"] == 63
    assert schedule["balance"]["groups"] == 7
    assert schedule["balance"]["blocks_with_all_variants"] == schedule["balance"]["blocks"] == 21

    arm_counts = Counter(slot["arm"] for slot in plan["schedule"]["slots"])
    assert arm_counts == Counter({"P": 63, "S": 63})
    assert len({slot["slot_id"] for slot in schedule["slots"]}) == 126
    for family in plan["eligible_families"]:
        family_slots = [
            slot
            for slot in schedule["slots"]
            if slot["family"] == family["family"]
        ]
        assert len(family_slots) == 18
        assert Counter(slot["arm"] for slot in family_slots) == Counter({"P": 9, "S": 9})
        assert {slot["question_id"] for slot in family_slots} == set(family["question_ids"])
        assert Counter(slot["repeat"] for slot in family_slots) == {0: 6, 1: 6, 2: 6}
        assert Counter(slot["variant"] for slot in family_slots) == {
            "base": 6,
            "condition_change": 6,
            "invariant_control": 6,
        }


def test_development_pilot_is_deterministic_and_records_ready_execution() -> None:
    first = build_plan()
    second = build_plan()

    assert first == second
    assert first["execution_gate"]["gates"]["signoff_gate_ready"] is True
    assert first["execution_gate"]["gates"]["clinical_signoff"] is True
    assert first["execution_gate"]["gates"]["approved_gold_questions"] == 21
    assert first["execution_gate"]["gates"]["approved_gold_questions_required"] == 21
    assert_execution_allowed(first)

    markdown = render_markdown(first)
    assert "开发族试标计划" in markdown
    assert "**planned_ready_for_execution**" in markdown
    assert "126" in markdown
    assert "R2-DEV-GA-01" in markdown


def test_development_pilot_still_fails_closed_when_signed_artifacts_are_missing(
    tmp_path,
) -> None:
    missing_gold = tmp_path / "dev_pilot_gold_v1.json"
    missing_signoff = tmp_path / "dev_pilot_signoff_v1.json"

    plan = build_plan(gold_path=missing_gold, signoff_path=missing_signoff)

    assert plan["status"] == "blocked_missing_gates"
    assert plan["executable"] is False
    assert plan["execution_gate"]["ready"] is False
    with pytest.raises(RuntimeError, match="development pilot execution blocked"):
        assert_execution_allowed(plan)


def test_development_pilot_cli_writes_json_and_markdown(tmp_path) -> None:
    out = tmp_path / "development-pilot-plan.json"

    assert main(["--out", str(out)]) == 0

    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "planned_ready_for_execution"
    assert payload["counts"]["scheduled_slots"] == 126
    assert out.with_suffix(".md").is_file()

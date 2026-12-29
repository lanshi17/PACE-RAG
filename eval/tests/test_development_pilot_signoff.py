"""Tests for the post-signoff v7 development-pilot gate and checklist."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pace_rag_eval.development_pilot import (
    assert_execution_allowed,
    build_plan,
    render_markdown,
)
from pace_rag_eval.development_pilot_signoff import (
    DEFAULT_GOLD_PATH,
    DEFAULT_SIGNOFF_PATH,
    REPO_ROOT,
    load_expected,
    main,
    read_signoff_gate,
    render_checklist_markdown,
    render_gold_template,
    render_signoff_template,
    write_checklist,
)


def _write_artifacts(tmp_path: Path) -> tuple[Path, Path, dict, dict]:
    gold = render_gold_template()
    for row in gold["questions"]:
        row["applicability"] = {
            evidence_id: "Applicable" for evidence_id in row["candidate_evidence_ids"]
        }
        row["required_obligations"] = [f"必需义务：{row['draft_question_id']}"]
        row["forbidden_assertions"] = [f"禁止断言：{row['draft_question_id']}"]
        if row["variant_type"] == "condition_change":
            row["conditional_change_obligations"] = ["条件改变后按新条件作答"]
        if row["variant_type"] == "invariant_control":
            row["invariant_obligations"] = ["等义题保持相同义务"]
    gold["status"] = "approved"
    gold["gold_frozen"] = True

    signoff = render_signoff_template()
    signoff["clinical_signoff"] = True
    signoff["signed_at"] = "2026-12-24"
    signoff["clinical_lead_role"] = "clinical_lead"
    signoff["rubric_version"] = "dev-pilot-rubric-v1"
    signoff["approved_question_ids"] = [
        row["draft_question_id"] for row in gold["questions"]
    ]

    gold_path = tmp_path / "dev_pilot_gold_v1.json"
    signoff_path = tmp_path / "dev_pilot_signoff_v1.json"
    gold_path.write_text(
        json.dumps(gold, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    signoff_path.write_text(
        json.dumps(signoff, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return gold_path, signoff_path, gold, signoff


def _write_json(path: Path, payload: object) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_expected_pool_is_seven_families_and_twenty_one_questions() -> None:
    expected = load_expected()

    assert expected["eligible_family_ids"] == [
        "R2-DEV-GA-02",
        "R2-DEV-PM-01",
        "R2-DEV-PM-02",
        "R2-DEV-UN-01",
        "R2-DEV-UN-02",
        "R2-DEV-VC-01",
        "R2-DEV-CE-01",
    ]
    assert len(expected["eligible_question_ids"]) == 21
    assert expected["excluded_family_ids"] == ["R2-DEV-CE-02", "R2-DEV-GA-01"]
    assert expected["blocked_placeholder_family_ids"] == ["R2-DEV-VC-02"]
    assert len(expected["question_set_sha256"]) == 64


def test_default_gate_is_ready_with_canonical_signed_artifacts() -> None:
    gate = read_signoff_gate()

    assert gate["ready"] is True
    assert gate["present"] is True
    assert gate["clinical_signoff"] is True
    assert gate["approved_gold_questions"] == 21
    assert gate["approved_gold_questions_required"] == 21
    assert gate["errors"] == []
    assert gate["gold_path"] == str(DEFAULT_GOLD_PATH.resolve().relative_to(REPO_ROOT))
    assert gate["signoff_path"] == str(
        DEFAULT_SIGNOFF_PATH.resolve().relative_to(REPO_ROOT)
    )


def test_gate_is_blocked_when_signed_artifacts_are_missing(tmp_path: Path) -> None:
    gate = read_signoff_gate(
        gold_path=tmp_path / "missing-gold.json",
        signoff_path=tmp_path / "missing-signoff.json",
    )

    assert gate["ready"] is False
    assert gate["present"] is False
    assert gate["clinical_signoff"] is False
    assert gate["approved_gold_questions"] == 0
    assert gate["approved_gold_questions_required"] == 21
    assert len(gate["errors"]) == 2


def test_valid_signed_artifacts_open_gate_and_plan(tmp_path: Path) -> None:
    gold_path, signoff_path, _, _ = _write_artifacts(tmp_path)

    gate = read_signoff_gate(gold_path, signoff_path)
    assert gate["ready"] is True
    assert gate["errors"] == []
    assert gate["clinical_signoff"] is True
    assert gate["approved_gold_questions"] == 21
    assert gate["gold_file_sha256"] and len(gate["gold_file_sha256"]) == 64
    assert gate["signoff_file_sha256"] and len(gate["signoff_file_sha256"]) == 64

    plan = build_plan(gold_path=gold_path, signoff_path=signoff_path)
    assert plan["status"] == "planned_ready_for_execution"
    assert plan["executable"] is True
    assert plan["external_requests"] == 0
    assert plan["hidden_execution_allowed"] is False
    assert plan["execution_gate"]["ready"] is True
    assert plan["execution_gate"]["gates"]["signoff_gate_ready"] is True
    assert plan["execution_gate"]["gates"]["approved_gold_questions"] == 21
    assert plan["execution_gate"]["gates"]["confirmatory_hidden_execution_allowed"] is False
    assert plan["counts"]["scheduled_slots"] == 126
    assert plan["signoff_gate"]["ready"] is True
    assert_execution_allowed(plan)

    markdown = render_markdown(plan)
    assert "**planned_ready_for_execution**" in markdown
    assert "签核 Gate 就绪 | True" in markdown


def test_unsigned_signoff_keeps_gate_closed(tmp_path: Path) -> None:
    gold_path, signoff_path, _, signoff = _write_artifacts(tmp_path)
    signoff["clinical_signoff"] = False
    _write_json(signoff_path, signoff)

    gate = read_signoff_gate(gold_path, signoff_path)

    assert gate["ready"] is False
    assert gate["clinical_signoff"] is False
    assert any("clinical_signoff must be true" in error for error in gate["errors"])
    plan = build_plan(gold_path=gold_path, signoff_path=signoff_path)
    assert plan["status"] == "blocked_signoff_invalid"
    assert plan["executable"] is False
    with pytest.raises(RuntimeError, match="development pilot execution blocked"):
        assert_execution_allowed(plan)


def test_missing_or_extra_question_fails_closed(tmp_path: Path) -> None:
    gold_path, signoff_path, gold, _ = _write_artifacts(tmp_path)
    gold["questions"] = gold["questions"][:-1]
    _write_json(gold_path, gold)

    gate = read_signoff_gate(gold_path, signoff_path)
    assert gate["ready"] is False
    assert gate["approved_gold_questions"] == 0
    assert any("missing approved gold" in error for error in gate["errors"])

    gold_path, signoff_path, gold, _ = _write_artifacts(tmp_path)
    gold["questions"].append(
        {
            **gold["questions"][0],
            "draft_question_id": "R2-DEV-GA-01-01",
            "family_id": "R2-DEV-GA-01",
        }
    )
    _write_json(gold_path, gold)
    gate = read_signoff_gate(gold_path, signoff_path)
    assert gate["ready"] is False
    assert any("not in the frozen eligible pilot pool" in error for error in gate["errors"])


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda gold: gold["questions"][0]["applicability"].__setitem__(
                gold["questions"][0]["candidate_evidence_ids"][0], ""
            ),
            "must be one of",
        ),
        (
            lambda gold: gold["questions"][0].__setitem__("required_obligations", []),
            "needs at least 1",
        ),
        (
            lambda gold: gold["questions"][0].__setitem__(
                "forbidden_assertions", ["无"]
            ),
            "cannot be a placeholder",
        ),
        (
            lambda gold: gold.__setitem__("bound_question_set_sha256", "0" * 64),
            "bound_question_set_sha256",
        ),
        (
            lambda gold: gold["questions"][1].__setitem__(
                "conditional_change_obligations", []
            ),
            "conditional_change_obligations needs at least 1",
        ),
        (
            lambda gold: gold["questions"][2].__setitem__("invariant_obligations", []),
            "invariant_obligations needs at least 1",
        ),
    ],
)
def test_incomplete_gold_row_fails_closed(
    tmp_path: Path, mutate, message: str
) -> None:
    gold_path, signoff_path, gold, _ = _write_artifacts(tmp_path)
    mutate(gold)
    _write_json(gold_path, gold)

    gate = read_signoff_gate(gold_path, signoff_path)

    assert gate["ready"] is False
    assert any(message in error for error in gate["errors"])


def test_signoff_scope_and_timestamp_fail_closed(tmp_path: Path) -> None:
    gold_path, signoff_path, _, signoff = _write_artifacts(tmp_path)
    signoff["approved_question_ids"] = signoff["approved_question_ids"][:-1]
    signoff["signed_at"] = "not-a-date"
    signoff["excluded_family_ids"] = []
    _write_json(signoff_path, signoff)

    gate = read_signoff_gate(gold_path, signoff_path)

    assert gate["ready"] is False
    errors = "\n".join(gate["errors"])
    assert "approved_question_ids must cover all 21" in errors
    assert "signed_at" in errors
    assert "excluded_family_ids" in errors


def test_checklist_and_templates_cover_seven_families(tmp_path: Path) -> None:
    expected = load_expected()
    markdown = render_checklist_markdown()
    gold = render_gold_template()
    signoff = render_signoff_template()

    assert expected["question_set_sha256"] in markdown
    for family_id in expected["eligible_family_ids"]:
        assert family_id in markdown
    for question_id in expected["eligible_question_ids"]:
        assert question_id in markdown
    assert "R2-DEV-GA-01" in markdown and "R2-DEV-CE-02" in markdown
    assert "R2-DEV-VC-02" in markdown
    assert len(gold["questions"]) == 21
    assert {row["family_id"] for row in gold["questions"]} == set(
        expected["eligible_family_ids"]
    )
    assert gold["gold_frozen"] is False
    assert gold["status"] == "unsigned_template"
    assert signoff["clinical_signoff"] is False
    assert signoff["approved_question_ids"] == []
    assert signoff["excluded_family_ids"] == expected["excluded_family_ids"]

    paths = write_checklist(tmp_path)
    assert {path.name for path in paths} == {
        "development-pilot-signoff-checklist.md",
        "development-pilot-gold-template.json",
        "development-pilot-signoff-template.json",
    }
    assert all(path.is_file() for path in paths)


def test_cli_writes_checklist_and_checks_gate(tmp_path: Path, capsys) -> None:
    out_dir = tmp_path / "reports"
    assert main(["--out-dir", str(out_dir)]) == 0
    assert (out_dir / "development-pilot-signoff-checklist.md").is_file()

    gold_path, signoff_path, _, _ = _write_artifacts(tmp_path)
    assert main(["--check", "--gold", str(gold_path), "--signoff", str(signoff_path)]) == 0
    assert json.loads(capsys.readouterr().out)["ready"] is True

    missing = tmp_path / "missing.json"
    assert main(["--check", "--gold", str(missing), "--signoff", str(missing)]) == 1

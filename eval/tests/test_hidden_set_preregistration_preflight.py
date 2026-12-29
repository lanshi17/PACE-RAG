"""Tests for the hidden-set freeze and statistical-planning preflight."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from pace_rag_eval.hidden_set_preregistration_preflight import (
    DEFAULT_OUT_DIR,
    FREEZE_PATH,
    PACKAGE_FILE_NAMES,
    build_preflight,
    compute_preflight,
    main,
    verify_freeze_bindings,
)
from pace_rag_eval.development_pilot_signoff import (
    DEFAULT_GOLD_PATH,
    DEFAULT_SIGNOFF_PATH,
    REPO_ROOT,
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_preflight_is_blocked_and_reports_frozen_facts() -> None:
    result = compute_preflight()

    assert result["schema_version"] == "pace-hidden-set-preregistration-preflight-v1"
    assert result["status"] == "blocked_pre_hidden_set"
    assert result["source_drift_errors"] == []
    assert result["decision"] == {
        "capacity_passed": False,
        "true_conflict_passed": False,
        "confirmatory_five_task_frame_feasible": False,
        "status": "blocked_pre_hidden_set",
        "hidden_execution_allowed": False,
        "confirmed_N": None,
        "external_requests": 0,
        "hidden_questions_authored": 0,
        "next_required_actions": result["decision"]["next_required_actions"],
    }
    assert len(result["decision"]["next_required_actions"]) >= 5

    checks = result["readiness"]["checks"]
    assert checks["design_freeze_integrity"] is True
    assert checks["development_pilot_gold_and_signoff"] is True
    for key in (
        "source_disjoint_frame_capacity",
        "bilateral_conflict_frame_capacity",
        "true_conflict_groups_and_bilateral_sources",
        "hidden_allocation_and_question_authorship",
        "hidden_gold_frozen",
        "paired_pilot_data_for_sizing",
        "confirmed_N_and_statistical_preregistration",
        "clinical_statistical_registration_signoffs",
        "hidden_execution_gate_open",
    ):
        assert checks[key] is False
    assert result["readiness"]["ready_to_freeze_hidden_set_preregistration"] is False
    assert result["readiness"]["blockers"]

    capacity = result["capacity"]
    computed = capacity["computed"]
    assert computed["catalog_documents"] == 33
    assert computed["catalog_statuses"] == {"duplicate": 7, "ok": 26}
    assert computed["distinct_available_pdfs"] == 26
    assert computed["minimum_distinct_files_if_missing_source_exempt"] == 58
    assert computed["minimum_distinct_files_with_two_side_conflicts"] == 62
    assert computed["deficit_if_missing_source_exempt"] == 32
    assert computed["deficit_with_bilateral_conflict_files"] == 36
    assert computed["max_families_upper_bound_with_exempt_missing_source"] == 28
    assert computed["source_disjoint_base_frame_feasible"] is False
    assert computed["source_disjoint_bilateral_frame_feasible"] is False
    assert capacity["frozen_precheck_mismatches"] == {}

    allocation = result["hidden_allocation"]
    assert allocation["planned_family_slots"] == 60
    assert allocation["actual_assigned_families"] == 0
    assert allocation["actual_authored_questions"] == 0
    assert allocation["gold_frozen"] is False
    assert allocation["assigned_slot_count"] == 0
    assert allocation["quota_strata"] == 16

    conflicts = result["true_conflicts"]
    assert conflicts["required_independent_same_scope_groups"] == 4
    assert conflicts["allocated_groups"] == 0
    assert conflicts["confirmed_groups"] == 0
    assert conflicts["bilateral_source_pairs_verified"] == 0
    assert conflicts["clinical_adjudication_present"] is False

    gate = result["development_pilot_gate"]
    assert gate["plan_status"] == "planned_ready_for_execution"
    assert gate["executable"] is True
    assert gate["external_requests"] == 0
    assert gate["hidden_execution_allowed"] is False
    assert gate["approved_gold_questions"] == 21
    assert gate["approved_gold_questions_required"] == 21
    assert gate["clinical_signoff"] is True
    assert gate["canonical_gold_present"] is True
    assert gate["canonical_signoff_present"] is True

    planning = result["statistical_planning"]
    assert planning["confirmed_N"] is None
    assert planning["interpretation_required_proposed_N_only"] is None
    assert planning["interpretation_required_hidden_execution_allowed"] is False
    assert planning["numerical_only_control_proposed_N_only"] == 60
    assert planning["numerical_only_control_is_real_proposal"] is False
    assert planning["paired_pilot_data_in_records"] is False
    assert planning["annotation_check"][
        "answer_pilot_in_records"
    ] is False
    assert planning["annotation_check"]["approved_gold_in_records"] == 0
    assert planning["constructed_counterexample"]["hidden_execution_allowed"] is False

    freeze = result["design_freeze"]
    assert freeze["status"] == "design_frozen_unsigned_pending_signoff"
    assert freeze["bound_files"] == 39
    assert freeze["bound_files_verified"] is True
    assert all(value is False for value in freeze["closed_gates"].values())


def test_preflight_package_is_deterministic_and_binds_inputs(tmp_path: Path) -> None:
    first = build_preflight(tmp_path / "a")
    second = build_preflight(tmp_path / "b")

    assert set(first["docs"]) == set(PACKAGE_FILE_NAMES)
    assert first["docs"] == second["docs"]
    assert {path.name for path in (tmp_path / "a").iterdir()} == set(
        PACKAGE_FILE_NAMES
    )
    for name, text in first["docs"].items():
        assert (tmp_path / "a" / name).read_text(encoding="utf-8") == text

    readme = first["docs"]["README.md"]
    assert "blocked_pre_hidden_set" in readme
    assert "26" in readme and "58" in readme and "62" in readme and "60" in readme
    assert "confirmed_N=None" in readme
    assert "不调用模型或网络" in readme
    assert "真实样本量提案" in readme

    provenance = json.loads(first["docs"]["provenance.json"])
    assert provenance["schema_version"] == "pace-hidden-set-preregistration-preflight-v1"
    assert provenance["status"] == "blocked_pre_hidden_set"
    assert provenance["approval_state"] == {
        "ready_to_freeze_hidden_set_preregistration": False,
        "hidden_execution_allowed": False,
        "confirmed_N": None,
        "external_requests": 0,
        "hidden_questions_authored": 0,
        "gold_inferred": False,
    }
    for rel, metadata in provenance["inputs"].items():
        source = REPO_ROOT / rel
        assert source.is_file()
        assert metadata["sha256"] == _sha(source)
        assert metadata["bytes"] == source.stat().st_size
    for name, metadata in provenance["package_files"].items():
        package_file = tmp_path / "a" / name
        assert metadata["sha256"] == _sha(package_file)
        assert metadata["bytes"] == package_file.stat().st_size
    assert DEFAULT_GOLD_PATH.is_file()
    assert DEFAULT_SIGNOFF_PATH.is_file()


def test_freeze_binding_check_detects_drift(tmp_path: Path) -> None:
    assert verify_freeze_bindings()["ok"] is True
    freeze = json.loads(FREEZE_PATH.read_text(encoding="utf-8"))
    key = next(iter(freeze["sha256"]))
    freeze["sha256"][key] = "0" * 64
    changed = tmp_path / "freeze.json"
    changed.write_text(json.dumps(freeze, ensure_ascii=False), encoding="utf-8")

    result = verify_freeze_bindings(changed)

    assert result["ok"] is False
    assert any("bound file drift" in error for error in result["errors"])


def test_cli_writes_package_and_check_fails_closed(tmp_path: Path, capsys) -> None:
    out_dir = tmp_path / "preflight"
    assert main(["--out-dir", str(out_dir)]) == 0
    assert {path.name for path in out_dir.iterdir()} == set(PACKAGE_FILE_NAMES)
    assert out_dir != DEFAULT_OUT_DIR

    assert main(["--check"]) == 1
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["status"] == "blocked_pre_hidden_set"
    assert payload["readiness"]["ready_to_freeze_hidden_set_preregistration"] is False
    assert payload["decision"]["hidden_execution_allowed"] is False

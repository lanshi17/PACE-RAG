"""Tests for the v9 N1-N4 corpus/time-view freeze, exposure lock and preregistration."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL = REPO_ROOT / "eval"
R = EVAL / "reports"
V9 = EVAL / "src/benchmark/data/corpus_expansion_v2"


def _read(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_v9_corpus_time_view_data_freeze_and_new_sources() -> None:
    manifest = _read(V9 / "corpus_manifest.json")
    time_view = _read(V9 / "time_view_v9.json")
    freeze = _read(V9 / "freeze_v9.json")
    candidates = _read(R / "development-pilot-true-conflict-v2-candidates.json")
    ok = [d for d in manifest["documents"] if d.get("status") == "ok"]
    assert len(ok) == manifest["pdf_count"] == 82
    assert len({d["source_id"] for d in ok}) == 82
    assert len({d["pdf_sha256"] for d in ok}) == 82
    assert sum(1 for d in ok if d.get("corpus_membership") == "v8_frozen_baseline") == 74
    new_docs = [d for d in ok if d.get("corpus_membership") == "v9_new_conflict_source"]
    assert len(new_docs) == 8
    conflict_source_ids = sorted({s for c in candidates["candidates"] for s in (c["source_a"]["source_id"], c["source_b"]["source_id"])})
    assert sorted(d["source_id"] for d in new_docs) == conflict_source_ids
    assert all((V9 / d["input_file"]).is_file() for d in ok)
    assert all(_sha(V9 / d["input_file"]) == d["input_sha256"] for d in ok)
    assert time_view["time_view_documents"] == 82
    assert time_view["unknown_year_count"] == 0
    assert time_view["unknown_year_sources"] == []
    assert set(time_view["by_source"]) == {d["source_id"] for d in ok}
    assert freeze["distinct_ok_documents"] == 82
    assert freeze["corpus_manifest_sha256"] == _sha(V9 / "corpus_manifest.json")
    assert freeze["time_view_sha256"] == _sha(V9 / "time_view_v9.json")
    assert freeze["human_freeze_approval_recorded"] is False
    assert freeze["clinical_signoff"] is False
    assert freeze["statistical_signoff"] is False
    assert freeze["gold_frozen"] is False
    assert freeze["hidden_execution_allowed"] is False
    assert freeze["canonical_modified"] is False


def test_v9_frame_roster_exposure_lock_and_preregistration() -> None:
    frame = _read(R / "hidden-candidate-frame-v9.json")
    roster = _read(R / "hidden-roster-predeclaration-v9.json")
    lock = _read(R / "hidden-candidate-frame-exposure-lock-v9.json")
    prereg = _read(R / "hidden-set-preregistration-v9.json")
    candidates = _read(R / "development-pilot-true-conflict-v2-candidates.json")
    expected_pairs = {
        c["candidate_group_id"]: sorted([c["source_a"]["source_id"], c["source_b"]["source_id"]])
        for c in candidates["candidates"]
    }
    assert frame["family_count"] == 60
    assert len(frame["rows"]) == 60
    assert len({r["family"] for r in frame["rows"]}) == 60
    conflict_rows = [r for r in frame["rows"] if r["coverage_dimension"] == "confirmed_same_scope_conflict"]
    assert len(conflict_rows) == 4
    assert {r["true_conflict_group_id"] for r in conflict_rows} == {"N1", "N2", "N3", "N4"}
    for r in conflict_rows:
        assert sorted(r["candidate_sources"]) == expected_pairs[r["true_conflict_group_id"]]
        assert r["model_assisted_review_confirmed"] is True
        assert r["human_clinical_confirmed"] is False
    assert roster["bound_conflict_group_count"] == 4
    assert roster["pending_human_confirmation_conflict_slot_count"] == 4
    assert roster["human_confirmed_conflict_group_count"] == 0
    assert roster["authored_question_count"] == 0
    assert lock["locked_structural"] is True
    assert all(lock["checks"].values())
    assert lock["diagnostics"] == []
    assert lock["conflict_pair_source_overlap_with_development_exposure"]["count"] == 0
    assert lock["conflict_slots_bound"] == 4
    assert lock["planned_question_id_count"] == 180
    assert lock["gold_frozen"] is False
    assert lock["hidden_execution_allowed"] is False
    assert prereg["status"] == "preregistration_v9_technical_questions_and_gold_frozen_pending_human_confirmation_and_signoffs"
    assert {g["candidate_group_id"] for g in prereg["conflict_groups"]} == {"N1", "N2", "N3", "N4"}
    assert prereg["gates"]["hidden_execution_allowed"] is False
    assert prereg["gates"]["independent_human_clinical_confirmation"] is False
    assert prereg["gates"]["hidden_questions_authored"] == 180
    assert prereg["gates"]["hidden_families_authored"] == 60
    assert prereg["gates"]["gold_frozen"] is True
    assert prereg["gates"]["hidden_allocation_filled"] is True
    assert prereg["gates"]["confirmed_N"] is None
    assert prereg["hidden_execution_allowed"] is False


def test_v9_preflight_data_freeze_locked_but_blocked() -> None:
    from pace_rag_eval.hidden_set_preregistration_preflight_v9 import build

    p = build()
    checks = p["readiness"]["checks"]
    for key in (
        "v9_corpus_time_view_data_frozen",
        "v9_upstream_v8_hashes_preserved",
        "v9_frame_predeclared_60_families",
        "v9_conflict_slots_bound_n1_n4",
        "v9_exposure_lock_structural",
        "v9_preregistration_draft_recorded",
        "v9_exposure_text_key_collision_check_completed",
        "external_hidden_authoring_submission_present",
        "hidden_gold_frozen",
        "hidden_allocation_filled",
        "v9_new_source_automated_pre_review_complete",
        "v9_human_review_packet_ready",
        "v9_statistical_planning_packet_ready",
    ):
        assert checks[key] is True, key
    for key in (
        "v9_independent_human_conflict_confirmation",
        "v9_human_freeze_approval_recorded",
        "v9_clinical_statistical_signoffs",
        "v9_new_source_clinical_license_review_recorded",
        "confirmed_N_and_scenario_grid_ready",
        "v9_hidden_execution_gate_open",
    ):
        assert checks[key] is False, key
    assert p["status"] == "blocked_pre_hidden_set"
    assert p["readiness"]["data_freeze_and_structural_lock_complete"] is True
    assert p["readiness"]["review_readiness_packets_complete"] is True
    assert p["readiness"]["ready_to_freeze_hidden_set_preregistration"] is False
    assert len(p["readiness"]["blockers"]) == 6
    assert p["decision"]["hidden_execution_allowed"] is False
    assert p["decision"]["confirmed_N"] is None
    assert p["decision"]["new_conflict_sources_in_v9_corpus"] == 8
    assert p["decision"]["model_assisted_confirmed_conflict_groups"] == 4


def test_v9_external_authoring_validator_pending_and_invalid(tmp_path: Path) -> None:
    from pace_rag_eval.hidden_authoring_validate_v9 import validate

    pending = validate(None)
    assert pending["status"] == "pending_external_custodian_authoring_0_of_180"
    assert pending["authored_question_count"] == 0
    assert not any(pending["checks"].values())
    assert pending["hidden_execution_allowed"] is False
    bad = tmp_path / "bad-v9.json"
    bad.write_text(json.dumps({"families": [{"family_id": "R2-HID-GA-01", "variants": {}}]}), encoding="utf-8")
    result = validate(bad)
    assert result["authored_question_count"] == 0
    assert result["status"] == "authoring_submission_incomplete_or_invalid"


def test_v9_gold_freeze_gate_blocks_without_external_review() -> None:
    from pace_rag_eval.hidden_gold_freeze_v9 import build

    r = build()
    assert r["status"] == "blocked_pending_external_custodian_authoring_review_and_human_clinical_signoff"
    assert r["gold_frozen"] is False
    assert r["hidden_execution_allowed"] is False
    assert r["gold_candidate_provided"] is False
    assert r["review_package_provided"] is False


def test_v9_repository_submission_gold_and_technical_review_are_frozen() -> None:
    from pace_rag_eval.hidden_authoring_validate_v9 import validate as validate_authoring

    submission = REPO_ROOT / "eval/src/benchmark/qa/dataset/pace_conditions_v1/hidden_v9_authoring_submission.json"
    validation = validate_authoring(submission)
    assert validation["status"] == "all_60_families_180_questions_validated_for_independent_review"
    assert validation["authored_family_count"] == 60
    assert validation["authored_question_count"] == 180
    assert all(validation["checks"].values())
    frozen = _read(REPO_ROOT / "eval/src/benchmark/qa/dataset/pace_conditions_v1/hidden_v9_gold_frozen.json")
    assert frozen["gold_frozen"] is True
    assert frozen["status"] == "technical_gold_frozen_v9_pending_independent_human_clinical_signoff"
    assert frozen["question_count"] == 180
    assert len(frozen["questions"]) == 180
    assert frozen["independent_human_clinical_signoff"] is False
    assert frozen["hidden_execution_allowed"] is False
    review = _read(REPO_ROOT / "eval/src/benchmark/qa/dataset/pace_conditions_v1/hidden_v9_technical_review.json")
    assert review["status"] == "technical_quality_review_passed_60_families_180_questions_model_assisted"
    assert review["technical_signoff"] is True
    assert review["reviewed_family_count"] == 60
    assert review["reviewed_question_count"] == 180


def test_v9_allocation_and_review_readiness_artifacts() -> None:
    alloc = _read(REPO_ROOT / "eval/src/benchmark/qa/dataset/pace_conditions_v1/hidden_v9_allocation.json")
    assert alloc["actual_assigned_families"] == 60
    assert alloc["actual_authored_questions"] == 180
    assert alloc["gold_frozen"] is True
    assert len(alloc["slots"]) == 60
    assert all(len(s["question_ids"]) == 3 for s in alloc["slots"])
    pre = _read(REPO_ROOT / "eval/reports/hidden-v9-new-source-clinical-license-pre-review.json")
    assert pre["status"] == "automated_source_pre_review_complete_8_sources_pending_independent_human_clinical_license_signoff"
    assert pre["source_count"] == 8
    assert len({r["source_id"] for r in pre["records"]}) == 8
    assert pre["independent_human_clinical_license_signoff"] is False
    human = _read(REPO_ROOT / "eval/reports/hidden-v9-human-review-packet.json")
    assert human["status"] == "human_review_packet_ready_pending_independent_human_signatures"
    assert len(human["items"]) == 5
    assert human["independent_human_signoffs_recorded"] is False
    stats = _read(REPO_ROOT / "eval/reports/hidden-v9-statistical-planning-packet.json")
    assert stats["status"] == "statistical_planning_packet_ready_pending_signed_resource_limits_and_scenario_grid"
    assert stats["confirmed_N"] is None
    assert stats["signed_resource_limits"] is None
    assert stats["scenario_grid_approved"] is False

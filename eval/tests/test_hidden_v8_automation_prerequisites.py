"""Tests for automated v8 hidden-preregistration prerequisite artifacts."""

from __future__ import annotations

import json
from pathlib import Path

from pace_rag_eval.development_pilot_corpus_v8_pdf_review import build as build_pdf_review
from pace_rag_eval.development_pilot_supplementary_gold_v2_candidate import build as build_gold_v2
from pace_rag_eval.development_pilot_true_conflict_v2_screening import build as build_conflict_screening
from pace_rag_eval.hidden_authoring_validate_v8 import validate as validate_authoring


def test_v8_new_pdf_automated_review_covers_48() -> None:
    report = build_pdf_review()
    assert report["status"] == "48_new_pdfs_automated_review_complete_pending_independent_clinical_license_signoff"
    assert report["record_count"] == 48
    assert all(report["checks"].values())
    assert report["independent_clinical_license_signoff"] is False
    assert report["hidden_execution_allowed"] is False
    assert sum(report["license_signal_counts"].values()) == 48
    assert sum(report["clinical_relevance_screen_counts"].values()) == 48


def test_supplementary_gold_v2_candidate_keeps_gold_unfrozen() -> None:
    out = build_gold_v2()
    candidate = out["candidate"]
    assert candidate["status"] == "23_family_69_question_candidate_pending_clinical_signoff_not_frozen"
    assert candidate["family_count"] == 23
    assert candidate["question_count"] == 69
    assert candidate["gold_frozen"] is False
    assert candidate["clinical_signoff"] is False
    assert candidate["v1_still_frozen"] is True
    assert len(candidate["questions"]) == 69
    assert out["template"]["clinical_signoff"] is False


def test_hidden_authoring_validator_pending_and_invalid(tmp_path: Path) -> None:
    pending = validate_authoring(None)
    assert pending["status"] == "pending_external_custodian_authoring_0_of_180"
    assert pending["authored_question_count"] == 0
    assert not any(pending["checks"].values())
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"families": [{"family_id": "R2-HID-CE-09", "variants": {}}]}), encoding="utf-8")
    result = validate_authoring(bad)
    assert result["authored_question_count"] == 0
    assert result["status"] == "authoring_submission_incomplete_or_invalid"


def test_true_conflict_v2_screening_finds_no_confirmed_groups() -> None:
    report = build_conflict_screening()
    assert report["high_confidence_confirmed_groups"] == 0
    assert report["required_groups"] == 4
    assert report["low_confidence_flagged_candidates"] == 2
    assert report["hidden_execution_allowed"] is False
    for cand in report["candidates"]:
        assert cand["locator_a"]["page"] is not None
        assert cand["locator_b"]["page"] is not None
        assert cand["clinical_adjudication_recorded"] is False


def test_low_confidence_conflict_clinical_review_checklist() -> None:
    from pace_rag_eval.development_pilot_true_conflict_v2_clinical_review_checklist import build

    checklist = build()
    assert checklist["status"] == "2_low_confidence_candidates_ready_for_independent_clinical_review_not_adjudicated"
    assert checklist["candidate_count"] == 2
    assert checklist["confirmed_true_conflict_count"] == 0
    assert checklist["hidden_execution_allowed"] is False
    assert checklist["remaining_additional_groups_after_both_confirmed"] == 2
    for cand in checklist["candidates"]:
        assert cand["source_a"]["page"] and cand["source_b"]["page"]
        assert cand["source_a"]["quote"] and cand["source_b"]["quote"]
        assert cand["disposition"] is None
        assert cand["required_review_fields"]
        assert {q["id"] for q in cand["review_questions"]} == {f"Q{i}" for i in range(1, 10)}


def test_low_confidence_conflict_review_result_rejects_both() -> None:
    from pace_rag_eval.development_pilot_true_conflict_v2_clinical_review_result import build

    result = build()
    assert result["status"] == "model_assisted_evidence_review_completed_2_candidates_2_rejected_0_confirmed"
    assert result["dispositions"] == {"C1": "reject", "C2": "reject"}
    assert result["confirmed_true_conflict_count"] == 0
    assert result["remaining_additional_groups_needed"] == 4
    assert result["independent_human_clinical_signoff"] is False
    assert result["hidden_execution_allowed"] is False
    for cand in result["candidates"]:
        assert cand["page_locator_verified"] == "yes"
        assert cand["source_exposure_clean"] == "yes"
        assert cand["incompatible_recommendations"] == "no"
        assert cand["clinical_adjudication"] == "not_a_true_conflict"


def test_new_true_conflict_candidates_four_distinct_clean_sources() -> None:
    from pace_rag_eval.development_pilot_true_conflict_v2_candidates import build

    report = build()
    assert report["status"] == "4_candidate_groups_prepared_for_independent_clinical_review_pending_adjudication"
    assert report["candidate_count"] == 4
    assert report["distinct_source_count"] == 8
    assert report["all_sources_exposure_clean"] is True
    assert report["all_groups_use_distinct_sources"] is True
    assert len(report["sources_outside_frozen_v8_corpus"]) == 8
    assert report["corpus_time_view_expansion_required_before_hidden_use"] is True
    assert report["hidden_execution_allowed"] is False
    for cand in report["candidates"]:
        assert cand["locator_a"]["page"] is not None
        assert cand["locator_b"]["page"] is not None
        assert cand["locator_a"]["quote"] and cand["locator_b"]["quote"]
        assert cand["source_exposure_clean"] is True
        assert cand["clinical_adjudication_recorded"] is False


def test_new_true_conflict_candidate_clinical_review_checklist() -> None:
    from pace_rag_eval.development_pilot_true_conflict_v2_candidates_clinical_review_checklist import build

    checklist = build()
    assert checklist["status"] == "4_new_candidates_ready_for_independent_clinical_review_not_adjudicated"
    assert checklist["candidate_count"] == 4
    assert checklist["confirmed_true_conflict_count"] == 0
    assert checklist["hidden_execution_allowed"] is False
    for cand in checklist["candidates"]:
        assert cand["source_a"]["page"] and cand["source_b"]["page"]
        assert cand["source_a"]["quote"] and cand["source_b"]["quote"]
        assert cand["disposition"] is None
        assert cand["required_review_fields"]
        assert {q["id"] for q in cand["review_questions"]} == {f"Q{i}" for i in range(1, 10)}


def test_new_true_conflict_candidate_review_confirms_all_pending_human() -> None:
    from pace_rag_eval.development_pilot_true_conflict_v2_candidates_clinical_review_result import build

    result = build()
    assert result["status"] == "model_assisted_evidence_review_completed_4_candidates_4_confirmed_pending_human_clinical_confirmation"
    assert result["dispositions"] == {
        "N1": "confirmed_true_conflict",
        "N2": "confirmed_true_conflict",
        "N3": "confirmed_true_conflict",
        "N4": "confirmed_true_conflict",
    }
    assert result["confirmed_true_conflict_count"] == 4
    assert result["rejected_count"] == 0
    assert result["remaining_additional_groups_needed"] == 0
    assert result["independent_human_clinical_signoff"] is False
    assert result["corpus_time_view_expansion_required_before_hidden_use"] is True
    assert result["hidden_execution_allowed"] is False
    for cand in result["candidates"]:
        assert cand["page_locator_verified"] == "yes"
        assert cand["source_exposure_clean"] == "yes"
        assert cand["incompatible_recommendations"] == "yes"
        assert cand["disposition"] == "confirmed_true_conflict"


def test_v8_preflight_tracks_new_conflict_candidates_but_remains_blocked() -> None:
    from pace_rag_eval.hidden_set_preregistration_preflight_v8 import build

    preflight = build()
    checks = preflight["readiness"]["checks"]
    assert checks["new_true_conflict_v2_candidates_prepared"] is True
    assert checks["new_true_conflict_v2_checklist_ready"] is True
    assert checks["new_true_conflict_v2_review_completed"] is True
    assert checks["new_true_conflict_v2_sources_exposure_clean"] is True
    assert checks["new_true_conflict_v2_sources_in_frozen_v8_corpus"] is False
    assert checks["new_true_conflict_v2_human_clinical_signoff"] is False
    assert preflight["status"] == "blocked_pre_hidden_set"
    assert preflight["decision"]["hidden_execution_allowed"] is False
    assert preflight["decision"]["new_model_assisted_confirmed_conflict_groups"] == 4
    assert preflight["decision"]["new_conflict_sources_outside_frozen_v8_corpus"] == 8

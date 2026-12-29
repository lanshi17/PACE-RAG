"""Read-only v8 hidden-set preregistration preflight.

Reflects the v8 corpus/time-view freeze, recorded true conflicts, frozen
supplementary gold (21 families / 63 questions) and the pending VC-08/VC-09
missing-source families.  Fail-closed: never assigns hidden families, never
authors hidden questions, never opens hidden execution.
"""

from __future__ import annotations

import argparse, hashlib, json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
DEFAULT_OUT = R / "hidden-set-preregistration-preflight-v8"

V8_FREEZE = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/freeze_v8.json"
V8_MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
TRUE_CONFLICT = R / "development-pilot-true-conflict-result.json"
SUPP_GOLD = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_supplementary_gold_v1.json"
SUPP_SIGNOFF = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_supplementary_signoff_v1.json"
SUPP_FREEZE = R / "development-pilot-supplementary-gold-freeze-result.json"
MISSING_DRAFTS = R / "development-pilot-supplementary-missing-source-drafts-v1.json"
MISSING_REVIEW = R / "development-pilot-supplementary-missing-source-clinical-review.json"
MISSING_GOLD_DRAFT = R / "development-pilot-supplementary-missing-source-gold-draft-v1.json"
MISSING_GOLD_REVIEW = R / "development-pilot-supplementary-missing-source-gold-review-result.json"
GOLD_V2_CANDIDATE = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_supplementary_gold_v2_candidate.json"
PDF_PRE_REVIEW = R / "development-pilot-corpus-expansion-v8-pdf-review.json"
AUTHORING_VALIDATION = R / "hidden-authoring-validation-v8.json"
CONFLICT_V2_SCREENING = R / "development-pilot-true-conflict-v2-screening.json"
CONFLICT_REVIEW_CHECKLIST = R / "development-pilot-true-conflict-v2-clinical-review-checklist.json"
CONFLICT_REVIEW_RESULT = R / "development-pilot-true-conflict-v2-clinical-review-result.json"
NEW_CONFLICT_CANDIDATES = R / "development-pilot-true-conflict-v2-candidates.json"
NEW_CONFLICT_CHECKLIST = R / "development-pilot-true-conflict-v2-candidates-clinical-review-checklist.json"
NEW_CONFLICT_RESULT = R / "development-pilot-true-conflict-v2-candidates-clinical-review-result.json"
ROSTER_PREDECL = R / "hidden-roster-predeclaration-v8.json"
FRAME_PREDECL = R / "hidden-candidate-frame-v8.json"
CONFLICT_REUSE = R / "development-pilot-true-conflict-reuse-resolution.json"
EXPOSURE_LOCK = R / "hidden-candidate-frame-exposure-lock-v8.json"
HIDDEN_ALLOCATION = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_allocation.json"
SIZING = REPO_ROOT / "docs/2026-12-22/v7/sizing-control.json"
V7_FREEZE = REPO_ROOT / "docs/2026-12-22/v7/freeze.json"
SCHEMA = "pace-hidden-set-preregistration-preflight-v8"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build() -> dict[str, Any]:
    v8f = _read(V8_FREEZE)
    v8m = _read(V8_MANIFEST)
    docs = v8m["documents"]
    ok_docs = [d for d in docs if d.get("status") == "ok"]
    distinct_ok = len({d["pdf_sha256"] for d in ok_docs})
    status_counts: dict[str, int] = {}
    for d in docs:
        status_counts[d.get("status", "unknown")] = status_counts.get(d.get("status", "unknown"), 0) + 1

    alloc = _read(HIDDEN_ALLOCATION)
    slots = alloc["slots"]
    planned_families = int(alloc["planned_family_slots"])
    strata: dict[str, int] = {}
    for s in slots:
        strata[s["coverage_dimension"]] = strata.get(s["coverage_dimension"], 0) + 1
    missing_source_slots = strata.get("missing_source_behavior", 0)
    conflict_slots = strata.get("confirmed_same_scope_conflict", 0)
    required_exempt = planned_families - missing_source_slots
    required_bilateral = required_exempt + conflict_slots

    tc = _read(TRUE_CONFLICT)
    supp = _read(SUPP_GOLD)
    supp_freeze = _read(SUPP_FREEZE)
    missing = _read(MISSING_DRAFTS)
    missing_review = _read(MISSING_REVIEW) if MISSING_REVIEW.is_file() else {}
    missing_gold_draft = _read(MISSING_GOLD_DRAFT) if MISSING_GOLD_DRAFT.is_file() else {}
    missing_gold_review = _read(MISSING_GOLD_REVIEW) if MISSING_GOLD_REVIEW.is_file() else {}
    gold_v2_candidate = _read(GOLD_V2_CANDIDATE) if GOLD_V2_CANDIDATE.is_file() else {}
    pdf_pre_review = _read(PDF_PRE_REVIEW) if PDF_PRE_REVIEW.is_file() else {}
    authoring_validation = _read(AUTHORING_VALIDATION) if AUTHORING_VALIDATION.is_file() else {}
    conflict_v2_screening = _read(CONFLICT_V2_SCREENING) if CONFLICT_V2_SCREENING.is_file() else {}
    conflict_review_checklist = _read(CONFLICT_REVIEW_CHECKLIST) if CONFLICT_REVIEW_CHECKLIST.is_file() else {}
    conflict_review_result = _read(CONFLICT_REVIEW_RESULT) if CONFLICT_REVIEW_RESULT.is_file() else {}
    new_conflict_candidates = _read(NEW_CONFLICT_CANDIDATES) if NEW_CONFLICT_CANDIDATES.is_file() else {}
    new_conflict_checklist = _read(NEW_CONFLICT_CHECKLIST) if NEW_CONFLICT_CHECKLIST.is_file() else {}
    new_conflict_result = _read(NEW_CONFLICT_RESULT) if NEW_CONFLICT_RESULT.is_file() else {}
    roster_predecl = _read(ROSTER_PREDECL) if ROSTER_PREDECL.is_file() else {}
    frame_predecl = _read(FRAME_PREDECL) if FRAME_PREDECL.is_file() else {}
    conflict_reuse = _read(CONFLICT_REUSE) if CONFLICT_REUSE.is_file() else {}
    exposure_lock = _read(EXPOSURE_LOCK) if EXPOSURE_LOCK.is_file() else {}
    sizing = _read(SIZING)
    v7f = _read(V7_FREEZE)

    assigned_slots = [s for s in slots if s.get("status") != "unassigned" or s.get("scenario_family_id") or s.get("question_ids")]
    auth_families = int(alloc.get("actual_assigned_families", 0))
    auth_questions = int(alloc.get("actual_authored_questions", 0))

    # strata coverage of frozen supplementary gold (21 families) + pending missing-source drafts (2)
    # mapped from the clean batch proposal table and missing-source drafts
    clean_path = R / "development-pilot-supplementary-batch-clean.json"
    dim_by_family = {}
    if clean_path.is_file():
        clean = _read(clean_path)
        for rows in (clean.get("by_task") or {}).values():
            for p in rows or []:
                if p.get("proposed_family_id"):
                    dim_by_family[p["proposed_family_id"]] = p.get("coverage_dimension")
    frozen_family_ids = sorted({q["family_id"] for q in supp.get("questions", [])})
    supp_strata: dict[str, int] = {}
    for fid in frozen_family_ids:
        dim = dim_by_family.get(fid)
        if dim:
            supp_strata[dim] = supp_strata.get(dim, 0) + 1
    pending_missing_strata = {}
    for fam in missing.get("family_drafts", []):
        dim = fam.get("coverage_dimension")
        pending_missing_strata[dim] = pending_missing_strata.get(dim, 0) + 1

    checks = {
        "v8_corpus_time_view_frozen": v8f.get("status") == "corpus_time_view_frozen_pending_hidden_and_clinical_signoffs" and distinct_ok == 74,
        "source_disjoint_frame_capacity_v8": distinct_ok >= required_exempt,
        "bilateral_conflict_frame_capacity_v8": distinct_ok >= required_bilateral,
        "true_conflict_groups_recorded": int(tc.get("group_count", 0)) >= conflict_slots and int(tc.get("bilateral_source_pairs", 0)) >= conflict_slots and tc.get("clinical_adjudication_present") is True,
        "hidden_conflict_groups_source_exposure_clean": int(conflict_reuse.get("eligible_group_count", 0)) >= conflict_slots,
        "exposure_aware_frame_structural_lock": bool(exposure_lock.get("locked_structural")) and not exposure_lock.get("diagnostics"),
        "supplementary_gold_frozen": bool(supp_freeze.get("gold_frozen")) and bool(supp.get("gold_frozen")) and supp_freeze.get("status", "").startswith("supplementary_gold_v1_frozen"),
        "missing_source_families_drafted_for_review": len(missing.get("family_drafts", [])) == missing_source_slots,
        "missing_source_gold_reviewed": bool(missing_gold_review.get("pass_count") == 6) and bool(missing_gold_review.get("status", "").startswith("all_6_missing_source_gold_rubrics_review_passed")),
        "supplementary_gold_v2_candidate_ready_pending_clinical_signoff": str(gold_v2_candidate.get("status", "")).startswith("23_family_69_question_candidate_pending_clinical_signoff"),
        "v8_new_pdf_automated_pre_review_complete": pdf_pre_review.get("status") == "48_new_pdfs_automated_review_complete_pending_independent_clinical_license_signoff",
        "new_true_conflict_candidate_screen_completed": str(conflict_v2_screening.get("status", "")).startswith("screened_clean_corpus_0_high_confidence_confirmed"),
        "true_conflict_v2_clinical_review_checklist_ready": conflict_review_checklist.get("status") == "2_low_confidence_candidates_ready_for_independent_clinical_review_not_adjudicated" and conflict_review_checklist.get("candidate_count") == 2,
        "true_conflict_v2_clinical_review_completed": str(conflict_review_result.get("status", "")).startswith("model_assisted_evidence_review_completed_2_candidates_2_rejected_0_confirmed") and conflict_review_result.get("all_candidates_reviewed") is True and set(conflict_review_result.get("dispositions", {}).values()) == {"reject"},
        "new_true_conflict_v2_candidates_prepared": str(new_conflict_candidates.get("status", "")) == "4_candidate_groups_prepared_for_independent_clinical_review_pending_adjudication" and new_conflict_candidates.get("candidate_count") == 4 and new_conflict_candidates.get("distinct_source_count") == 8 and new_conflict_candidates.get("all_sources_exposure_clean") is True,
        "new_true_conflict_v2_checklist_ready": new_conflict_checklist.get("status") == "4_new_candidates_ready_for_independent_clinical_review_not_adjudicated" and new_conflict_checklist.get("candidate_count") == 4,
        "new_true_conflict_v2_review_completed": str(new_conflict_result.get("status", "")) == "model_assisted_evidence_review_completed_4_candidates_4_confirmed_pending_human_clinical_confirmation" and new_conflict_result.get("all_candidates_reviewed") is True and new_conflict_result.get("confirmed_true_conflict_count") == 4 and set(new_conflict_result.get("dispositions", {}).values()) == {"confirmed_true_conflict"},
        "new_true_conflict_v2_sources_exposure_clean": new_conflict_candidates.get("all_sources_exposure_clean") is True and new_conflict_candidates.get("all_groups_use_distinct_sources") is True,
        "new_true_conflict_v2_sources_in_frozen_v8_corpus": len(new_conflict_candidates.get("sources_outside_frozen_v8_corpus", [])) == 0,
        "new_true_conflict_v2_human_clinical_signoff": new_conflict_result.get("independent_human_clinical_signoff") is True,
        "external_hidden_authoring_submission_present": authoring_validation.get("authored_question_count") == 180,
        "hidden_allocation_filled": auth_families >= planned_families and auth_questions > 0 and bool(slots) and all(s.get("status") != "unassigned" for s in slots),
        "hidden_gold_frozen": bool(alloc.get("gold_frozen")),
        "confirmed_N_and_scenario_grid_ready": sizing.get("confirmed_N") is not None and bool(sizing.get("scenario_grid_approved")) and bool(sizing.get("signed_resource_limits")),
        "v8_clinical_statistical_signoffs": bool(v8f.get("clinical_signoff")) and bool(v8f.get("statistical_signoff")),
        "hidden_execution_gate_open": bool(v8f.get("hidden_execution_allowed")) and bool(alloc.get("gold_frozen")),
    }
    blockers = []
    if not checks["hidden_allocation_filled"]:
        blockers.append(f"hidden allocation unfilled: {auth_families}/{planned_families} families, {auth_questions} questions authored")
    if not checks["external_hidden_authoring_submission_present"]:
        blockers.append(f"external hidden authoring submission absent: {authoring_validation.get('authored_question_count', 0)}/180 questions validated")
    if not checks["v8_new_pdf_automated_pre_review_complete"]:
        blockers.append("v8 48 new PDF automated documentary pre-review incomplete")
    if not checks["new_true_conflict_candidate_screen_completed"]:
        blockers.append("new true-conflict exposure-clean candidate screening incomplete")
    if not checks["true_conflict_v2_clinical_review_checklist_ready"]:
        blockers.append("low-confidence true-conflict clinical review checklist missing")
    if not checks["true_conflict_v2_clinical_review_completed"]:
        blockers.append("low-confidence true-conflict clinical review result missing/incomplete")
    if not checks["new_true_conflict_v2_candidates_prepared"]:
        blockers.append("4 new source-exposure-clean true-conflict candidates are missing or incomplete")
    if not checks["new_true_conflict_v2_checklist_ready"]:
        blockers.append("4 new true-conflict candidates clinical review checklist missing/incomplete")
    if not checks["new_true_conflict_v2_review_completed"]:
        blockers.append("4 new true-conflict candidates model-assisted review missing/incomplete")
    if not checks["new_true_conflict_v2_sources_exposure_clean"]:
        blockers.append("new true-conflict candidate source exposure/distinct-source check failed")
    if not checks["new_true_conflict_v2_sources_in_frozen_v8_corpus"]:
        blockers.append("4 new model-assisted-confirmed conflict groups use 8 sources all outside the frozen v8 corpus; require a new corpus/time-view freeze and preregistration before hidden use")
    if not checks["new_true_conflict_v2_human_clinical_signoff"]:
        blockers.append("4 new true-conflict groups are model-assisted evidence-review confirmed only; independent human clinical confirmation/signoff is absent")
    if not checks["supplementary_gold_v2_candidate_ready_pending_clinical_signoff"]:
        blockers.append("supplementary gold v2 candidate not assembled/pending clinical signoff")
    if not checks["hidden_gold_frozen"]:
        blockers.append("hidden gold is not frozen")
    if not checks["confirmed_N_and_scenario_grid_ready"]:
        blockers.append(f"confirmed_N={sizing.get('confirmed_N')}, signed_resource_limits={sizing.get('signed_resource_limits')}, scenario_grid_approved={sizing.get('scenario_grid_approved')}")
    if not checks["v8_clinical_statistical_signoffs"]:
        blockers.append("v8 clinical/statistical signoff false; v8 freeze remains pending hidden and clinical signoffs")
    if not checks["hidden_execution_gate_open"]:
        blockers.append("hidden execution is not allowed")
    if not checks["v8_corpus_time_view_frozen"]:
        blockers.append("v8 corpus/time-view freeze is missing or document count drift")
    if not checks["hidden_conflict_groups_source_exposure_clean"]:
        blockers.append(
            f"hidden true-conflict groups blocked by development source exposure and unfreezed new sources: "
            f"{conflict_reuse.get('eligible_group_count', 0)}/{conflict_slots} eligible from recorded reuse set "
            f"(blocked {conflict_reuse.get('blocked_group_ids')}); 4 new model-assisted-confirmed groups (N1-N4) use 8 exposure-clean sources outside frozen v8 corpus and lack human clinical signoff"
        )
    if not checks["exposure_aware_frame_structural_lock"]:
        blockers.append("exposure-aware hidden candidate frame structural lock is not valid")
    ready = all(checks.values())
    status = "ready_to_freeze_hidden_set_preregistration" if ready else "blocked_pre_hidden_set"

    missing_source_review_status = missing_review.get("status")
    result = {
        "schema_version": SCHEMA,
        "scope": "read_only_v8_preflight_no_hidden_questions_no_gold_inference_no_execution",
        "status": status,
        "readiness": {"checks": checks, "ready_to_freeze_hidden_set_preregistration": ready, "blockers": blockers},
        "v8_corpus_time_view": {
            "status": v8f.get("status"), "version": v8f.get("version"),
            "distinct_ok_documents": distinct_ok, "manifest_status_counts": status_counts,
            "time_view_unknown_year_count": v8f.get("time_view_unknown_year_count"),
            "canonical_modified": v8f.get("canonical_modified"),
            "clinical_signoff": v8f.get("clinical_signoff"), "statistical_signoff": v8f.get("statistical_signoff"),
            "gold_frozen": v8f.get("gold_frozen"), "hidden_execution_allowed": v8f.get("hidden_execution_allowed"),
        },
        "capacity": {
            "available_ok_documents": distinct_ok,
            "base_family_quota": planned_families,
            "missing_source_slots": missing_source_slots,
            "conflict_slots": conflict_slots,
            "required_distinct_files_missing_source_exempt": required_exempt,
            "required_distinct_files_with_bilateral_conflicts": required_bilateral,
            "deficit_missing_source_exempt": max(0, required_exempt - distinct_ok),
            "deficit_with_bilateral_conflicts": max(0, required_bilateral - distinct_ok),
            "feasible": distinct_ok >= required_bilateral,
        },
        "true_conflicts": {
            "required_groups": conflict_slots, "recorded_groups": tc.get("group_count"),
            "distinct_sources": tc.get("distinct_source_count"), "bilateral_pairs": tc.get("bilateral_source_pairs"),
            "clinical_adjudication_present": tc.get("clinical_adjudication_present"),
            "signoff_attestation": tc.get("signoff_attestation"),
        },
        "conflict_reuse_resolution": {
            "status": conflict_reuse.get("status"),
            "eligible_group_count": conflict_reuse.get("eligible_group_count"),
            "blocked_group_count": conflict_reuse.get("blocked_group_count"),
            "eligible_group_ids": conflict_reuse.get("eligible_group_ids"),
            "blocked_group_ids": conflict_reuse.get("blocked_group_ids"),
            "required_new_independent_groups": conflict_reuse.get("required_new_independent_groups"),
            "path": str(CONFLICT_REUSE.relative_to(REPO_ROOT)) if CONFLICT_REUSE.is_file() else None,
        },
        "supplementary_progress": {
            "frozen_gold_families": len(frozen_family_ids), "frozen_gold_questions": len(supp.get("questions", [])),
            "gold_frozen": bool(supp.get("gold_frozen")), "clinical_signoff": bool(_read(SUPP_SIGNOFF).get("clinical_signoff")) if SUPP_SIGNOFF.is_file() else False,
            "supplementary_strata_covered": dict(sorted(supp_strata.items())),
            "missing_source_families_drafted": len(missing.get("family_drafts", [])),
            "missing_source_clinical_review_status": missing_source_review_status,
            "missing_source_family_ids": [f["family_id"] for f in missing.get("family_drafts", [])],
            "missing_source_gold_draft_status": missing_gold_draft.get("status"),
            "missing_source_gold_review_status": missing_gold_review.get("status"),
            "missing_source_gold_review_pass_count": missing_gold_review.get("pass_count"),
            "missing_source_gold_review_question_count": missing_gold_review.get("question_count"),
            "missing_source_gold_review_project_id": (missing_gold_review.get("provenance") or {}).get("project_id"),
            "missing_source_gold_pending": "clinical_signoff_and_supplementary_gold_v2_refreeze",
            "gold_v2_candidate_status": gold_v2_candidate.get("status"),
            "gold_v2_candidate_family_count": gold_v2_candidate.get("family_count"),
            "gold_v2_candidate_question_count": gold_v2_candidate.get("question_count"),
            "gold_v2_candidate_bound_sha256": gold_v2_candidate.get("bound_question_set_sha256"),
            "gold_v2_candidate_gold_frozen": gold_v2_candidate.get("gold_frozen"),
            "pending_review_projects": [],
        },
        "hidden_allocation": {
            "status": alloc.get("status"), "planned_family_slots": planned_families,
            "planned_variants_per_family": alloc.get("planned_variants_per_family"),
            "actual_assigned_families": auth_families, "actual_authored_questions": auth_questions,
            "gold_frozen": bool(alloc.get("gold_frozen")), "assigned_slot_count": len(assigned_slots),
            "quota_strata": dict(sorted(strata.items())),
            "roster_predeclaration": {
                "status": roster_predecl.get("status"),
                "slot_count": roster_predecl.get("slot_count"),
                "assigned_family_count": roster_predecl.get("assigned_family_count"),
                "authored_question_count": roster_predecl.get("authored_question_count"),
                "distinct_candidate_documents": frame_predecl.get("distinct_candidate_documents"),
                "eligible_conflict_group_count": roster_predecl.get("eligible_conflict_group_count"),
                "blocked_conflict_slot_count": roster_predecl.get("blocked_conflict_slot_count"),
                "path": str(ROSTER_PREDECL.relative_to(REPO_ROOT)) if ROSTER_PREDECL.is_file() else None,
            },
            "exposure_aware_frame_lock": {
                "status": exposure_lock.get("status"),
                "locked_structural": exposure_lock.get("locked_structural"),
                "text_key_collision_check_status": exposure_lock.get("text_key_collision_check_status"),
                "diagnostics": exposure_lock.get("diagnostics"),
                "lock_digest": exposure_lock.get("lock_digest"),
                "path": str(EXPOSURE_LOCK.relative_to(REPO_ROOT)) if EXPOSURE_LOCK.is_file() else None,
            },
        },
        "automation_progress": {
            "v8_new_pdf_automated_pre_review": {
                "status": pdf_pre_review.get("status"),
                "record_count": pdf_pre_review.get("record_count"),
                "license_signal_counts": pdf_pre_review.get("license_signal_counts"),
                "clinical_relevance_screen_counts": pdf_pre_review.get("clinical_relevance_screen_counts"),
                "independent_clinical_license_signoff": pdf_pre_review.get("independent_clinical_license_signoff"),
                "path": str(PDF_PRE_REVIEW.relative_to(REPO_ROOT)) if PDF_PRE_REVIEW.is_file() else None,
            },
            "supplementary_gold_v2_candidate": {
                "status": gold_v2_candidate.get("status"),
                "family_count": gold_v2_candidate.get("family_count"),
                "question_count": gold_v2_candidate.get("question_count"),
                "gold_frozen": gold_v2_candidate.get("gold_frozen"),
                "clinical_signoff": gold_v2_candidate.get("clinical_signoff"),
                "path": str(GOLD_V2_CANDIDATE.relative_to(REPO_ROOT)) if GOLD_V2_CANDIDATE.is_file() else None,
            },
            "external_hidden_authoring_validation": {
                "status": authoring_validation.get("status"),
                "authored_family_count": authoring_validation.get("authored_family_count"),
                "authored_question_count": authoring_validation.get("authored_question_count"),
                "path": str(AUTHORING_VALIDATION.relative_to(REPO_ROOT)) if AUTHORING_VALIDATION.is_file() else None,
            },
            "true_conflict_v2_candidate_screening": {
                "status": conflict_v2_screening.get("status"),
                "exposure_clean_documents": conflict_v2_screening.get("exposure_clean_documents"),
                "high_confidence_confirmed_groups": conflict_v2_screening.get("high_confidence_confirmed_groups"),
                "low_confidence_flagged_candidates": conflict_v2_screening.get("low_confidence_flagged_candidates"),
                "path": str(CONFLICT_V2_SCREENING.relative_to(REPO_ROOT)) if CONFLICT_V2_SCREENING.is_file() else None,
            },
            "true_conflict_v2_clinical_review_checklist": {
                "status": conflict_review_checklist.get("status"),
                "candidate_count": conflict_review_checklist.get("candidate_count"),
                "confirmed_true_conflict_count": conflict_review_checklist.get("confirmed_true_conflict_count"),
                "remaining_additional_groups_after_both_confirmed": conflict_review_checklist.get("remaining_additional_groups_after_both_confirmed"),
                "path": str(CONFLICT_REVIEW_CHECKLIST.relative_to(REPO_ROOT)) if CONFLICT_REVIEW_CHECKLIST.is_file() else None,
            },
            "true_conflict_v2_clinical_review_result": {
                "status": conflict_review_result.get("status"),
                "reviewer_type": conflict_review_result.get("reviewer_type"),
                "independent_human_clinical_signoff": conflict_review_result.get("independent_human_clinical_signoff"),
                "candidate_count": conflict_review_result.get("candidate_count"),
                "confirmed_true_conflict_count": conflict_review_result.get("confirmed_true_conflict_count"),
                "rejected_count": conflict_review_result.get("rejected_count"),
                "dispositions": conflict_review_result.get("dispositions"),
                "remaining_additional_groups_needed": conflict_review_result.get("remaining_additional_groups_needed"),
                "path": str(CONFLICT_REVIEW_RESULT.relative_to(REPO_ROOT)) if CONFLICT_REVIEW_RESULT.is_file() else None,
            },
            "new_true_conflict_v2_candidates": {
                "status": new_conflict_candidates.get("status"),
                "candidate_count": new_conflict_candidates.get("candidate_count"),
                "distinct_source_count": new_conflict_candidates.get("distinct_source_count"),
                "all_sources_exposure_clean": new_conflict_candidates.get("all_sources_exposure_clean"),
                "sources_outside_frozen_v8_corpus": new_conflict_candidates.get("sources_outside_frozen_v8_corpus"),
                "path": str(NEW_CONFLICT_CANDIDATES.relative_to(REPO_ROOT)) if NEW_CONFLICT_CANDIDATES.is_file() else None,
            },
            "new_true_conflict_v2_clinical_review_checklist": {
                "status": new_conflict_checklist.get("status"),
                "candidate_count": new_conflict_checklist.get("candidate_count"),
                "path": str(NEW_CONFLICT_CHECKLIST.relative_to(REPO_ROOT)) if NEW_CONFLICT_CHECKLIST.is_file() else None,
            },
            "new_true_conflict_v2_clinical_review_result": {
                "status": new_conflict_result.get("status"),
                "reviewer_type": new_conflict_result.get("reviewer_type"),
                "independent_human_clinical_signoff": new_conflict_result.get("independent_human_clinical_signoff"),
                "candidate_count": new_conflict_result.get("candidate_count"),
                "confirmed_true_conflict_count": new_conflict_result.get("confirmed_true_conflict_count"),
                "rejected_count": new_conflict_result.get("rejected_count"),
                "dispositions": new_conflict_result.get("dispositions"),
                "remaining_additional_groups_needed": new_conflict_result.get("remaining_additional_groups_needed"),
                "corpus_time_view_expansion_required_before_hidden_use": new_conflict_result.get("corpus_time_view_expansion_required_before_hidden_use"),
                "path": str(NEW_CONFLICT_RESULT.relative_to(REPO_ROOT)) if NEW_CONFLICT_RESULT.is_file() else None,
            },
        },
        "statistical_planning": {
            "confirmed_N": sizing.get("confirmed_N"),
            "signed_resource_limits": sizing.get("signed_resource_limits"),
            "scenario_grid_approved": sizing.get("scenario_grid_approved"),
            "interpretation_required_proposed_N_only": sizing.get("interpretation_required", {}).get("proposed_N_only"),
            "numerical_only_control_proposed_N_only": sizing.get("numerical_only_control", {}).get("proposed_N_only"),
            "scope": sizing.get("scope"),
        },
        "decision": {
            "status": status, "hidden_execution_allowed": False,
            "confirmed_N": sizing.get("confirmed_N"), "hidden_questions_authored": 0,
            "external_requests": 0,
            "new_model_assisted_confirmed_conflict_groups": new_conflict_result.get("confirmed_true_conflict_count", 0),
            "new_conflict_sources_outside_frozen_v8_corpus": len(new_conflict_candidates.get("sources_outside_frozen_v8_corpus", [])),
            "next_required_actions": [
                "incorporate the 4 new model-assisted-confirmed exposure-clean same-scope conflict groups (N1-N4; 8 distinct sources all outside the frozen v8 corpus) into a new corpus/time-view freeze, exposure lock and preregistration protocol, and obtain independent human clinical confirmation/signoff before hidden use",
                "complete clinical signoff and supplementary gold v2 re-freeze for 23-family/69-question candidate (VC-08/VC-09 gold review 6/6 passed)",
                "complete independent clinical/license signoff for v8 48 new PDFs (automated documentary pre-review complete: license/relevance signals extracted)",
                "author 60 hidden families x 3 variants (180 questions) via independent external custodian and submit for hidden_authoring_validate_v8 (currently 0/180), then independent review, gold freeze and text-key exposure lock",
                "obtain confirmed_N, signed_resource_limits and scenario_grid_approved under the v7/v8 interpretation rule",
                "freeze hidden roster/gold and preregistration record in a new protocol version before any hidden execution",
            ],
        },
        "provenance": {
            "v8_freeze_sha256": _sha(V8_FREEZE), "v8_manifest_sha256": _sha(V8_MANIFEST),
            "true_conflict_sha256": _sha(TRUE_CONFLICT), "supplementary_gold_sha256": _sha(SUPP_GOLD),
            "hidden_allocation_sha256": _sha(HIDDEN_ALLOCATION), "sizing_sha256": _sha(SIZING),
            "v7_freeze_sha256": _sha(V7_FREEZE),
            "roster_predeclaration_sha256": _sha(ROSTER_PREDECL) if ROSTER_PREDECL.is_file() else None,
            "candidate_frame_sha256": _sha(FRAME_PREDECL) if FRAME_PREDECL.is_file() else None,
            "conflict_reuse_resolution_sha256": _sha(CONFLICT_REUSE) if CONFLICT_REUSE.is_file() else None,
            "exposure_lock_sha256": _sha(EXPOSURE_LOCK) if EXPOSURE_LOCK.is_file() else None,
            "v8_pdf_pre_review_sha256": _sha(PDF_PRE_REVIEW) if PDF_PRE_REVIEW.is_file() else None,
            "gold_v2_candidate_sha256": _sha(GOLD_V2_CANDIDATE) if GOLD_V2_CANDIDATE.is_file() else None,
            "hidden_authoring_validation_sha256": _sha(AUTHORING_VALIDATION) if AUTHORING_VALIDATION.is_file() else None,
            "conflict_v2_screening_sha256": _sha(CONFLICT_V2_SCREENING) if CONFLICT_V2_SCREENING.is_file() else None,
            "conflict_v2_review_checklist_sha256": _sha(CONFLICT_REVIEW_CHECKLIST) if CONFLICT_REVIEW_CHECKLIST.is_file() else None,
            "conflict_v2_review_result_sha256": _sha(CONFLICT_REVIEW_RESULT) if CONFLICT_REVIEW_RESULT.is_file() else None,
            "new_conflict_v2_candidates_sha256": _sha(NEW_CONFLICT_CANDIDATES) if NEW_CONFLICT_CANDIDATES.is_file() else None,
            "new_conflict_v2_review_checklist_sha256": _sha(NEW_CONFLICT_CHECKLIST) if NEW_CONFLICT_CHECKLIST.is_file() else None,
            "new_conflict_v2_review_result_sha256": _sha(NEW_CONFLICT_RESULT) if NEW_CONFLICT_RESULT.is_file() else None,
        },
    }
    return result


def render_readme(r: dict[str, Any]) -> str:
    lines = [
        "# PACE-RAG v8 隐藏集 preregistration 预检",
        "",
        f"**状态：** `{r['status']}`。只读预检；不创建隐藏题、不推断 gold、不授权隐藏执行。",
        "",
        "## 就绪矩阵",
        "",
        "| 检查 | 结果 |",
        "|---|---|",
    ]
    for k, v in r["readiness"]["checks"].items():
        lines.append(f"| `{k}` | `{v}` |")
    lines += [
        "",
        "## 容量（v8 语料）",
        "",
        f"- 可用文档：{r['capacity']['available_ok_documents']}；免缺源需 {r['capacity']['required_distinct_files_missing_source_exempt']}，含双侧真冲突需 {r['capacity']['required_distinct_files_with_bilateral_conflicts']}；缺口 {r['capacity']['deficit_with_bilateral_conflicts']}",
        "",
        "## 真冲突",
        "",
        f"- 已登记 {r['true_conflicts']['recorded_groups']}/{r['true_conflicts']['required_groups']} 组，{r['true_conflicts']['bilateral_pairs']} 对双侧来源，{r['true_conflicts']['distinct_sources']} 篇独立来源",
        "",
        "## 补充开发进展",
        "",
        f"- 已冻结补充 gold：{r['supplementary_progress']['frozen_gold_families']} 族 / {r['supplementary_progress']['frozen_gold_questions']} 题（`gold_frozen={r['supplementary_progress']['gold_frozen']}`）",
        f"- 缺源族草稿：{r['supplementary_progress']['missing_source_family_ids']}；临床复核 `{r['supplementary_progress']['missing_source_clinical_review_status']}`；gold 复核 `{r['supplementary_progress']['missing_source_gold_review_status']}`（{r['supplementary_progress']['missing_source_gold_review_pass_count']}/{r['supplementary_progress']['missing_source_gold_review_question_count']}）；待 clinical signoff / gold v2 re-freeze",
        "",
        "## 隐藏配额",
        "",
        f"- 已分配 {r['hidden_allocation']['actual_assigned_families']}/{r['hidden_allocation']['planned_family_slots']} 族，已出题 {r['hidden_allocation']['actual_authored_questions']}，隐藏 gold 冻结 `{r['hidden_allocation']['gold_frozen']}`",
        f"- 16 层配额：`{r['hidden_allocation']['quota_strata']}`",
        "",
        "## 自动推进进展",
        "",
        f"- v8 48 篇新增 PDF 自动文档预审：`{r.get('automation_progress', {}).get('v8_new_pdf_automated_pre_review', {}).get('status')}`（许可/相关性信号已提取；独立临床与许可签核未完成）",
        f"- 补充 gold v2 候选：`{r.get('automation_progress', {}).get('supplementary_gold_v2_candidate', {}).get('status')}`",
        f"- 外部隐藏题编写校验：`{r.get('automation_progress', {}).get('external_hidden_authoring_validation', {}).get('status')}`",
        f"- 新真冲突候选筛查：`{r.get('automation_progress', {}).get('true_conflict_v2_candidate_screening', {}).get('status')}`",
        f"- 低置信真冲突临床复核清单：`{r.get('automation_progress', {}).get('true_conflict_v2_clinical_review_checklist', {}).get('status')}`",
        f"- 低置信候选复核结果：`{r.get('automation_progress', {}).get('true_conflict_v2_clinical_review_result', {}).get('status')}`（C1/C2 均 reject，confirmed=0；模型辅助证据复核，非独立人类临床签核）",
        f"- 4 组新真冲突候选：`{r.get('automation_progress', {}).get('new_true_conflict_v2_candidates', {}).get('status')}`；来源暴露洁净=`{r.get('automation_progress', {}).get('new_true_conflict_v2_candidates', {}).get('all_sources_exposure_clean')}`；8 篇来源在冻结 v8 外 `{r.get('decision', {}).get('new_conflict_sources_outside_frozen_v8_corpus')}` 篇",
        f"- 4 组新候选临床复核清单：`{r.get('automation_progress', {}).get('new_true_conflict_v2_clinical_review_checklist', {}).get('status')}`",
        f"- 4 组新候选复核结果：`{r.get('automation_progress', {}).get('new_true_conflict_v2_clinical_review_result', {}).get('status')}`（模型辅助证据复核确认 4/4；非独立人类临床签核；8 篇来源均在冻结 v8 外，需新语料/时间视图冻结与人类临床确认）",
        "",
        "## 阻塞",
        "",
    ]
    lines += [f"- {b}" for b in r["readiness"]["blockers"]]
    lines += ["", "## 下一步", ""]
    lines += [f"- {a}" for a in r["decision"]["next_required_actions"]]
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    result = build()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "preflight.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (args.out_dir / "README.md").write_text(render_readme(result), encoding="utf-8")
    (args.out_dir / "provenance.json").write_text(json.dumps(result["provenance"], ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "ready": result["readiness"]["ready_to_freeze_hidden_set_preregistration"], "blockers": len(result["readiness"]["blockers"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

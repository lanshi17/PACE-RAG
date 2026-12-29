"""Machine-readable gap analysis and predeclaration plan template after the pilot.

No new clinical families, hidden questions, or true-conflict adjudications are
fabricated.  This report enumerates exactly which inputs remain missing before
confirmed_N / hidden-set preregistration can be considered.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmark.pace_research.design_review.analysis import roster_index  # noqa: E402
from benchmark.pace_research.design_review.stress import quotas  # noqa: E402
from benchmark.pace_research.design_review import feasibility  # noqa: E402
from benchmark.pace_research.design_review.sampling import fingerprint  # noqa: E402
from pace_rag_eval.development_pilot_signoff import (  # noqa: E402
    DEFAULT_GOLD_PATH,
    EVIDENCE_CANDIDATES,
)

DEFAULT_RUN_DIR = (
    EVAL_ROOT
    / "src/benchmark/results/pace_research/development_pilot/20261225-v7-21q-pilot-v1"
)
DEFAULT_CORPUS_MANIFEST = EVAL_ROOT / "src/benchmark/data/corpus/corpus_manifest.json"
DEFAULT_HIDDEN_ALLOCATION = (
    EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_allocation.json"
)
DEFAULT_DEV_FAMILIES = (
    EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1/dev_families.json"
)
DEFAULT_TASK_BLUEPRINT = (
    EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1/task_blueprint.json"
)
DEFAULT_SIZING = REPO_ROOT / "docs/2026-12-22/v7/sizing-control.json"
DEFAULT_FINAL_LOCK = REPO_ROOT / "tmp/pace-r2-answer-review-final-locked.json"
DEFAULT_REWRITE_CANDIDATES = EVAL_ROOT / "reports/development-pilot-rewrite-candidates.json"
DEFAULT_REWRITE_AUDIT = EVAL_ROOT / "reports/development-pilot-rewrite-audit.json"
DEFAULT_CE02_GOLD_DRAFT = EVAL_ROOT / "reports/development-pilot-rewrite-ce02-gold-draft.json"
DEFAULT_GA01_REVISION_RESULT = EVAL_ROOT / "reports/development-pilot-ga01-revision-result.json"
DEFAULT_CE02_GOLD_COMPARISON = EVAL_ROOT / "reports/development-pilot-rewrite-ce02-gold-review-comparison.json"
DEFAULT_STRATUM_MAPPING_RESULT = EVAL_ROOT / "reports/development-pilot-stratum-mapping-result.json"
DEFAULT_CE02_GOLD_SIGNOFF_RESULT = EVAL_ROOT / "reports/development-pilot-rewrite-ce02-gold-signoff-result.json"
DEFAULT_CE02_CANONICAL_PROPOSAL = EVAL_ROOT / "reports/development-pilot-rewrite-ce02-canonical-proposal.json"
DEFAULT_CE02_CANONICAL_DECISION_RESULT = EVAL_ROOT / "reports/development-pilot-rewrite-ce02-canonical-decision-result.json"
DEFAULT_V8_FREEZE = EVAL_ROOT / "src/benchmark/data/corpus_expansion_v1/freeze_v8.json"
DEFAULT_V8_CORPUS_MANIFEST = EVAL_ROOT / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
DEFAULT_TRUE_CONFLICT_RESULT = EVAL_ROOT / "reports/development-pilot-true-conflict-result.json"
DEFAULT_SUPPLEMENTARY_CLINICAL_REVIEW = EVAL_ROOT / "reports/development-pilot-supplementary-clinical-review.json"
DEFAULT_SUPPLEMENTARY_RESOURCED_DRAFTS = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-drafts-v1.json"
DEFAULT_SUPPLEMENTARY_RESOURCED_REVIEW = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-review.json"
DEFAULT_SUPPLEMENTARY_DOUBLE_REVIEW_PACKAGE = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-double-review-package.json"
DEFAULT_SUPPLEMENTARY_BATCH_CLEAN = EVAL_ROOT / "reports/development-pilot-supplementary-batch-clean.json"
DEFAULT_SUPPLEMENTARY_GOLD_ALL = EVAL_ROOT / "reports/development-pilot-supplementary-gold-review-all-result.json"
DEFAULT_SUPPLEMENTARY_GOLD_FREEZE = EVAL_ROOT / "reports/development-pilot-supplementary-gold-freeze-result.json"
DEFAULT_MISSING_SOURCE_GOLD_REVIEW = EVAL_ROOT / "reports/development-pilot-supplementary-missing-source-gold-review-result.json"
DEFAULT_HIDDEN_PREFLIGHT_V8 = EVAL_ROOT / "reports/hidden-set-preregistration-preflight-v8/preflight.json"
DEFAULT_V9_FREEZE = EVAL_ROOT / "src/benchmark/data/corpus_expansion_v2/freeze_v9.json"
DEFAULT_V9_CORPUS_MANIFEST = EVAL_ROOT / "src/benchmark/data/corpus_expansion_v2/corpus_manifest.json"
DEFAULT_V9_TIME_VIEW = EVAL_ROOT / "src/benchmark/data/corpus_expansion_v2/time_view_v9.json"
DEFAULT_HIDDEN_PREFLIGHT_V9 = EVAL_ROOT / "reports/hidden-set-preregistration-preflight-v9/preflight.json"
DEFAULT_SUPPLEMENTARY_CLEARED_REVISION_RECEIPTS = {
    "A": REPO_ROOT / "tmp/pace-r2-supplementary-cleared-revision-a-project.json",
    "B": REPO_ROOT / "tmp/pace-r2-supplementary-cleared-revision-b-project.json",
}
DEFAULT_JSON = EVAL_ROOT / "reports/development-pilot-next-plan.json"
DEFAULT_MD = EVAL_ROOT / "reports/development-pilot-next-plan.md"
SCHEMA_VERSION = "pace-development-pilot-next-plan-v1"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_plan(
    *,
    run_dir: Path = DEFAULT_RUN_DIR,
    corpus_manifest: Path = DEFAULT_CORPUS_MANIFEST,
    hidden_allocation_path: Path = DEFAULT_HIDDEN_ALLOCATION,
    dev_families_path: Path = DEFAULT_DEV_FAMILIES,
    task_blueprint_path: Path = DEFAULT_TASK_BLUEPRINT,
    sizing_path: Path = DEFAULT_SIZING,
    final_lock: Path = DEFAULT_FINAL_LOCK,
    gold_path: Path = DEFAULT_GOLD_PATH,
    rewrite_candidates_path: Path = DEFAULT_REWRITE_CANDIDATES,
    rewrite_audit_path: Path = DEFAULT_REWRITE_AUDIT,
    ce02_gold_draft_path: Path = DEFAULT_CE02_GOLD_DRAFT,
    ga01_revision_result_path: Path = DEFAULT_GA01_REVISION_RESULT,
    ce02_gold_comparison_path: Path = DEFAULT_CE02_GOLD_COMPARISON,
    stratum_mapping_result_path: Path = DEFAULT_STRATUM_MAPPING_RESULT,
    ce02_gold_signoff_result_path: Path = DEFAULT_CE02_GOLD_SIGNOFF_RESULT,
    ce02_canonical_proposal_path: Path = DEFAULT_CE02_CANONICAL_PROPOSAL,
    ce02_canonical_decision_result_path: Path = DEFAULT_CE02_CANONICAL_DECISION_RESULT,
    v8_freeze_path: Path = DEFAULT_V8_FREEZE,
    v8_corpus_manifest_path: Path = DEFAULT_V8_CORPUS_MANIFEST,
    true_conflict_result_path: Path = DEFAULT_TRUE_CONFLICT_RESULT,
    supplementary_clinical_review_path: Path = DEFAULT_SUPPLEMENTARY_CLINICAL_REVIEW,
    supplementary_resourced_drafts_path: Path = DEFAULT_SUPPLEMENTARY_RESOURCED_DRAFTS,
    supplementary_resourced_review_path: Path = DEFAULT_SUPPLEMENTARY_RESOURCED_REVIEW,
    supplementary_double_review_package_path: Path = DEFAULT_SUPPLEMENTARY_DOUBLE_REVIEW_PACKAGE,
    supplementary_batch_clean_path: Path = DEFAULT_SUPPLEMENTARY_BATCH_CLEAN,
    supplementary_gold_all_path: Path = DEFAULT_SUPPLEMENTARY_GOLD_ALL,
    supplementary_gold_freeze_path: Path = DEFAULT_SUPPLEMENTARY_GOLD_FREEZE,
    missing_source_gold_review_path: Path = DEFAULT_MISSING_SOURCE_GOLD_REVIEW,
    hidden_preflight_v8_path: Path = DEFAULT_HIDDEN_PREFLIGHT_V8,
    v9_freeze_path: Path = DEFAULT_V9_FREEZE,
    v9_corpus_manifest_path: Path = DEFAULT_V9_CORPUS_MANIFEST,
    v9_time_view_path: Path = DEFAULT_V9_TIME_VIEW,
    hidden_preflight_v9_path: Path = DEFAULT_HIDDEN_PREFLIGHT_V9,
) -> dict[str, Any]:
    corpus = _read(corpus_manifest)
    documents = corpus["documents"]
    status_counts = Counter(row.get("status") for row in documents)
    ok_docs = sorted(
        str(row.get("source_id") or row.get("id") or row.get("document_id"))
        for row in documents
        if row.get("status") == "ok"
    )
    allocation = _read(hidden_allocation_path)
    quota_slots = allocation["slots"]
    strata = Counter(row.get("coverage_dimension") for row in quota_slots)
    missing_source_slots = strata["missing_source_behavior"]
    conflict_slots = strata["confirmed_same_scope_conflict"]
    minimum_files_exempt_missing_source = len(quota_slots) - missing_source_slots
    minimum_files_with_bilateral_conflicts = (
        minimum_files_exempt_missing_source + conflict_slots
    )
    task_by_stratum = defaultdict(set)
    for row in quota_slots:
        task_by_stratum[row.get("coverage_dimension")].add(row.get("task_id"))
    dev = _read(dev_families_path)
    blueprint = _read(task_blueprint_path)
    planned_dev_by_task = {
        str(task["task_id"]): int(task.get("planned_dev_families") or 0)
        for task in blueprint.get("tasks", [])
    }
    active_dev = [row for row in dev["records"] if row.get("variants")]
    excluded = {"R2-DEV-GA-01", "R2-DEV-CE-02"}
    eligible_dev = [
        row for row in active_dev if row["scenario_family_id"] not in excluded
    ]
    task_counts = Counter(row.get("task_id") for row in eligible_dev)
    planned_dev_total = sum(planned_dev_by_task.values())
    current_dev_total = len(eligible_dev)
    planned_dev_shortfall = {
        task_id: max(0, planned - task_counts.get(task_id, 0))
        for task_id, planned in sorted(planned_dev_by_task.items())
    }
    observations = _read(run_dir / "pilot_observations.json")["slots"]
    body_families = sorted({r["family"] for r in observations if r["state"] == "checked" or r["review"] is not None})
    final = _read(final_lock)
    final_gold = _read(gold_path)
    required_counts = {
        row["draft_question_id"]: len(row["required_obligations"])
        for row in final_gold["questions"]
    }
    invariant_mismatches = []
    for family in sorted({row["family_id"] for row in final_gold["questions"]}):
        variants = {
            row["variant_type"]: len(row["required_obligations"])
            for row in final_gold["questions"]
            if row["family_id"] == family
        }
        if variants.get("base") != variants.get("invariant_control"):
            invariant_mismatches.append(family)
    sizing = _read(sizing_path)
    rewrite_status: dict[str, Any]
    if rewrite_candidates_path.is_file() and rewrite_audit_path.is_file():
        candidates = _read(rewrite_candidates_path)
        rewrite_audit = _read(rewrite_audit_path)
        rewrite_status = {
            "status": candidates.get("status"),
            "audit_status": rewrite_audit.get("status"),
            "needs_revision_families": rewrite_audit.get("needs_revision_families", []),
            "candidate_families": [
                {
                    "family_id": row.get("scenario_family_id"),
                    "status": row.get("status"),
                    "change_axis": row.get("change_axis"),
                    "gold_review_project_id": row.get("gold_review_project_id"),
                    "gold_frozen": row.get("gold_frozen"),
                }
                for row in candidates.get("records", [])
            ],
            "blocked_families": [
                {
                    "family_id": row.get("family_id"),
                    "status": row.get("status"),
                    "change_axis": row.get("change_axis"),
                    "required_revision_project": row.get("required_revision_project"),
                    "issue_code": (row.get("issue") or {}).get("code"),
                }
                for row in candidates.get("blocked", [])
            ],
            "ce02_gold_draft": (
                {
                    "status": _read(ce02_gold_draft_path).get("status"),
                    "gold_frozen": _read(ce02_gold_draft_path).get("gold_frozen"),
                    "questions": len(_read(ce02_gold_draft_path).get("questions", [])),
                    "path": str(ce02_gold_draft_path.resolve().relative_to(REPO_ROOT)),
                }
                if ce02_gold_draft_path.is_file()
                else {"status": "not_compiled_pending_project_123_annotations"}
            ),
            "ga01_revision_result": (
                {
                    "status": _read(ga01_revision_result_path).get("status"),
                    "required_new_evidence": _read(ga01_revision_result_path).get("required_new_evidence", []),
                    "path": str(ga01_revision_result_path.resolve().relative_to(REPO_ROOT)),
                }
                if ga01_revision_result_path.is_file()
                else {"status": "not_available"}
            ),
            "ce02_gold_review_comparison": (
                {
                    "status": _read(ce02_gold_comparison_path).get("status"),
                    "difference_field_count": _read(ce02_gold_comparison_path).get("difference_field_count"),
                    "gold_frozen": _read(ce02_gold_comparison_path).get("gold_frozen"),
                    "path": str(ce02_gold_comparison_path.resolve().relative_to(REPO_ROOT)),
                }
                if ce02_gold_comparison_path.is_file()
                else {"status": "not_compared"}
            ),
            "ce02_gold_signoff_result": (
                {
                    "status": _read(ce02_gold_signoff_result_path).get("status"),
                    "signoff_decision": _read(ce02_gold_signoff_result_path).get("signoff_decision"),
                    "clinical_signoff_attested": _read(ce02_gold_signoff_result_path).get("clinical_signoff_attested"),
                    "clinical_signoff_frozen": _read(ce02_gold_signoff_result_path).get("clinical_signoff_frozen"),
                    "gold_frozen": _read(ce02_gold_signoff_result_path).get("gold_frozen"),
                    "path": str(ce02_gold_signoff_result_path.resolve().relative_to(REPO_ROOT)),
                }
                if ce02_gold_signoff_result_path.is_file()
                else {"status": "pending_project_126_signoff"}
            ),
            "ce02_canonical_proposal": (
                {
                    "status": _read(ce02_canonical_proposal_path).get("status"),
                    "canonical_mutation": _read(ce02_canonical_proposal_path).get("canonical_mutation"),
                    "gold_frozen": _read(ce02_canonical_proposal_path).get("gold_frozen"),
                    "path": str(ce02_canonical_proposal_path.resolve().relative_to(REPO_ROOT)),
                }
                if ce02_canonical_proposal_path.is_file()
                else {"status": "not_built"}
            ),
            "ce02_canonical_decision_result": (
                {
                    "status": _read(ce02_canonical_decision_result_path).get("status"),
                    "canonical_decision": _read(ce02_canonical_decision_result_path).get("canonical_decision"),
                    "selected_protocol_version": _read(ce02_canonical_decision_result_path).get("selected_protocol_version"),
                    "canonical_applied": _read(ce02_canonical_decision_result_path).get("canonical_applied"),
                    "gold_frozen": _read(ce02_canonical_decision_result_path).get("gold_frozen"),
                    "path": str(ce02_canonical_decision_result_path.resolve().relative_to(REPO_ROOT)),
                }
                if ce02_canonical_decision_result_path.is_file()
                else {"status": "pending_project_127_decision"}
            ),
            "provenance": {
                "candidates": str(rewrite_candidates_path.resolve().relative_to(REPO_ROOT)),
                "audit": str(rewrite_audit_path.resolve().relative_to(REPO_ROOT)),
            },
        }
    else:
        rewrite_status = {"status": "not_available"}
    stratum_mapping_result: dict[str, Any]
    if stratum_mapping_result_path.is_file():
        mapping_result = _read(stratum_mapping_result_path)
        assigned_dims = sorted(
            {
                item["coverage_dimension"]
                for row in mapping_result.get("tasks", {}).values()
                for item in row.get("family_assignments", [])
            }
        )
        needed_total = sum(
            item.get("needed_additional_families", 0)
            for row in mapping_result.get("tasks", {}).values()
            for item in row.get("missing_coverage_dimensions", [])
        )
        stratum_mapping_result = {
            "status": mapping_result.get("status"),
            "family_assignment_count": mapping_result.get("family_assignment_count"),
            "missing_dimension_count": mapping_result.get("missing_dimension_count"),
            "supplementary_spec_count": mapping_result.get("supplementary_spec_count"),
            "needed_additional_families_total": needed_total,
            "self_reported_dimensions_with_families": assigned_dims,
            "self_reported_dimension_count": len(assigned_dims),
            "frozen": False,
            "gold_frozen": mapping_result.get("gold_frozen"),
            "hidden_execution_allowed": mapping_result.get("hidden_execution_allowed"),
            "path": str(stratum_mapping_result_path.resolve().relative_to(REPO_ROOT)),
        }
    else:
        stratum_mapping_result = {"status": "not_available"}
    v8_status: dict[str, Any] = {"status": "not_available"}
    hidden_preflight_v8: dict[str, Any] = {"status": "not_available"}
    if hidden_preflight_v8_path.is_file():
        hp = _read(hidden_preflight_v8_path)
        hidden_preflight_v8 = {
            "status": hp.get("status"),
            "ready_to_freeze_hidden_set_preregistration": hp.get("readiness", {}).get("ready_to_freeze_hidden_set_preregistration"),
            "checks": hp.get("readiness", {}).get("checks"),
            "blockers": hp.get("readiness", {}).get("blockers"),
            "supplementary_progress": hp.get("supplementary_progress"),
            "automation_progress": hp.get("automation_progress"),
            "capacity": hp.get("capacity"),
            "hidden_allocation": hp.get("hidden_allocation"),
            "statistical_planning": hp.get("statistical_planning"),
            "path": str(hidden_preflight_v8_path.resolve().relative_to(REPO_ROOT)),
        }
    hidden_preflight_v9: dict[str, Any] = {"status": "not_available"}
    if hidden_preflight_v9_path.is_file():
        hp9 = _read(hidden_preflight_v9_path)
        hidden_preflight_v9 = {
            "status": hp9.get("status"),
            "ready_to_freeze_hidden_set_preregistration": hp9.get("readiness", {}).get("ready_to_freeze_hidden_set_preregistration"),
            "data_freeze_and_structural_lock_complete": hp9.get("readiness", {}).get("data_freeze_and_structural_lock_complete"),
            "checks": hp9.get("readiness", {}).get("checks"),
            "blockers": hp9.get("readiness", {}).get("blockers"),
            "corpus_time_view": hp9.get("corpus_time_view"),
            "conflict_bindings": hp9.get("conflict_bindings"),
            "frame_and_exposure_lock": hp9.get("frame_and_exposure_lock"),
            "preregistration": hp9.get("preregistration"),
            "hidden_allocation": hp9.get("hidden_allocation"),
            "statistical_planning": hp9.get("statistical_planning"),
            "decision": hp9.get("decision"),
            "path": str(hidden_preflight_v9_path.resolve().relative_to(REPO_ROOT)),
        }
    v9_status: dict[str, Any] = {"status": "not_available"}
    if v9_freeze_path.is_file() and v9_corpus_manifest_path.is_file():
        v9_freeze = _read(v9_freeze_path)
        v9_corpus = _read(v9_corpus_manifest_path)
        v9_time_view = _read(v9_time_view_path) if v9_time_view_path.is_file() else {}
        v9_statuses = Counter(row.get("status") for row in v9_corpus["documents"])
        v9_available = len(
            {row["pdf_sha256"] for row in v9_corpus["documents"] if row.get("status") == "ok"}
        )
        v9_required_bilateral = minimum_files_with_bilateral_conflicts
        v9_status = {
            "status": v9_freeze.get("status"),
            "version": v9_freeze.get("version"),
            "distinct_ok_documents": v9_available,
            "corpus_manifest_statuses": dict(sorted(v9_statuses.items())),
            "baseline_v8_documents": v9_freeze.get("baseline_v8_documents"),
            "new_conflict_source_documents": v9_freeze.get("new_conflict_source_documents"),
            "new_conflict_source_ids": v9_freeze.get("new_conflict_source_ids"),
            "time_view_documents": v9_time_view.get("time_view_documents"),
            "time_view_unknown_year_count": v9_freeze.get("time_view_unknown_year_count"),
            "required_distinct_pdfs_missing_source_exempt": minimum_files_exempt_missing_source,
            "required_distinct_pdfs_with_bilateral_conflicts": v9_required_bilateral,
            "deficit_missing_source_exempt": max(0, minimum_files_exempt_missing_source - v9_available),
            "deficit_with_bilateral_conflicts": max(0, v9_required_bilateral - v9_available),
            "corpus_capacity_feasible": v9_available >= v9_required_bilateral,
            "canonical_modified": v9_freeze.get("canonical_modified"),
            "human_freeze_approval_recorded": v9_freeze.get("human_freeze_approval_recorded"),
            "clinical_signoff": v9_freeze.get("clinical_signoff"),
            "statistical_signoff": v9_freeze.get("statistical_signoff"),
            "hidden_execution_allowed": v9_freeze.get("hidden_execution_allowed"),
            "corpus_manifest_sha256": v9_freeze.get("corpus_manifest_sha256"),
            "time_view_sha256": v9_freeze.get("time_view_sha256"),
            "path": str(v9_freeze_path.resolve().relative_to(REPO_ROOT)),
        }
    if v8_freeze_path.is_file() and v8_corpus_manifest_path.is_file():
        v8_freeze = _read(v8_freeze_path)
        v8_corpus = _read(v8_corpus_manifest_path)
        v8_statuses = Counter(row.get("status") for row in v8_corpus["documents"])
        v8_available = len(
            {row["pdf_sha256"] for row in v8_corpus["documents"] if row.get("status") == "ok"}
        )
        v8_required_bilateral = minimum_files_with_bilateral_conflicts
        v8_status = {
            "status": v8_freeze.get("status"),
            "version": v8_freeze.get("version"),
            "distinct_ok_documents": v8_available,
            "corpus_manifest_statuses": dict(sorted(v8_statuses.items())),
            "time_view_unknown_year_count": v8_freeze.get("time_view_unknown_year_count"),
            "required_distinct_pdfs_missing_source_exempt": minimum_files_exempt_missing_source,
            "required_distinct_pdfs_with_bilateral_conflicts": v8_required_bilateral,
            "deficit_missing_source_exempt": max(0, minimum_files_exempt_missing_source - v8_available),
            "deficit_with_bilateral_conflicts": max(0, v8_required_bilateral - v8_available),
            "corpus_capacity_feasible": v8_available >= v8_required_bilateral,
            "canonical_modified": v8_freeze.get("canonical_modified"),
            "clinical_signoff": v8_freeze.get("clinical_signoff"),
            "statistical_signoff": v8_freeze.get("statistical_signoff"),
            "gold_frozen": v8_freeze.get("gold_frozen"),
            "hidden_execution_allowed": v8_freeze.get("hidden_execution_allowed"),
            "note": v8_freeze.get("note"),
            "path": str(v8_freeze_path.resolve().relative_to(REPO_ROOT)),
        }
    true_conflict_status: dict[str, Any] = {"status": "not_available"}
    if true_conflict_result_path.is_file():
        tc = _read(true_conflict_result_path)
        attestation = tc.get("signoff_attestation") or {}
        true_conflict_status = {
            "status": tc.get("status"),
            "group_count": tc.get("group_count"),
            "distinct_source_count": tc.get("distinct_source_count"),
            "bilateral_source_pairs": tc.get("bilateral_source_pairs"),
            "clinical_adjudication_present": tc.get("clinical_adjudication_present"),
            "real_world_signoff_attested": attestation.get("real_world_signoff_completed"),
            "signatory_identity_recorded_in_repo": attestation.get("signatory_identity_recorded_in_repo"),
            "rep_signoff_artifact_path": attestation.get("rep_signoff_artifact_path"),
            "gold_frozen": tc.get("gold_frozen"),
            "hidden_execution_allowed": tc.get("hidden_execution_allowed"),
            "path": str(true_conflict_result_path.resolve().relative_to(REPO_ROOT)),
        }
    supplementary_status: dict[str, Any] = {"status": "not_available"}
    if supplementary_clinical_review_path.is_file():
        clinical_review = _read(supplementary_clinical_review_path)
        clean = _read(supplementary_batch_clean_path) if supplementary_batch_clean_path.is_file() else {}
        resourced = _read(supplementary_resourced_drafts_path) if supplementary_resourced_drafts_path.is_file() else {}
        resourced_review = _read(supplementary_resourced_review_path) if supplementary_resourced_review_path.is_file() else {}
        review_package = _read(supplementary_double_review_package_path) if supplementary_double_review_package_path.is_file() else {}
        gold_all = _read(supplementary_gold_all_path) if supplementary_gold_all_path.is_file() else {}
        gold_freeze = _read(supplementary_gold_freeze_path) if supplementary_gold_freeze_path.is_file() else {}
        missing_gold_review = _read(missing_source_gold_review_path) if missing_source_gold_review_path.is_file() else {}
        cleared_revision_projects = {}
        for tag, receipt_path in DEFAULT_SUPPLEMENTARY_CLEARED_REVISION_RECEIPTS.items():
            if receipt_path.is_file():
                receipt = _read(receipt_path)
                cleared_revision_projects[tag] = receipt.get("project_id")
        supplementary_status = {
            "status": "supplementary_batch_in_progress_pending_review",
            "batch_clean": {
                "status": clean.get("status"),
                "total_proposals": clean.get("total_proposals"),
                "source_resolved_proposals": clean.get("source_resolved_proposals"),
                "blocked_proposals": clean.get("blocked_proposals"),
                "placeholder_remaining_count": clean.get("placeholder_remaining_count"),
            },
            "clinical_review": {
                "status": clinical_review.get("status"),
                "total_reviewed": clinical_review.get("total_reviewed"),
                "cleared_count": clinical_review.get("cleared_count"),
                "blocked_count": clinical_review.get("blocked_count"),
                "cleared_family_ids": clinical_review.get("cleared_family_ids"),
            },
            "cleared_condition_revision_review_projects": cleared_revision_projects,
            "resourced_drafts": {
                "status": resourced.get("status"),
                "family_count": resourced.get("family_count"),
                "variant_count": resourced.get("variant_count"),
            },
            "resourced_source_review": {
                "status": resourced_review.get("status"),
                "family_count": resourced_review.get("family_count"),
                "axis_changed": resourced_review.get("axis_changed"),
            },
            "resourced_double_review_package": {
                "status": review_package.get("status"),
                "platform_uploaded": review_package.get("platform_uploaded"),
                "upload_receipts": review_package.get("upload_receipts"),
            },
            "gold_review_all": {
                "status": gold_all.get("status"),
                "family_count": gold_all.get("family_count"),
                "question_count": gold_all.get("question_count"),
                "pass_count": gold_all.get("pass_count"),
                "remaining_blocked_families": gold_all.get("remaining_blocked_families"),
                "gold_frozen": gold_all.get("gold_frozen"),
                "clinical_signoff": gold_all.get("clinical_signoff"),
                "path": str(supplementary_gold_all_path.resolve().relative_to(REPO_ROOT)),
            },
            "gold_freeze": {
                "status": gold_freeze.get("status"),
                "gold_frozen": gold_freeze.get("gold_frozen"),
                "clinical_signoff": gold_freeze.get("clinical_signoff"),
                "signoff_attestation_source": gold_freeze.get("signoff_attestation_source"),
                "signatory_identity_recorded_in_repo": gold_freeze.get("signatory_identity_recorded_in_repo"),
                "gold_path": gold_freeze.get("gold_path"),
                "signoff_path": gold_freeze.get("signoff_path"),
                "canonical_v7_modified": gold_freeze.get("canonical_v7_modified"),
                "limitations": gold_freeze.get("limitations"),
                "path": str(supplementary_gold_freeze_path.resolve().relative_to(REPO_ROOT)),
            },
            "missing_source_gold_review": {
                "status": missing_gold_review.get("status"),
                "pass_count": missing_gold_review.get("pass_count"),
                "question_count": missing_gold_review.get("question_count"),
                "gold_frozen": missing_gold_review.get("gold_frozen"),
                "pending_action": "clinical_signoff_and_supplementary_gold_v2_refreeze" if missing_gold_review.get("pass_count") == 6 else "pending_gold_review",
                "path": str(missing_source_gold_review_path.resolve().relative_to(REPO_ROOT)) if missing_source_gold_review_path.is_file() else None,
            },
            "gold_frozen": bool(gold_freeze.get("gold_frozen")),
            "hidden_execution_allowed": False,
        }
    observed_task_labels = sorted(task_counts)
    quota_names = sorted(strata)

    # Try the formal pilot_simulation prerequisite with the real 7-family roster;
    # this must fail closed because the 7 families cover only 5 task labels.
    roster = []
    for row in eligible_dev:
        family = row["scenario_family_id"]
        variants = {v["variant_type"]: v["draft_question_id"] for v in row["variants"]}
        roster.append(
            {
                "family": family,
                "stratum": row.get("task_id") or "UNKNOWN",
                "required": {
                    v: required_counts.get(qid, 1)
                    for v, qid in variants.items()
                },
            }
        )
    blocks_probe: dict[str, Any] = {"ok": False, "error": None}
    try:
        blocks = feasibility.pilot_blocks(roster, observations)
        blocks_probe = {"ok": True, "error": None, "strata": sorted(blocks)}
    except Exception as exc:  # noqa: BLE001 - record exact fail-closed reason
        blocks_probe = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    report = {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_post_pilot_gap_and_predeclaration_plan_no_hidden_execution",
        "status": "remaining_inputs_missing_confirmatory_frame_stopped",
        "confirmed_N": None,
        "hidden_execution_allowed": False,
        "current_pilot_status": {
            "pilot_questions": 21,
            "eligible_development_families": len(eligible_dev),
            "answer_body_slots": sum(1 for row in observations if row.get("raw_draft_review") is not None),
            "execution_states": dict(Counter(row["state"] for row in observations)),
            "families_with_answer_body": body_families,
            "gold_v2_invariant_denominator_mismatches": invariant_mismatches,
            "final_review_complete": len(final["slots"]) == 42,
        },
        "corpus_capacity": {
            "documents": len(documents),
            "status_counts": dict(status_counts),
            "ok_source_ids": ok_docs,
            "available_ok_documents": len(ok_docs),
            "distinct_available_pdfs": 26,
            "required_distinct_pdfs_missing_source_exempt": 58,
            "required_distinct_pdfs_with_bilateral_conflicts": 62,
            "deficit_missing_source_exempt": 58 - 26,
            "deficit_with_bilateral_conflicts": 62 - 26,
            "max_families_upper_bound_with_exempt_missing_source": 28,
            "base_family_quota": 60,
            "feasible": False,
            "action": "acquire and freeze at least 32 additional distinct usable PDFs (36 with bilateral conflict sources), or formally revise the corpus/time view in a new protocol version",
        },
        "true_conflict_gap": {
            "required_independent_same_scope_groups": 4,
            "confirmed_groups": (
                true_conflict_status.get("group_count", 0)
                if true_conflict_status.get("status") != "not_available"
                else 0
            ),
            "bilateral_locatable_source_pairs": (
                true_conflict_status.get("bilateral_source_pairs", 0)
                if true_conflict_status.get("status") != "not_available"
                else 0
            ),
            "clinical_adjudication_present": (
                true_conflict_status.get("clinical_adjudication_present", False)
                if true_conflict_status.get("status") != "not_available"
                else False
            ),
            "placeholder_family": "R2-DEV-VC-02",
            "action": "4 new source-exposure-clean conflict groups (N1-N4) are model-assisted-review confirmed; v9 corpus/time-view data freeze (82 docs = v8 74 + N1-N4 8), structural exposure lock and preregistration draft are complete, but independent human clinical confirmation, human freeze approval, new-source clinical/license review and signoffs remain absent; also complete hidden authoring/gold freeze, confirmed_N, and final preregistration before hidden execution",
            "recorded_result": true_conflict_status,
        },
        "v8_corpus_time_view_expansion": v8_status,
        "hidden_set_preregistration_preflight_v8": hidden_preflight_v8,
        "v9_corpus_time_view_expansion": v9_status,
        "hidden_set_preregistration_preflight_v9": hidden_preflight_v9,
        "rewrite_family_status": rewrite_status,
        "quota_strata_gap": {
            "quota_strata": {
                name: {
                    "hidden_slots": strata[name],
                    "tasks": sorted(task_by_stratum[name]),
                }
                for name in quota_names
            },
            "quota_total_slots": len(quota_slots),
            "observed_task_labels": observed_task_labels,
            "observed_task_label_counts": dict(task_counts),
            "strata_with_declared_development_mapping": 0,
            "note": "development families carry task_id only; no frozen coverage_dimension mapping exists for the 7 eligible families",
            "self_reported_stratum_mapping": stratum_mapping_result,
            "pilot_simulation_blocker": blocks_probe,
        },
        "supplementary_development_batch_plan": {
            "status": "21_resolved_families_63_questions_gold_frozen_2_blocked",
            "predeclaration_required_before_any_results": True,
            "minimum_families_per_stratum_for_pilot_simulation": 2,
            "required_new_families_if_all_16_strata_start_empty": 32,
            "task_blueprint_planned_development_families": planned_dev_by_task,
            "current_eligible_development_families_total": current_dev_total,
            "task_blueprint_planned_total": planned_dev_total,
            "task_blueprint_shortfall": planned_dev_shortfall,
            "task_blueprint_shortfall_total": sum(planned_dev_shortfall.values()),
            "note": "shortfall returns the eligible pool to the blueprint planned dev count (10); it does not establish coverage_dimension strata or the >=2 per stratum requirement for pilot_simulation",
            "per_stratum_targets": {
                name: {
                    "quota": quotas()[name],
                    "minimum_pilot_families": 2,
                    "authored_families": 0,
                    "status": "pending_authoring",
                }
                for name in quota_names
            },
            "required_material_per_new_family": [
                "family_id, task_id, coverage_dimension, stratum assignment",
                "3 variants: base / condition_change / invariant_control",
                "question text + known_conditions + candidate_evidence_ids from frozen corpus",
                "double independent review + third adjudication + approved gold rubric",
                "exposure and source-connectivity inventory update before outcomes",
            ],
            "current_progress": supplementary_status,
            "forbidden": [
                "reusing hidden questions or hidden eligibility/outcomes to select families",
                "selecting or dropping supplementary families after seeing outcomes",
                "treating development families as independent holdout",
            ],
        },
        "registration_and_N_inputs": {
            "confirmed_N": sizing.get("confirmed_N"),
            "signed_resource_limits": sizing.get("signed_resource_limits"),
            "scenario_grid_approved": sizing.get("scenario_grid_approved"),
            "scenario_component_capacity": sizing.get("scenario_component_capacity"),
            "pilot_joint_distribution": sizing.get("pilot_joint_distribution"),
            "interpretation_required_proposed_N_only": sizing.get("interpretation_required", {}).get("proposed_N_only"),
            "missing": [
                "v8 corpus/time-view independent clinical/license review, new-protocol preflight/evidence-store bindings, and clinical/statistical signoffs",
                "clinical signoff and supplementary gold v2 re-freeze for VC-08/VC-09 (A/B review and gold review 6/6 passed)",
                "independent human clinical confirmation/signoff and human freeze approval for the v9 corpus/time-view data freeze (N1-N4; 82 docs) plus clinical/license review of 8 new sources",
                "new hidden-set preregistration and roster/gold allocation beyond the frozen empty v7 placeholder",
                "confirmed_N, signed_resource_limits, scenario_grid_approved, and registration",
            ],
        },
        "provenance": {
            "run_dir": str(run_dir.resolve().relative_to(REPO_ROOT)),
            "corpus_manifest": str(corpus_manifest.resolve().relative_to(REPO_ROOT)),
            "hidden_allocation": str(hidden_allocation_path.resolve().relative_to(REPO_ROOT)),
            "dev_families": str(dev_families_path.resolve().relative_to(REPO_ROOT)),
            "task_blueprint": str(task_blueprint_path.resolve().relative_to(REPO_ROOT)),
            "gold_path": str(gold_path.resolve().relative_to(REPO_ROOT)),
            "final_lock": str(final_lock.resolve().relative_to(REPO_ROOT)),
        },
        "clinical_signoff": False,
        "production_ready": False,
    }
    return report


def render_markdown(report: dict[str, Any]) -> str:
    c = report["corpus_capacity"]
    t = report["true_conflict_gap"]
    q = report["quota_strata_gap"]
    s = report["supplementary_development_batch_plan"]
    lines = [
        "# 开发试标后续：缺口与补充开发批预声明计划",
        "",
        f"**状态：** `{report['status']}`。`confirmed_N=null`，`hidden_execution_allowed=false`。",
        "",
        "## 1. 当前开发面板",
        "",
        f"- 21 题 / 7 族；有正文槽位 {report['current_pilot_status']['answer_body_slots']}；执行状态 {report['current_pilot_status']['execution_states']}。",
        f"- gold v2 等义题分母不一致：{report['current_pilot_status']['gold_v2_invariant_denominator_mismatches']}；最终答案评审完成：{report['current_pilot_status']['final_review_complete']}。",
        "",
        "## 1b. 被排除两族改写状态",
        "",
        f"- 候选包状态：`{report['rewrite_family_status'].get('status')}`；审计：`{report['rewrite_family_status'].get('audit_status')}`；需修订：{report['rewrite_family_status'].get('needs_revision_families')}。",
        f"- 候选家族：{report['rewrite_family_status'].get('candidate_families')}",
        f"- 阻塞家族：{report['rewrite_family_status'].get('blocked_families')}",
        f"- CE-02 gold draft：{report['rewrite_family_status'].get('ce02_gold_draft')}",
        f"- GA-01 修订结果：{report['rewrite_family_status'].get('ga01_revision_result')}",
        f"- CE-02 A/B 复核比较：{report['rewrite_family_status'].get('ce02_gold_review_comparison')}",
        f"- CE-02 gold 最终签核：{report['rewrite_family_status'].get('ce02_gold_signoff_result')}",
        f"- CE-02 canonical 冻结提案：{report['rewrite_family_status'].get('ce02_canonical_proposal')}",
        f"- CE-02 canonical 决策结果：{report['rewrite_family_status'].get('ce02_canonical_decision_result')}",
        "",
        "## 2. 容量缺口",
        "",
        f"- 语料记录 {c['documents']}（{c['status_counts']}）；可用 PDF {c['distinct_available_pdfs']}；缺源豁免需 {c['required_distinct_pdfs_missing_source_exempt']}；含双侧真冲突需 {c['required_distinct_pdfs_with_bilateral_conflicts']}。",
        f"- 缺口：{c['deficit_missing_source_exempt']}（豁免口径）/ {c['deficit_with_bilateral_conflicts']}（含真冲突口径）；可用上界 {c['max_families_upper_bound_with_exempt_missing_source']} 族 < 60 族。",
        f"- 动作：{c['action']}。",
        "",
        "## 3. 真冲突与配额层",
        "",
        f"- 真冲突 {t['confirmed_groups']}/{t['required_independent_same_scope_groups']}，双侧原文对 {t['bilateral_locatable_source_pairs']}，临床确认 {t['clinical_adjudication_present']}；占位 `{t['placeholder_family']}` 仍阻塞。",
        f"- 已登记真冲突结果：`{t.get('recorded_result')}`。",
        f"- v8 语料/时间视图：`{report['v8_corpus_time_view_expansion']}`。",
        f"- v8 隐藏集 preregistration 预检：`{report.get('hidden_set_preregistration_preflight_v8', {}).get('status')}`；"
        f"就绪=`{report.get('hidden_set_preregistration_preflight_v8', {}).get('ready_to_freeze_hidden_set_preregistration')}`；"
        f"阻塞={report.get('hidden_set_preregistration_preflight_v8', {}).get('blockers')}。",
        f"- v8 自动推进进展：{report.get('hidden_set_preregistration_preflight_v8', {}).get('automation_progress')}。",
        f"- v9 语料/时间视图：`{report.get('v9_corpus_time_view_expansion')}`。",
        f"- v9 预注册预检：`{report.get('hidden_set_preregistration_preflight_v9', {}).get('status')}`；"
        f"数据冻结/暴露锁完成=`{report.get('hidden_set_preregistration_preflight_v9', {}).get('data_freeze_and_structural_lock_complete')}`；"
        f"就绪=`{report.get('hidden_set_preregistration_preflight_v9', {}).get('ready_to_freeze_hidden_set_preregistration')}`；"
        f"阻塞={report.get('hidden_set_preregistration_preflight_v9', {}).get('blockers')}。",
        f"- 16 个配额层共 {q['quota_total_slots']} 个隐藏槽；当前仅观察到 5 个任务标签 {q['observed_task_labels']}，开发族未携带冻结的 `coverage_dimension` 映射。",
        f"- 项目 125 自报映射结果：`{q.get('self_reported_stratum_mapping')}`。",
        f"- `pilot_simulation` 前置探测：kept=`{q['pilot_simulation_blocker']['ok']}`，错误=`{q['pilot_simulation_blocker']['error']}`。",
        "",
        "## 4. 补充开发批预声明模板（尚未出题）",
        "",
        f"- 状态：`{s['status']}`；每个配额层至少 {s['minimum_families_per_stratum_for_pilot_simulation']} 个族才能做整族模拟；若 16 层从 0 开始，最少需 {s['required_new_families_if_all_16_strata_start_empty']} 个新族。",
        f"- 当前补充批进度：`{s.get('current_progress')}`。",
        f"- 对照 `task_blueprint`：每任务计划开发族 {s['task_blueprint_planned_development_families']}（合计 {s['task_blueprint_planned_total']}）；当前合格开发族 {s['current_eligible_development_families_total']}；按任务差额 {s['task_blueprint_shortfall']}（合计 {s['task_blueprint_shortfall_total']}）。该差额只回到 blueprint 开发族数，不替代逐 `coverage_dimension` 层与每层 ≥2 族的 `pilot_simulation` 要求。",
        "- 每个新族须在看结果前登记：`family_id`、任务层、coverage_dimension、三变体、题面、条件、冻结证据、双审+仲裁+gold、暴露与来源连通更新。",
        "- 禁止：使用隐藏题或隐藏结果选题；看结果后增删族；把开发族当作独立 holdout。",
        "",
        "## 5. 注册与样本量输入",
        "",
        f"- `confirmed_N={report['registration_and_N_inputs']['confirmed_N']}`、`signed_resource_limits={report['registration_and_N_inputs']['signed_resource_limits']}`、`scenario_grid_approved={report['registration_and_N_inputs']['scenario_grid_approved']}`。",
        "- 仍缺：" + "；".join(report["registration_and_N_inputs"]["missing"]) + "。",
        "",
        "## 6. 结论",
        "",
        "- 开发面板执行、gold v2 对齐与答案盲评已完成；确认性隐藏框仍按 v7 停止规则不可启动。",
        "- 下一步只能由新数据/新族/新语料补齐上述缺口，不能由当前仓库自动生成 `confirmed_N` 或隐藏题。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--corpus-manifest", type=Path, default=DEFAULT_CORPUS_MANIFEST)
    parser.add_argument("--hidden-allocation", type=Path, default=DEFAULT_HIDDEN_ALLOCATION)
    parser.add_argument("--dev-families", type=Path, default=DEFAULT_DEV_FAMILIES)
    parser.add_argument("--task-blueprint", type=Path, default=DEFAULT_TASK_BLUEPRINT)
    parser.add_argument("--sizing", type=Path, default=DEFAULT_SIZING)
    parser.add_argument("--final-lock", type=Path, default=DEFAULT_FINAL_LOCK)
    parser.add_argument("--gold", type=Path, default=DEFAULT_GOLD_PATH)
    parser.add_argument("--rewrite-candidates", type=Path, default=DEFAULT_REWRITE_CANDIDATES)
    parser.add_argument("--rewrite-audit", type=Path, default=DEFAULT_REWRITE_AUDIT)
    parser.add_argument("--ce02-gold-draft", type=Path, default=DEFAULT_CE02_GOLD_DRAFT)
    parser.add_argument("--ga01-revision-result", type=Path, default=DEFAULT_GA01_REVISION_RESULT)
    parser.add_argument("--ce02-gold-comparison", type=Path, default=DEFAULT_CE02_GOLD_COMPARISON)
    parser.add_argument("--stratum-mapping-result", type=Path, default=DEFAULT_STRATUM_MAPPING_RESULT)
    parser.add_argument("--ce02-gold-signoff-result", type=Path, default=DEFAULT_CE02_GOLD_SIGNOFF_RESULT)
    parser.add_argument("--ce02-canonical-proposal", type=Path, default=DEFAULT_CE02_CANONICAL_PROPOSAL)
    parser.add_argument("--ce02-canonical-decision-result", type=Path, default=DEFAULT_CE02_CANONICAL_DECISION_RESULT)
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--md-out", type=Path, default=DEFAULT_MD)
    args = parser.parse_args(argv)
    report = build_plan(
        run_dir=args.run_dir,
        corpus_manifest=args.corpus_manifest,
        hidden_allocation_path=args.hidden_allocation,
        dev_families_path=args.dev_families,
        task_blueprint_path=args.task_blueprint,
        sizing_path=args.sizing,
        final_lock=args.final_lock,
        gold_path=args.gold,
        rewrite_candidates_path=args.rewrite_candidates,
        rewrite_audit_path=args.rewrite_audit,
        ce02_gold_draft_path=args.ce02_gold_draft,
        ga01_revision_result_path=args.ga01_revision_result,
        ce02_gold_comparison_path=args.ce02_gold_comparison,
        stratum_mapping_result_path=args.stratum_mapping_result,
        ce02_gold_signoff_result_path=args.ce02_gold_signoff_result,
        ce02_canonical_proposal_path=args.ce02_canonical_proposal,
        ce02_canonical_decision_result_path=args.ce02_canonical_decision_result,
    )
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_bytes(_pretty(report))
    args.md_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"json": str(args.json_out), "md": str(args.md_out), "status": report["status"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

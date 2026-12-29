"""Verify the public v5 proposal and its offline bindings without contacting a platform."""

from __future__ import annotations

import argparse
from pathlib import Path
import json

from benchmark.pace_research.design_followup import readers, verify_v4
from benchmark.pace_research.design_review.audit import REPO, digest, read, require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_validation import (
    census,
    custody,
    dependence,
    expert_records,
    index_effects,
    isolation,
    mechanism,
    prospective_schedule,
    retrieval,
    scoring_controls,
    source_review,
    time_audit,
)

DOCS = REPO / "docs/2026-12-21"
MATERIALS = DOCS / "v5"
DRAFT = DOCS / "pace-confirmatory-protocol-v5.draft.json"
PRIVATE_LOCK_SHA256 = "37c619589927cbaabda33184b5bc8fcc45c481c8e122cf2cde22f2a1dd543281"
PROJECT60_OBSERVED_AT = "2026-12-21T08:03:40Z"

PUBLIC_FILES = (
    "README.md",
    "eval/src/benchmark/qa/dataset/pace_conditions_v1/README.md",
    "eval/src/benchmark/pace_research/design_validation/arbitration.py",
    "eval/src/benchmark/pace_research/design_validation/census.py",
    "eval/src/benchmark/pace_research/design_validation/custody.py",
    "eval/src/benchmark/pace_research/design_validation/dependence.py",
    "eval/src/benchmark/pace_research/design_validation/encode.py",
    "eval/src/benchmark/pace_research/design_validation/expert_records.py",
    "eval/src/benchmark/pace_research/design_validation/handoff.py",
    "eval/src/benchmark/pace_research/design_validation/index_effects.py",
    "eval/src/benchmark/pace_research/design_validation/isolation.py",
    "eval/src/benchmark/pace_research/design_validation/judgments.py",
    "eval/src/benchmark/pace_research/design_validation/mechanism.py",
    "eval/src/benchmark/pace_research/design_validation/platform_sql.py",
    "eval/src/benchmark/pace_research/design_validation/prospective_schedule.py",
    "eval/src/benchmark/pace_research/design_validation/replay.py",
    "eval/src/benchmark/pace_research/design_validation/retrieval.py",
    "eval/src/benchmark/pace_research/design_validation/scoring_controls.py",
    "eval/src/benchmark/pace_research/design_validation/snapshots.py",
    "eval/src/benchmark/pace_research/design_validation/source_review.py",
    "eval/src/benchmark/pace_research/design_validation/time_audit.py",
    "eval/src/benchmark/pace_research/design_validation/verify_v5.py",
    "tests/test_pace_custody_validation.py",
    "tests/test_pace_design_validation.py",
    "tests/test_pace_prospective_schedule.py",
    "tests/test_pace_review_export.py",
    "tests/test_r2_scaffold.py",
    "docs/2026-12-21/pace-confirmatory-protocol-v4.md",
    "docs/2026-12-21/pace-confirmatory-protocol-v4.draft.json",
    "docs/2026-12-21/pace-experiment-design-review-v4.md",
    "docs/2026-12-21/pace-r2-third-reader-platform-preflight.md",
    "docs/2026-12-21/pace-confirmatory-protocol-v5.md",
    "docs/2026-12-21/pace-experiment-design-review-v5.md",
    "docs/2026-12-21/v5/README.md",
    "docs/2026-12-21/v5/arbitration-upload.json",
    "docs/2026-12-21/v5/census.json",
    "docs/2026-12-21/v5/dependence.json",
    "docs/2026-12-21/v5/development-plan.md",
    "docs/2026-12-21/v5/dual-replay.json",
    "docs/2026-12-21/v5/expert-audit.json",
    "docs/2026-12-21/v5/index-effects.json",
    "docs/2026-12-21/v5/index-plan.md",
    "docs/2026-12-21/v5/initial-lock.json",
    "docs/2026-12-21/v5/isolated-preparation.json",
    "docs/2026-12-21/v5/mechanism-plan.md",
    "docs/2026-12-21/v5/mechanism.json",
    "docs/2026-12-21/v5/schedule-audit.json",
    "docs/2026-12-21/v5/schedule-plan.md",
    "docs/2026-12-21/v5/scoring-controls.json",
    "docs/2026-12-21/v5/source-dependence-plan.md",
    "docs/2026-12-21/v5/source-preparation.json",
    "docs/2026-12-21/v5/time-audit.json",
    "docs/2026-12-21/v5/time-plan.md",
)


def expected() -> dict:
    parent = read(verify_v4.DRAFT)
    parent["diagnostic_snapshot_sha256"] = {}
    record = {
        **parent,
        "schema_version": "pace-confirmatory-protocol-v5-draft",
        "date": "2026-12-21",
        "status": "unsigned_proposal_after_exposed_development_only",
        "parent_protocol": {
            "version": "v4",
            "draft_sha256": digest(verify_v4.DRAFT),
            "primary_claim_and_thresholds_inherited": True,
        },
        "pending_expert_records": {
            "third_initial_project": 59,
            "questions": 27,
            "matched_submissions": 27,
            "initial_lock_verified": True,
            "owner_confirmed_independent_and_not_author_or_first_two_readers": True,
            "owner_confirmed_centralized_entry_signout_and_password_rotation": True,
            "owner_confirmed_no_known_unblinding": True,
            "submissions_without_origin": 27,
            "submissions_without_lead_time": 27,
            "creation_window_seconds": 45.211783,
            "work_time_inferred_from_timestamps": False,
            "initial_obligations": 110,
            "prior_list_positions": 449,
            "positions_pending_human_reconciliation": 559,
            "calendar_omission_for_manual_review": [
                "R2-DEV-GA-02-01",
                "R2-DEV-GA-02-03",
            ],
            "arbitration_project": 60,
            "arbitration_groups": 9,
            "arbitration_questions": 27,
            "arbitration_initial_annotations": 0,
            "arbitration_submissions_as_of": {
                "observed_at_utc": PROJECT60_OBSERVED_AT,
                "tasks": 9,
                "submissions": 0,
                "cancelled": 0,
                "predictions": 0,
                "completions": 0,
                "drafts": 0,
            },
            "approved_development_gold": 0,
            "clinical_signoff": False,
        },
        "unhinted_isolation_review": {
            "tasks": 27,
            "reference_stems_per_task": 98,
            "human_reviews_received": 0,
            "isolation_verified": False,
            "clinical_gold": 0,
        },
        "source_review": {
            "tasks": 26,
            "pages": 341,
            "human_reviews_received": 0,
            "actual_publication_or_effective_dates_verified": 0,
            "clinical_signoff": False,
        },
        "answer_pilot": {
            "paired_P_S_families": 0,
            "reviewed_answers": 0,
            "observed_joint_distribution": None,
            "actual_review_hours": None,
        },
        "exposed_development_results": {
            "encoder_models": ["BGE-M3", "Qwen3-Embedding-0.6B"],
            "full_length_anchors": 341,
            "queries_and_deletion_controls": 65,
            "non_temporal_questions": 24,
            "temporal_questions": 3,
            "answers_generated": 0,
            "clinical_gold_created": 0,
            "temporal_document_inventory": 26,
            "temporal_pages_checked": 341,
            "documents_without_catalog_year_with_visible_issue_year": 7,
            "catalog_DOI_absent": 3,
            "pdfinfo_warnings": 1,
            "verified_publication_or_effective_dates": False,
            "development_exposure_list_size": 240,
        },
        "sampling_dependence_gate": {
            "unit": "one_question_family_per_predefined_source_dependency_component",
            "components_in_hidden_frame": None,
            "sixteen_stratum_exact_quota_feasible": None,
            "all_selected_components_disjoint": False,
            "must_be_verified_before_hidden_draw": True,
        },
        "prospective_schedule": {
            "status": "unsigned_proposal",
            "waves": 9,
            "per_family_pair_slots": 9,
            "seed": 20261221,
            "pair_execution": "adjacent_P_S_with_stratum_condition_order_balance",
            "binding_artifact": "docs/2026-12-21/v5/schedule-audit.json",
        },
        "registered": False,
        "clinical_signoff": False,
        "statistical_signoff": False,
        "hidden_execution_allowed": False,
        "automatic_acceptance": False,
        "H2_supported": False,
        "evidence_review_passed": False,
        "unmet_before_confirmation": list(
            dict.fromkeys(
                [
                    *parent["unmet_before_confirmation"],
                    "project_60_human_adjudication_and_position_level_reconciliation",
                    "clinical_review_of_GA_02_intervening_day_and_all_disagreements",
                    "human_unhinted_exposure_isolation_review",
                    "human_source_role_version_and_time_review",
                    "hidden_source_component_graph_and_exact_quota_feasibility",
                    "signed_prospective_schedule_and_runtime_drift_controls",
                ]
            )
        ),
    }
    record["diagnostic_snapshot_sha256"] = {
        path: digest(REPO / path) for path in PUBLIC_FILES
    }
    return record


def check_public_artifacts(draft: dict) -> dict:
    require(
        fingerprint(draft) == fingerprint(expected()),
        "v5 unsigned status, plans or bound artifacts changed",
    )
    parent = verify_v4.verify(read(verify_v4.DRAFT), full=False)
    initial = read(MATERIALS / "initial-lock.json")
    expert = read(MATERIALS / "expert-audit.json")
    arbitration_receipt = read(MATERIALS / "arbitration-upload.json")
    dual = read(MATERIALS / "dual-replay.json")
    mechanism_result = read(MATERIALS / "mechanism.json")
    dependence_result = read(MATERIALS / "dependence.json")
    time_result = read(MATERIALS / "time-audit.json")
    index_result = read(MATERIALS / "index-effects.json")
    require(
        initial["private_lock_sha256"] == PRIVATE_LOCK_SHA256
        and initial["summary"]["matched_SQL_tasks"] == 27
        and initial["summary"]["matched_SQL_annotations"] == 27
        and expert["empty_ledger"]["total_list_positions"] == 559
        and expert["empty_ledger"]["clinical_signoff"] is False
        and arbitration_receipt["project"] == 60
        and arbitration_receipt["groups"] == 9
        and arbitration_receipt["questions"] == 27
        and arbitration_receipt["clinical_signoff"] is False,
        "initial lock, arbitration upload or clinical state differs",
    )
    require(
        dual["answers_generated"] == 0
        and dual["clinical_gold"] == 0
        and set(dual["models"]) == {"bge", "qwen"}
        and mechanism_result["answers_generated"] == 0
        and mechanism_result["clinical_gold"] == 0
        and dependence_result["clinical_evidence_generated"] is False,
        "diagnostic boundary changed",
    )
    require(
        time_result["inventory"]["source_files"] == 26
        and time_result["inventory"]["matched_pages_and_anchor_slices"] == 341
        and time_result["inventory"]["effective_dates_verified"] is False
        and time_result["original_metadata_changed"] is False
        and index_result["clinical_evidence"] is False
        and index_result["answers_generated"] == 0,
        "time audit or index sensitivity boundary changed",
    )
    require(
        prospective_schedule.run() == read(MATERIALS / "schedule-audit.json"),
        "prospective schedule drift",
    )
    return {
        "v4_files": parent["v4_files"],
        "v5_files": len(draft["diagnostic_snapshot_sha256"]),
        "project_59_lock_verified": True,
        "project_60_observation": draft["pending_expert_records"][
            "arbitration_submissions_as_of"
        ],
        "human_arbitration_received": False,
        "clinical_gold": 0,
        "actual_hidden_families": 0,
        "confirmed_N": None,
        "clinical_signoff": False,
        "statistical_signoff": False,
        "hidden_execution_allowed": False,
        "H2_supported": False,
        "evidence_review_passed": False,
    }


def check_full_replay() -> None:
    require(
        retrieval.run() == read(MATERIALS / "dual-replay.json"), "dual replay drift"
    )
    require(census.run() == read(MATERIALS / "census.json"), "census summary drift")
    require(
        dependence.run() == read(MATERIALS / "dependence.json"),
        "dependence replay drift",
    )
    require(
        scoring_controls.run() == read(MATERIALS / "scoring-controls.json"),
        "scoring controls drift",
    )
    require(
        mechanism.run() == read(MATERIALS / "mechanism.json"), "mechanism replay drift"
    )
    require(
        time_audit.run() == read(MATERIALS / "time-audit.json"), "PDF time audit drift"
    )
    require(
        index_effects.run() == read(MATERIALS / "index-effects.json"),
        "index subsets drift",
    )
    require(
        prospective_schedule.run() == read(MATERIALS / "schedule-audit.json"),
        "schedule drift",
    )


def check_private_custody(root: Path) -> dict:
    private_summary = custody.public_record(
        root, root / "lock", sealed_lock=PRIVATE_LOCK_SHA256
    )
    snapshot = read(root / "arbitration-upload.json")
    records = expert_records.verify_private(root, snapshot)
    isolation_lock = read(root / "isolation/prepared.json")
    source_lock = read(root / "source-review/prepared.json")
    isolation.inspect(root / "isolation", isolation_lock)
    source_review.inspect(root / "source-review", source_lock)
    readers.cross_check_originals(root / "original-37.json", root / "original-39.json")
    require(
        private_summary["summary"]["matched_SQL_tasks"] == 27
        and private_summary["summary"]["matched_SQL_annotations"] == 27
        and private_summary["summary"]["stop_records"] == 0
        and records["empty_ledger"]["total_list_positions"] == 559
        and records["verified_arbitration_blank_groups"] == 9,
        "private custody mismatch",
    )
    return {
        "private_initial_records_verified": 27,
        "private_list_positions": 559,
        "arbitration_blank_groups_verified": 9,
        "unhinted_tasks_verified": isolation_lock["tasks"],
        "source_tasks_verified": source_lock["tasks"],
        "source_pages_verified": source_lock["pages"],
        "original_AB_exports_matched": True,
        "private_payload_returned": False,
    }


def verify(
    draft: dict, *, full: bool = False, custody_root: Path | None = None
) -> dict:
    result = check_public_artifacts(draft)
    if full:
        verify_v4.verify(read(verify_v4.DRAFT), full=True)
        check_full_replay()
    result["full_local_replay"] = full
    result["custody_local_verification"] = (
        check_private_custody(custody_root) if custody_root is not None else None
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--custody", type=Path)
    parser.add_argument("--write-draft", action="store_true")
    args = parser.parse_args()
    current = expected()
    if args.write_draft:
        DRAFT.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n")
    result = verify(
        current if args.write_draft else read(DRAFT),
        full=args.full,
        custody_root=args.custody,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))

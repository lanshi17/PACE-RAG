#!/usr/bin/env python3
"""Precheck fixed-corpus capacity and same-scope true conflicts before the development pilot.

Reads frozen public materials only. It does not assign gold, infer clinical
conflicts, generate answers, call models, or permit hidden execution.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from benchmark.pace_research.design_followup.readers import linked_sets
from benchmark.pace_research.design_review.audit import R2, REPO, digest, read, require, source_path
from benchmark.pace_research.design_review.sampling import CONFLICT
from benchmark.pace_research.design_review.stress import quotas
from benchmark.pace_research.design_validation import dependence

FREEZE = REPO / "docs/2026-12-22/v7/freeze.json"
ARBITRATION = REPO / "docs/2026-12-21/v6/arbitration.json"
ADJUDICATION = REPO / "docs/2026-12-23/isolation-adjudication.json"
GOLD = R2 / "expert_review_v2/gold_draft.json"
VALIDATION = R2 / "expert_review_v2/validation_report.json"
ARMS = 2
REPEATS = 3


def precheck() -> dict:
    freeze = read(FREEZE)
    allocation = read(R2 / "hidden_allocation.json")
    require(
        freeze["status"] == "design_frozen_unsigned_pending_signoff"
        and freeze["closed_gates"]["hidden_execution_allowed"] is False
        and freeze["confirmed_N"] is None,
        "v7 freeze gate status changed",
    )
    require(
        digest(R2 / "hidden_allocation.json")
        == freeze["sha256"]["eval/src/benchmark/qa/dataset/pace_conditions_v1/hidden_allocation.json"],
        "hidden allocation drift from v7 freeze",
    )

    dev = read(R2 / "dev_families.json")
    records = dev["records"]
    active = [row for row in records if row["variants"]]
    blocked = [row for row in records if not row["variants"]]
    questions = sum(len(row["variants"]) for row in active)
    slots = questions * ARMS * REPEATS
    require(
        len(records) == 10
        and len(active) == 9
        and questions == 27
        and all(len(row["variants"]) == 3 for row in active)
        and slots == 162
        and all(row.get("gold") is None for row in records),
        "unexpected development draft shape",
    )
    require(
        [row["scenario_family_id"] for row in blocked] == ["R2-DEV-VC-02"]
        and blocked[0]["status"] == "blocked_missing_bilateral_sources"
        and blocked[0]["candidate_evidence_ids"] == [],
        "missing-source placeholder changed",
    )
    adjudication = read(ADJUDICATION)
    excluded_families = {
        row["scenario_family_id"]
        for row in adjudication["adjudication"]["excluded_families"]
    }
    require(
        adjudication["adjudication"]["decision"] == "confirmed_reuse"
        and excluded_families == {"R2-DEV-GA-01", "R2-DEV-CE-02"}
        and excluded_families <= {row["scenario_family_id"] for row in active},
        "reuse adjudication overlay changed",
    )
    eligible = [row for row in active if row["scenario_family_id"] not in excluded_families]
    eligible_questions = sum(len(row["variants"]) for row in eligible)
    require(
        len(eligible) == 7
        and eligible_questions == 21
        and eligible_questions * ARMS * REPEATS == 126,
        "post-adjudication pilot pool changed",
    )

    gold = read(GOLD)
    arbitration = read(ARBITRATION)
    validation = read(VALIDATION)
    require(
        gold["summary"]["n_questions"] == 0
        and gold["gold_frozen"] is False
        and arbitration["groups"] == 9
        and arbitration["questions"] == 27
        and arbitration["approved_gold"] == 0
        and arbitration["clinical_signoff"] is False,
        "development gold or arbitration status changed",
    )
    complete_reviews = sum(row.get("complete") is True for row in validation["rows"])

    links = dependence.development_links()
    components = links["PDF"]["components_if_any_overlap_links_families"]
    require(
        {name: data["component_count"] for name, data in links.items()}
        == {name: 7 for name in links},
        "development source-component count changed",
    )
    shared = [group for group in components if len(group) > 1]

    evidence = read(R2 / "evidence_candidates.json")
    manifest_path = source_path(evidence["manifest_path"])
    require(
        manifest_path.is_file() and digest(manifest_path) == evidence["manifest_sha256"],
        "corpus manifest drift",
    )
    documents = read(manifest_path)["documents"]
    statuses = Counter(document["status"] for document in documents)
    available_pdfs = len(
        {document["pdf_sha256"] for document in documents if document["status"] == "ok"}
    )
    development_pdfs = len({record["pdf_sha256"] for record in evidence["records"]})
    evidence_by_id = {record["evidence_id"]: record for record in evidence["records"]}
    eligible_sets = {
        row["scenario_family_id"]: {
            evidence_by_id[key]["pdf_sha256"] for key in row["candidate_evidence_ids"]
        }
        for row in eligible
    }
    eligible_components = len(linked_sets(eligible_sets))
    require(eligible_components == 6 and len(eligible_sets) == 7, "component count changed")

    quota = quotas()
    base_families = sum(quota.values())
    require(
        len(quota) == 16 and base_families == 60 and quota[CONFLICT] == 4,
        "base quota vector changed",
    )
    conflict_slots = [
        slot for slot in allocation["slots"] if slot["coverage_dimension"] == CONFLICT
    ]
    require(
        len(allocation["slots"]) == base_families and len(conflict_slots) == 4,
        "hidden allocation slot count changed",
    )
    assigned_slots = [slot for slot in allocation["slots"] if slot["status"] != "unassigned"]
    assigned_conflicts = [
        slot
        for slot in conflict_slots
        if slot["status"] != "unassigned"
        or slot["scenario_family_id"] is not None
        or slot["question_ids"]
    ]
    require(
        allocation["actual_assigned_families"] == 0
        and allocation["actual_authored_questions"] == 0
        and allocation["gold_frozen"] is False
        and not assigned_slots
        and not assigned_conflicts,
        "hidden allocation is no longer empty",
    )

    # Source-disjoint fixed frame: one PDF per non-exempt family; a true
    # conflict additionally needs both bilateral PDFs. v6 frame.py inventory.
    minimum_files_exempt_missing_source = base_families - quota["missing_source_behavior"]
    minimum_files_with_bilateral_conflicts = (
        minimum_files_exempt_missing_source + quota[CONFLICT]
    )
    deficit_exempt = max(0, minimum_files_exempt_missing_source - available_pdfs)
    deficit_bilateral = max(0, minimum_files_with_bilateral_conflicts - available_pdfs)
    max_families_upper_bound = available_pdfs + quota["missing_source_behavior"]

    return {
        "schema_version": "pace-dev-pilot-precheck-v1",
        "date": "2026-12-23",
        "scope": "fixed_corpus_capacity_and_true_conflict_precheck_only",
        "frozen_design": {
            "status": freeze["status"],
            "hidden_execution_allowed": freeze["closed_gates"]["hidden_execution_allowed"],
            "confirmed_N": freeze["confirmed_N"],
            "hidden_allocation_sha256": digest(R2 / "hidden_allocation.json"),
            "corpus_manifest_sha256": digest(manifest_path),
        },
        "development_pilot": {
            "source_families": len(records),
            "families_with_variants": len(active),
            "questions": questions,
            "variants_per_family": 3,
            "arms": ARMS,
            "repeats": REPEATS,
            "scheduled_slots": slots,
            "max_generation_calls_including_one_correction": slots * 2,
            "max_answer_initial_reviews": slots * 2,
            "task_families": dict(sorted(Counter(row["task_id"] for row in active).items())),
            "source_components_if_any_shared_link": 7,
            "shared_link_groups": shared,
            "families_confirmed_reuse_excluded": len(excluded_families),
            "excluded_families": sorted(excluded_families),
            "eligible_families_after_reuse_adjudication": len(eligible),
            "eligible_questions_after_reuse_adjudication": eligible_questions,
            "eligible_scheduled_slots_after_reuse_adjudication": eligible_questions * ARMS * REPEATS,
            "eligible_task_families_after_reuse_adjudication": dict(
                sorted(Counter(row["task_id"] for row in eligible).items())
            ),
            "eligible_source_components_after_reuse_adjudication": eligible_components,
            "structural_review_rows_complete": complete_reviews,
            "structural_review_rows_total": len(validation["rows"]),
            "arbitration_groups_recommended": 9,
            "approved_gold_questions": 0,
            "clinical_signoff": False,
            "pilot_execution_ready": False,
            "blocked_reason": "no approved gold rubric and no clinical signoff for the 7 remaining eligible development families; GA-01 and CE-02 are excluded as confirmed reuse",
            "blocked_placeholders": [
                {
                    "family": row["scenario_family_id"],
                    "status": row["status"],
                    "variants": len(row["variants"]),
                    "candidate_evidence_ids": row["candidate_evidence_ids"],
                }
                for row in blocked
            ],
        },
        "corpus_capacity": {
            "catalog_documents": len(documents),
            "catalog_statuses": dict(sorted(statuses.items())),
            "distinct_available_pdfs": available_pdfs,
            "pdfs_in_development_locators": development_pdfs,
            "quota_strata": len(quota),
            "base_family_quota": base_families,
            "hidden_families_assigned": allocation["actual_assigned_families"],
            "hidden_questions_authored": allocation["actual_authored_questions"],
            "minimum_distinct_files_if_missing_source_exempt": minimum_files_exempt_missing_source,
            "minimum_distinct_files_with_two_side_conflicts": minimum_files_with_bilateral_conflicts,
            "deficit_if_missing_source_exempt": deficit_exempt,
            "deficit_with_bilateral_conflict_files": deficit_bilateral,
            "max_families_upper_bound_with_exempt_missing_source": max_families_upper_bound,
            "source_disjoint_base_frame_feasible": available_pdfs
            >= minimum_files_exempt_missing_source,
            "source_disjoint_bilateral_frame_feasible": available_pdfs
            >= minimum_files_with_bilateral_conflicts,
        },
        "true_conflicts": {
            "required_independent_same_scope_groups": quota[CONFLICT],
            "allocated_groups": len(assigned_conflicts),
            "confirmed_groups": 0,
            "bilateral_source_pairs_verified": 0,
            "missing_source_placeholder_family": blocked[0]["scenario_family_id"],
            "missing_source_placeholder_status": blocked[0]["status"],
            "version_update_not_conflict_example": "R2-DEV-VC-01",
            "clinical_adjudication_present": False,
            "program_decides_conflicts": False,
            "blocked_reason": "four independent same-scope groups with bilateral locatable sources and clinical confirmation are absent",
        },
        "decision": {
            "capacity_passed": False,
            "true_conflict_passed": False,
            "confirmatory_five_task_frame_feasible": False,
            "stop_rule_triggered": True,
            "confirmatory_status": "stopped_at_development_panel_only",
            "development_panel_route": "allowed_only_after_approved_gold_and_clinical_signoff",
            "hidden_execution_allowed": False,
            "confirmed_N": None,
            "next_required_actions": [
                "clinical lead reviews and signs the 7 remaining eligible development family rubrics/gold",
                "rewrite GA-01 and CE-02 as whole families and re-review before they can re-enter the pilot pool",
                "record a predeclared supplementary development batch for missing strata before any results",
                "if pursuing the five-task confirmatory frame, obtain 4 independent same-scope true-conflict groups with two locatable sources each and a new frozen corpus/time view",
            ],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Write JSON instead of stdout")
    args = parser.parse_args()
    rendered = json.dumps(precheck(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

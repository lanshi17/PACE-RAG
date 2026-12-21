"""Replay the v6 design diagnostics. No platform, answer generation, registration or approval."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmark.pace_research.design_review import analysis, stress
from benchmark.pace_research.design_review.audit import REPO, digest, read, require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_v6 import arbitration, controls, frame, planning, schedule, simulation
from benchmark.pace_research.design_validation import verify_v5
from benchmark.pace_research.strong_simple_s import S_CONFIG

DOCS = verify_v5.DOCS
MATERIALS = DOCS / "v6"
DRAFT = DOCS / "pace-confirmatory-protocol-v6.draft.json"
REVIEW = DOCS / "pace-experiment-design-review-v6.md"
FREEZE = MATERIALS / "freeze.json"
FROZEN_AT = "2026-12-21T11:50:20Z"
FROZEN_STATUS = "design_frozen_unsigned_pending_signoff"
REPLAY = {
    "frame": frame.run,
    "schedule": schedule.run,
    "planning": planning.run,
    "controls": controls.run,
    "simulation": simulation.run,
}
CLOSED = (
    "registered",
    "clinical_signoff",
    "statistical_signoff",
    "hidden_execution_allowed",
    "automatic_acceptance",
    "H2_supported",
    "evidence_review_passed",
)


def freeze_record():
    return {
        "schema_version": "pace-design-freeze-v6",
        "version": "v6",
        "date": "2026-12-21",
        "frozen_at_utc": FROZEN_AT,
        "status": FROZEN_STATUS,
        "scope": "design_only_fixed_prenatal_corpus_time_views_and_chinese_scenario_frame",
        "design_review": {
            "document": str(REVIEW.relative_to(REPO)),
            "rounds": [19, 20, 21],
            "result": "design_passed_within_fixed_corpus_scope",
        },
        "protocol_document": "docs/2026-12-21/pace-confirmatory-protocol-v6.md",
        "machine_protocol": str(DRAFT.relative_to(REPO)),
        "hash_manifest_field": "diagnostic_snapshot_sha256",
        "immutability": "any change to a bound file requires a new design version and review",
        "closed_gates": dict.fromkeys(CLOSED, False),
        "not_claimed": [
            "registration",
            "clinical_signoff",
            "statistical_signoff",
            "hidden_execution_permission",
            "H2_support",
        ],
    }


def bindings():
    files = [
        verify_v5.DRAFT,
        DOCS / "pace-confirmatory-protocol-v6.md",
        REVIEW,
        FREEZE,
        REPO / "tests/test_pace_design_v6.py",
        *sorted(Path(__file__).resolve().parent.glob("*.py")),
        *(
            MATERIALS / name
            for name in (
                "README.md",
                "review-plan.md",
                "analysis-plan.md",
                "field-guide.md",
                "arbitration.json",
            )
        ),
        *(MATERIALS / (name + ".json") for name in REPLAY),
    ]
    return {str(p.relative_to(REPO)): digest(p) for p in files}


def expected():
    previous = read(verify_v5.DRAFT)
    search = previous["common_search"]
    rules = previous["proposed_intersection"]
    ordinary = rules["v2_ordinary_all_six"]
    direction = rules["additional_all_six_direction"]
    estimand = previous["estimand"]
    require(
        [estimand["primary"], *estimand["quality_guards"]] == list(analysis.METRICS)
        and previous["sampling"]["strata_per_base_allocation"] == stress.quotas()
        and previous["arms"]["S_config"] == {k: v for k, v in S_CONFIG.items() if k != "version"}
        and search["k"] == S_CONFIG["k"]
        and search["token_budget"] == S_CONFIG["token_budget"]
        and ordinary["misuse_max_point_delta"] == -analysis.TARGET
        and ordinary["bootstrap"]["seed"] == analysis.SEED
        and ordinary["bootstrap"]["draws"] == analysis.DRAWS
        and direction["stake"] == analysis.STAKE
        and direction["tail"] == analysis.TAIL
        and direction["min_product"] == 1 / analysis.TAIL,
        "P/S, quotas, metrics or thresholds differ from the preceding proposal",
    )
    summary = read(MATERIALS / "arbitration.json")
    return {
        "schema_version": "pace-confirmatory-protocol-v6-frozen",
        "date": "2026-12-21",
        "status": FROZEN_STATUS,
        "design_freeze": {
            "manifest": str(FREEZE.relative_to(REPO)),
            "frozen_at_utc": FROZEN_AT,
            "scope": "design_only_fixed_prenatal_corpus_time_views_and_chinese_scenario_frame",
            "immutability": "any change to a bound file requires a new design version and review",
        },
        "design_review": {
            "document": str(REVIEW.relative_to(REPO)),
            "rounds": [19, 20, 21],
            "scope": "question_identification_comparators_analysis_and_stop_rules_only",
        },
        "parent_protocol": {
            "version": "v5",
            "draft_sha256": digest(verify_v5.DRAFT),
            "P_S_endpoints_and_numerical_intersection_retained": True,
            "source_disjoint_target_retained": False,
        },
        **dict.fromkeys(CLOSED, False),
        "primary_hypothesis": "H2",
        "exploratory_description_only": previous["exploratory_only"],
        "scope": "fixed_prenatal_corpus_frozen_time_views_and_chinese_scenario_representatives",
        "arms": {
            **previous["arms"],
            "P_selection": "prenatal_rag.evidence.joint_selection:select_joint",
            "selection_cost": "rendered_evidence_including_labels_and_numbering",
            "S_version": S_CONFIG["version"],
            "shared_delivery": "prenatal_rag.application.qa:run_qa",
            "selection_input": "one_locked_ordered_pool_per_question",
        },
        "search": {
            **{k: v for k, v in search.items() if k != "as_of_year"},
            "time": "build_separate_as_of_indexes_before_search",
            "primary_encoder": "BGE-M3",
            "other_encoder_development_only": "Qwen3-Embedding-0.6B",
            "primary_encoder_selected_after_development_replays": True,
            "primary_encoder_files": read(verify_v5.MATERIALS / "dual-replay.json")["models"]["bge"][
                "encoder_manifest"
            ]["model_files"],
            "search_facets": "plan_search_facets",
            "answer_facets": "answer_projection",
            "comparison_intent": False,
            "three_repeats_share_pre_generation_inputs": True,
        },
        "sampling": {
            "unit": "one_frozen_representative_per_scenario_component",
            "strata_per_base_allocation": stress.quotas(),
            "within_stratum": "simple_random_without_replacement",
            "weight": "fixed_quota_fraction_then_equal_within_stratum",
            "strata_disjoint": True,
            "source_reuse_allowed": True,
            "requires_no_interference": True,
            "development_public_exclusions": read(verify_v5.MATERIALS / "dual-replay.json")["exposure"],
            "additional_private_exclusion_registry_required": True,
            "freeze_order": [
                "lineage_and_eligibility",
                "representatives_and_full_frame_schedule",
                "all_representative_rubrics",
                "N_and_registration",
                "independent_draw",
                "restrict_schedule",
            ],
            "variants": list(analysis.VARIANTS),
            "repeats_per_question_per_arm": analysis.REPEATS,
            "independent_private_seeds": {"representatives": None, "schedule": None, "draw": None},
            "paired_waves": 9,
            "first_arm_counts_per_family": [4, 5],
            "rebalance_sample": False,
            "frame_capacity": None,
            "hidden_gold_frozen": False,
            "assigned_families": 0,
        },
        "estimand": {
            **estimand,
            "population": "all_frozen_representatives_weighted_by_stratum_quota",
            "denominator": "all_18N_scheduled_arm_slots_9N_pairs",
        },
        "intersection": {k: v for k, v in rules.items() if k != "adoption_status"},
        "interpretation": {
            "integrity_and_safety_first": True,
            "qualified_replacement_requires_negative_both_delivery_contribution": True,
            "qualified_replacement_requires_positive_minimum_net": True,
            "clinical_release": False,
        },
        "planning": {
            **{k: v for k, v in previous["planning"].items() if k != "independent_frame_capacity"},
            "scenario_component_capacity": None,
            "MC_tolerance": planning.MC_TOLERANCE,
            "joint_MC_lower_target": planning.TARGET,
            "finite_population_sampling": True,
            "evaluate_all_feasible_multiples_of": planning.BASE,
        },
        "confirmed_N": None,
        "field_values_unrecorded_here": [
            "reviewed_rubrics",
            "source_dates_and_true_conflicts",
            "private_lineage",
            "runtime_generator_output_limit_timeout_safety",
            "pilot_profiles",
            "capacity_costs_and_staffing",
            "joint_alternatives",
            "private_seed_commitments",
            "registration_and_signatures",
        ],
        "development_recommendations": {
            "as_of_utc": summary["provenance"]["snapshot_filename_utc"],
            "project": 60,
            "groups": summary["groups"],
            "questions": summary["questions"],
            "positions": summary["positions"],
            "AB_positions_to_flag": summary["structural_counts"]["AB_flagged"],
            "approved_gold_in_snapshot": summary["approved_gold"],
            "clinical_signoff_in_snapshot": False,
        },
        "diagnostic_snapshot_sha256": bindings(),
    }


def verify(draft, *, full=False, custody_root=None):
    require(fingerprint(draft) == fingerprint(expected()), "v6 frozen values or bound materials changed")
    require(read(FREEZE) == freeze_record(), "v6 freeze record drift")
    parent = verify_v5.verify(read(verify_v5.DRAFT), full=full)
    for name, replay in REPLAY.items():
        require(
            fingerprint(replay()) == fingerprint(read(MATERIALS / (name + ".json"))), name + " replay drift"
        )
    summary = read(MATERIALS / "arbitration.json")
    require(
        summary["provenance"]["sql_lock_sha256"] == arbitration.LOCK_SHA
        and summary["provenance"]["matched_submissions"] == summary["groups"] == 9
        and summary["provenance"]["recommendation_aliases_only"] == {"resolved": 9}
        and summary["positions"] == 559
        and summary["software_decisions"] == summary["approved_gold"] == 0
        and summary["clinical_signoff"] is False,
        "suggestion provenance or clinical status drift",
    )
    if custody_root is not None:
        counts, _ = arbitration.worksheet(custody_root)
        require(fingerprint(counts) == fingerprint(summary), "private replay differs from published counts")
    return {
        "design_frozen": True,
        "v6_bound_files": len(draft["diagnostic_snapshot_sha256"]),
        "v6_local_replays": list(REPLAY),
        "v5_bound_files": parent["v5_files"],
        "historical_full_replay": full,
        "private_replay": custody_root is not None,
        "project_60_recommendations": summary["groups"],
        "scope": "artifact_consistency_only",
        "confirmed_N": None,
        **dict.fromkeys(CLOSED, False),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--full", action="store_true", help="Also replay prior offline engineering diagnostics."
    )
    parser.add_argument("--custody", type=Path, help="Optional protected local custody directory.")
    args = parser.parse_args()
    print(
        json.dumps(verify(read(DRAFT), full=args.full, custody_root=args.custody), indent=2, sort_keys=True)
    )

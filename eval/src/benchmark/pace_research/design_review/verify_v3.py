"""Check the unsigned proposal and reproduce local diagnostics. Never enroll or authorize anyone."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmark.pace_research.design_review import analysis, calibration, pilot_materials, sampling, stress
from benchmark.pace_research.design_review.audit import (
    R2,
    REPO,
    V1,
    digest,
    read,
    require,
    source_path,
)
from benchmark.pace_research.design_review.verify import DRAFT as V2, OUTPUT, verify as check_v2

DRAFT = OUTPUT / "pace-confirmatory-protocol-v3.draft.json"
MATERIALS = OUTPUT / "v3"
MODULES = Path(__file__).resolve().parent
ARTIFACTS = (
    "README.md",
    "calibration.json",
    "counterexamples.json",
    "exposure.json",
    "fidelity.json",
    "pdf-locations.json",
    "third-reader.md",
)


def expected():
    """Bind the local document snapshot and diagnostics, not a future runtime."""
    parent = read(V2)
    files = [
        V1,
        V2,
        OUTPUT / "pace-confirmatory-protocol-v2.md",
        OUTPUT / "pace-experiment-design-review.md",
        OUTPUT / "pace-confirmatory-protocol-v3.md",
        OUTPUT / "pace-experiment-design-review-v3.md",
        R2 / "dev_families.json",
        R2 / "hidden_allocation.json",
        R2 / "evidence_candidates.json",
        R2 / "legacy_exposure_inventory.json",
        R2.parent / "manifest.json",
        *sorted((R2 / "expert_review_v2").glob("*.json")),
        *[MATERIALS / p for p in ARTIFACTS],
        *sorted(MODULES.glob("*.py")),
        REPO / "prenatal_rag/conditions/extract.py",
        REPO / "prenatal_rag/conditions/filter.py",
        REPO / "prenatal_rag/service/candidates.py",
        REPO / "pace_runtime/facets.py",
        REPO / "eval/src/benchmark/pace_research/service_facet_replay.py",
    ]
    return {
        "schema_version": "pace-confirmatory-protocol-v3-draft",
        "created_at": "2026-12-20",
        "status": "prospective_amendment_after_development_only",
        "registered": False,
        "clinical_signoff": False,
        "statistical_signoff": False,
        "hidden_execution_allowed": False,
        "automatic_acceptance": False,
        "H2_supported": False,
        "primary_hypothesis": "H2",
        "exploratory_only": ["H1", "H3", "E1-E7"],
        "arms": {k: v for k, v in parent["arms"].items() if k != "common_search"},
        "common_search": parent["arms"]["common_search"],
        "additional_development_contrasts": ["S_no_cap", "S_direct_first", "S_direct_first_no_cap"],
        "sampling": {
            "unit": "one_representative_per_independent_component",
            "method": "uniform_within_component_then_stratified_SRS_without_replacement",
            "weight": "equal_family_fixed_stratum_mix",
            "strata_per_base_allocation": stress.quotas(),
            "allocation_multiplier": "positive_integer",
            "variants": list(analysis.VARIANTS),
            "repeats_per_question_per_arm": analysis.REPEATS,
            "schedule_seed": analysis.SEED,
            "authored_hidden_questions": 0,
            "assigned_families": 0,
            "confirmed_N": None,
            "hidden_gold_frozen": False,
            "pending_development_questions": 27,
            "pending_development_families": 9,
        },
        "estimand": {
            "contrast": "P_minus_S",
            "population": "all_preassigned_eligible_families_ITT",
            "aggregation_order": ["repeat", "variant", "family"],
            "primary": "misuse",
            "quality_guards": list(analysis.METRICS[1:]),
            "definition": parent["estimand"]["definition"],
            "actual_no_delivery_misuse": 0,
            "technical_failure_decision_misuse": [0, 1],
            "technical_failure_delivered_quality": 0,
            "no_delivery_states": sorted(analysis.NO_DELIVERY),
            "failure_states": sorted(analysis.FAILURES),
            "unresolved_checked": [0, 1],
            "nonprimary": [
                "context_exposure",
                "six_permutations_net_qualified_replacement",
                "paired_delivery",
                "per_reviewer",
                "leave_one_source_chain_out",
            ],
        },
        "proposed_intersection": {
            "adoption_status": "unsigned_v3_only_not_applied_to_v1_or_v2",
            "v2_ordinary_all_six": parent["joint_numerical_rule"],
            "additional_all_six_direction": {
                "adverse_P_minus_S": "upper_misuse_lower_quality",
                "technical_failure_quality_stress": {"P": 0, "S": 1},
                "benefit": "S_minus_P_for_misuse_else_P_minus_S",
                "stake": analysis.STAKE,
                "tail": analysis.TAIL,
                "min_product": 1 / analysis.TAIL,
                "requires_independent_families_or_documented_finite_frame_assumptions": True,
            },
            "rescaled_interval": "sensitivity_only",
            "effect_based_early_stop": False,
        },
        "planning": {
            "joint_MC_lower_target": 0.8,
            "simultaneous_MC_error": 0.05,
            "formula": "wins/B - sqrt(log(K/0.05)/(2*B)), floored at 0",
            "rule": "smallest_prespecified_feasible_allocation_all_alternatives_all_resources",
            "signed_resource_limits": None,
            "independent_frame_capacity": None,
            "pilot_joint_distribution": None,
            "scenario_grid_approved": False,
        },
        "unmet_before_confirmation": parent["stop_before_hidden_until"],
        "diagnostic_snapshot_sha256": {
            str(p.relative_to(REPO)): digest(source_path(str(p.relative_to(REPO))))
            for p in files
        },
    }


def check_calibration(table):
    rows = table["rows"]
    require(
        len(rows) == 47
        and table["base_counts"] == stress.quotas()
        and table["score_order"] == list(analysis.METRICS)
        and table["bootstrap_draws"] == analysis.DRAWS
        and table["bootstrap_seed"] == analysis.SEED
        and table["product_stake"] == analysis.STAKE
        and table["direction_tail"] == analysis.TAIL,
        "simulation structure drift",
    )
    for row in rows:
        wins = row["counts"]["proposed"]["joint"]
        worlds = row["worlds"]
        require(
            row["proposed_joint_MC_lower_simultaneous"]
            == calibration.planning_lower_bound(wins, worlds, len(rows))
            and worlds == calibration.WORLDS,
            "MC bound drift",
        )
        for k in ("ordinary", "proposed"):
            counts = row["counts"][k]
            require(
                row["joint_rates"][k] == counts["joint"] / worlds
                and all(0 <= counts["joint"] <= counts[m] <= worlds for m in analysis.METRICS),
                "incompatible simulated decision counts",
            )
        require(
            all(
                row["counts"]["proposed"][m] <= row["counts"]["ordinary"][m]
                for m in (*analysis.METRICS, "joint")
            ),
            "proposed condition cannot rescue v2 failure",
        )


def verify(draft, *, full=False):
    baseline = check_v2(read(V2))
    require(
        sampling.fingerprint(draft) == sampling.fingerprint(expected()),
        "unsigned v3 draft or binding drift",
    )
    dev = pilot_materials.check_ledger(pilot_materials.ledger())
    require(
        dev["family_status"] == {"pending": 9}
        and dev["original_list_positions"] == 449
        and baseline["pending_adjudication"] == 27
        and not baseline["actual_hidden_questions"]
        and baseline["confirmed_N"] is None,
        "pilot status changed",
    )
    require(
        (MATERIALS / "third-reader.md").read_text(encoding="utf-8") == pilot_materials.first_read(),
        "first reader worksheet drift",
    )
    require(read(MATERIALS / "counterexamples.json") == stress.rehearse(), "rehearsal drift")
    table = read(MATERIALS / "calibration.json")
    check_calibration(table)
    if full:
        from benchmark.pace_research.design_review import fidelity

        require(read(MATERIALS / "pdf-locations.json") == pilot_materials.locate(), "PDF drift")
        require(
            read(MATERIALS / "exposure.json") == sampling.exposure_inventory()[1],
            "exposure inventory drift",
        )
        require(read(MATERIALS / "fidelity.json") == fidelity.run(), "service or index experiment drift")
        require(table == calibration.run(), "calibration replay drift")
    return {
        "scope": "full_offline_reproduction" if full else "draft_bindings_and_rehearsal_only",
        "snapshot_files": len(draft["diagnostic_snapshot_sha256"]),
        "v1": baseline["v1"],
        "simulation_cells": len(table["rows"]),
        "replicated_simulations": full,
        "pending_adjudication": baseline["pending_adjudication"],
        "actual_hidden_questions": 0,
        "confirmed_N": None,
        "clinical_signoff": False,
        "statistical_signoff": False,
        "hidden_execution_allowed": False,
        "H2_supported": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--full", action="store_true", help="also check local PDF, stores, cached service and simulation"
    )
    print(json.dumps(verify(read(DRAFT), full=parser.parse_args().full), indent=2))

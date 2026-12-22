"""Check this draft snapshot for internal consistency. This never authorizes an experiment."""

from __future__ import annotations

import json
from collections import Counter

from benchmark.pace_research.design_review import analysis as a
from benchmark.pace_research.design_review.adjudication import worklist
from benchmark.pace_research.design_review.audit import (
    R2,
    REPO,
    V1,
    bindings,
    digest,
    read,
    require,
    review_export,
    load_bundle,
)
from benchmark.pace_research.design_review.recovery import RECOVERED
from benchmark.pace_research.design_review.rehearsal import run as rehearse
from benchmark.pace_research.strong_simple_s import S_CONFIG

OUTPUT = REPO / "docs/2026-12-20"
DRAFT = OUTPUT / "pace-confirmatory-protocol-v2.draft.json"


def verify(draft: dict) -> dict:
    require(
        draft["status"] == "prospective_amendment_for_review_only"
        and all(
            draft[k] is False
            for k in ("registered", "hidden_execution_allowed", "clinical_signoff", "statistical_signoff")
        ),
        "unsigned draft status changed",
    )
    parent = read(V1)
    locked = bindings()
    require(
        draft["source_protocol"]["path"] == str(V1.relative_to(REPO))
        and draft["source_protocol"]["sha256"] == locked["protocol_sha256"],
        "v1 protocol drift",
    )
    arms = draft["arms"]
    full = parent["full_implementation"]
    simple = parent["strong_simple_baseline_S"]
    require(
        arms["P"] == full["entrypoint"]
        and arms["common_search"] == full["search_request"]
        and arms["S"] == simple["module"]
        and arms["S_config"] == simple["config"]
        and S_CONFIG == {"version": simple["version"], **arms["S_config"]},
        "v1 arm drift",
    )
    d = draft["sampling"]
    file = R2 / "hidden_allocation.json"
    alloc = read(file)
    sizes = Counter(s["coverage_dimension"] for s in alloc["slots"])
    require(
        d["allocation_source"] == str(file.relative_to(REPO))
        and d["allocation_sha256"] == digest(file)
        and d["base_stratum_counts"] == sizes
        and d["planning_slots_only"] == sum(sizes.values())
        and len(sizes) == 16,
        "allocation mismatch",
    )
    require(
        d["assigned_families"] == alloc["actual_assigned_families"] == 0
        and d["authored_hidden_questions"] == alloc["actual_authored_questions"] == 0
        and d["hidden_gold_frozen"] is alloc["gold_frozen"] is False
        and d["confirmed_N"] is None,
        "this draft cannot attest to new data or an approved N",
    )
    plan = parent["analysis_plan"]
    require(
        d["variants"] == list(a.VARIANTS)
        and d["repeats_per_question_per_arm"] == a.REPEATS == plan["repetitions_per_question_per_arm"]
        and d["arm_pair_order_seed"] == a.SEED,
        "schedule mismatch",
    )
    e = draft["estimand"]
    require(
        draft["primary_hypothesis"] == "H2"
        and [e["primary"], *e["quality_guards"]] == list(a.METRICS)
        and e["quality_guards"] == parent["quality_guardrails"]["metrics"]
        and e["contrast"] == "P_minus_S"
        and e["decision_bounds"] == {"misuse": "upper", "quality": "lower"},
        "endpoint mismatch",
    )
    require(
        e["no_delivery_states"] == sorted(a.NO_DELIVERY)
        and e["technical_states"] == sorted(a.FAILURES)
        and e["review_counts"] == sorted(a.COUNTS)
        and e["review_flags"] == sorted(a.FLAGS),
        "state mismatch",
    )
    joint = draft["joint_numerical_rule"]
    b = joint["bootstrap"]
    extra = draft["sensitivity_analyses_after_development_simulations"]
    direction = extra["direction_product"]
    target = parent["primary_endpoint"]["effect_target"][
        "absolute_error_rate_reduction_vs_S_percentage_points"
    ]
    require(
        joint["misuse_max_point_delta"] == -a.TARGET == -target / 100
        and joint["misuse_upper_ci_strictly_below"] == joint["quality_lower_ci_strictly_above"] == 0
        and joint["requires_all_six"] is True
        and joint["automatic_acceptance"] is False
        and joint["nondegenerate_intervals_required"] is True
        and extra["status"] == "unadopted_sensitivity_analysis"
        and extra["required_for_baseline_decision"] is False
        and extra["selection_before_hidden_requires_statistical_signoff"] is True
        and b["draws"] == a.DRAWS == plan["bootstrap_replicates"]
        and b["seed"] == a.SEED == plan["bootstrap_seed"]
        and b["percentiles"] == [2.5, 97.5]
        and b["unit"] == "paired_whole_family_within_coverage_dimension"
        and b["minimum_per_stratum"] == 2
        and extra["deviation_scale"] == "sqrt(m/(m-1))"
        and direction["benefit"] == "S_minus_P_for_misuse_else_P_minus_S"
        and direction["stake"] == a.STAKE
        and direction["one_sided_tail"] == a.TAIL,
        "decision rule mismatch",
    )

    exported = review_export(load_bundle(R2))
    dev = draft["development_review"]
    require(
        dev["packages"] == exported["review_package_directory"]
        and dev["converted_records"] == exported["structurally_complete"]
        and dev["restored_list_entries"] == exported["recovery_manifest"]["restored"]
        and dev["pending_adjudication"] == exported["statuses"]["pending_arbitration"]
        and dev["gold_frozen"] is exported["gold_frozen"] is False
        and not exported["gold_rows"],
        "development review mismatch",
    )
    require(worklist() == read(RECOVERED / "adjudication_index.json"), "queue drift")
    require(
        read(OUTPUT / "pace-design-audit.json")["r2_export"] == exported, "report bound to obsolete reviews"
    )
    require(read(OUTPUT / "pace-decision-rehearsal.json") == rehearse(), "numerical rehearsal drift")
    first, last = [read(OUTPUT / f"pace-design-sensitivity{s}.json") for s in ("", "-v2")]
    for report in (first, last):
        require(
            report["base_substrata"] == sizes
            and report["score_order"] == list(a.METRICS)
            and report["bootstrap_draws_per_world"] == a.DRAWS
            and report["bootstrap_seed"] == a.SEED,
            "simulation configuration drift",
        )
    require(
        last["decision"] == {"requires_original_and_rescaled": True, "stake": a.STAKE, "tail": a.TAIL},
        "direction rule drift",
    )
    for raw, robust in zip(first["rows"], last["rows"], strict=True):
        require(
            all(
                raw[k] == robust[k]
                for k in (
                    "scenario",
                    "families",
                    "rho_before_missing",
                    "missing_per_delivered_arm",
                    "true_deltas_before_missing",
                )
            )
            and robust["joint_count"] <= raw["joint_count"],
            "incompatible simulation rows",
        )
    return {
        "scope": "draft_consistency_only",
        "v1": locked,
        "clinical_signoff": False,
        "hidden_execution_allowed": False,
        "pending_adjudication": dev["pending_adjudication"],
        "actual_hidden_questions": d["authored_hidden_questions"],
        "confirmed_N": None,
    }


if __name__ == "__main__":
    print(json.dumps(verify(read(DRAFT)), indent=2))

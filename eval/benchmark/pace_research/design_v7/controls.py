"""Constructed outcomes only. Check planning against the existing complete-slot analysis."""

from __future__ import annotations

from itertools import repeat

from benchmark.pace_research.design_review import analysis as a, rehearsal, stress
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_v6 import handoff, planning as v6
from benchmark.pace_research.design_v7 import planning as plan

SEED = 2026122201
WORLDS = 128
# S then P for each of the three questions. Each pair repeats three times.
PATTERNS = {
    "withheld": ("MW", "WC", "WC"),
    "replaced": ("MC", "WW", "WC"),
}


def panel(pattern, changed):
    roster = rehearsal.synthetic_roster()
    rows = rehearsal.paired_rows(roster, {"CC": len(roster)})
    families = {f["family"]: [] for f in roster}
    for row in rows:
        if row["family"] in changed:
            pair = pattern[a.VARIANTS.index(row["variant"])]
            row["state"], row["review"] = rehearsal.STATES[pair["SP".index(row["arm"])]]
        families[row["family"]].append(row)
    population = {h: [] for h in stress.quotas()}
    for f in sorted(roster, key=lambda r: r["family"]):
        population[f["stratum"]].append(plan.profile(f, families[f["family"]], any_reader_alerts=0))
    return roster, rows, population


def grid_check():
    """Exercise the entire sizing rule under a deliberately impossible two-pattern requirement."""
    changed = {r["family"] for r in rehearsal.synthetic_roster()[:24]}
    capacity = stress.quotas(2)
    limits = dict(
        generation_calls=2160, initial_answer_reads=2160, answer_arbitrations=1080, other_family_cap=60
    )
    laws = sorted(PATTERNS)
    cells, worlds = v6.grid(capacity, limits, laws)
    records = []
    for i, (size, law) in enumerate(cells):
        _, _, pop = panel(PATTERNS[law], changed)
        frame = {h: group * 2 for h, group in pop.items()}
        result = plan.simulate(
            repeat((frame, False), worlds),
            capacity=capacity,
            scale=size // v6.BASE,
            worlds=worlds,
            seed=SEED + i + 1,
        )
        records.append(dict(result, alternative=law))
    numeric = v6.propose(capacity, limits, laws, [dict(r, joint_wins=r["joint_numerical"]) for r in records])
    revised = plan.propose(capacity, limits, laws, records)
    require(numeric["proposed_N_only"] == 60 and revised["proposed_N_only"] is None, "stop control drift")
    return {
        "scope": "synthetic_stop_control_not_a_real_sizing_proposal",
        "test_limits": limits,
        "cells": [
            {
                k: r[k]
                for k in (
                    "alternative",
                    "seed",
                    "families",
                    "worlds",
                    "joint_numerical",
                    "interpretations",
                    "joint_wins",
                    "endpoint_failures",
                )
            }
            for r in records
        ],
        "numerical_only_control": numeric,
        "interpretation_required": revised,
        "confirmed_N": None,
    }


def run():
    changed = {r["family"] for r in rehearsal.synthetic_roster()[:24]}
    cases, vectors = {}, {}
    for name, pattern in PATTERNS.items():
        roster, rows, population = panel(pattern, changed)
        direct = stress.evaluate(roster, rows)
        decision = handoff.interpretation(direct, any_reader_alerts=0, integrity_deviations=[])
        vectors[name] = [(p.ordinary, p.s_failures) for group in population.values() for p in group]
        census = plan.simulate([(population, False)], capacity=stress.quotas(), scale=1, worlds=1, seed=SEED)
        require(census["interpretations"][decision] == 1, "planning and final analysis disagree")
        frame = {h: group * 2 for h, group in population.items()}
        sampled = plan.simulate(
            [(frame, False)] * WORLDS, capacity=stress.quotas(2), scale=1, worlds=WORLDS, seed=SEED
        )
        cases[name] = {
            "S_then_P_by_variant": list(pattern),
            "adverse_delta": {k: round(v, 12) for k, v in direct["v2_adverse_deltas"].items()},
            "removed": direct["adverse_net_misuses_removed"],
            "both_delivery_delta_count": sum(p.both_delta_count for g in population.values() for p in g),
            "minimum_net": direct["net_qualified_repair_counts"]["minimum_net"],
            "interpretation": decision,
            "sampled_worlds": {k: sampled[k] for k in ("joint_numerical", "joint_wins", "interpretations")},
        }
    w, r = cases["withheld"], cases["replaced"]
    require(
        vectors["withheld"] == vectors["replaced"]
        and w["removed"] == r["removed"] == r["minimum_net"] == 72
        and w["minimum_net"] == 0
        and w["interpretation"] == plan.TRADE
        and r["interpretation"] == plan.FULL
        and w["sampled_worlds"]["joint_numerical"] == r["sampled_worlds"]["joint_numerical"]
        and w["sampled_worlds"]["joint_wins"] == 0 < r["sampled_worlds"]["joint_wins"],
        "matched family counterexample failed",
    )
    return {
        "scope": "nonmedical_constructed_examples_only_no_power_estimate",
        "families": len(roster),
        "changed_families": len(changed),
        "equal_six_differences_and_S_failures_in_every_family": True,
        "sampled_frame_families": 2 * len(roster),
        "sampled_families": len(roster),
        "worlds_per_pattern": WORLDS,
        "seed": SEED,
        "patterns": cases,
        "confirmed_N": None,
        "hidden_execution_allowed": False,
        "H2_supported": False,
    }

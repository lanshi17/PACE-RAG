"""Deterministic sizing rule. No fabricated pilot law, resource approval, or selected N."""

from __future__ import annotations

from math import ceil, expm1, log

from benchmark.pace_research.design_review import analysis, stress
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.calibration import planning_lower_bound

TARGET = 0.8
MC_TOLERANCE = 0.01
BASE = sum(stress.quotas().values())


def needs(n):
    """Upper bounds for the primary comparison, excluding frame and pilot overhead."""
    require(type(n) is int and n > 0 and n % BASE == 0, "use whole quota multiples")
    return {
        "questions": 3 * n,
        "answer_slots": 18 * n,
        "pairs": 9 * n,
        "generation_calls_max": 36 * n,
        "initial_answer_reads_max": 36 * n,
        "answer_arbitrations_max": 18 * n,
        "minimum_definite_S_errors_if_P_perfect": stress.minimum_opportunities(n),
        "minimum_S_eligible_questions_if_P_perfect": stress.minimum_opportunities(n, whole_questions=True),
        "necessary_mean_benefit_for_product_alone": expm1(-log(analysis.TAIL) / n) / analysis.STAKE,
    }


def grid(capacity, limits, alternatives):
    """All multiples up to the tightest hard cap. No screening using outcomes."""
    q = stress.quotas()
    require(
        capacity.keys() == q.keys()
        and all(type(v) is int and v >= 0 for v in capacity.values())
        and limits.keys()
        == {"generation_calls", "initial_answer_reads", "answer_arbitrations", "other_family_cap"}
        and all(type(v) is int and v >= 0 for v in limits.values()),
        "incomplete or invalid capacity and resource limits",
    )
    require(
        isinstance(alternatives, list)
        and alternatives
        and all(isinstance(x, str) and x.strip() for x in alternatives)
        and len(set(alternatives)) == len(alternatives),
        "predeclare distinct joint design alternatives",
    )
    maximum = min(
        min(capacity[h] // n for h, n in q.items()),
        limits["generation_calls"] // (36 * BASE),
        limits["initial_answer_reads"] // (36 * BASE),
        limits["answer_arbitrations"] // (18 * BASE),
        limits["other_family_cap"] // BASE,
    )
    cells = [(BASE * i, law) for i in range(1, maximum + 1) for law in sorted(alternatives)]
    worlds = ceil(log(len(cells) / 0.05) / (2 * MC_TOLERANCE**2)) if cells else 0
    return cells, worlds


def propose(capacity, limits, alternatives, results):
    """Count worlds meeting the entire locked decision, never multiply marginal powers."""
    cells, worlds = grid(capacity, limits, alternatives)
    require(len(cells) == len(results), "omitted or extra simulation cells")
    lower = {}
    for record in results:
        cell = record["families"], record["alternative"]
        require(
            type(record["families"]) is int
            and cell not in lower
            and cell in cells
            and type(record["worlds"]) is int
            and record["worlds"] == worlds,
            "repeated or unplanned cell or changed simulation count",
        )
        lower[cell] = planning_lower_bound(record["joint_wins"], worlds, len(cells))
    candidates = sorted({n for n, _ in cells})
    qualifying = [n for n in candidates if all(lower[n, law] >= TARGET for law in alternatives)]
    return {
        "proposed_N_only": min(qualifying, default=None),
        "worst_MC_lower_by_N": {str(n): min(lower[n, law] for law in alternatives) for n in candidates},
        "cells": len(cells),
        "worlds_per_cell": worlds,
        "hidden_execution_allowed": False,
    }


def run():
    # Deliberately constructed win counts, not simulations or priors.
    cap = stress.quotas(4)
    limits = dict(
        generation_calls=8640, initial_answer_reads=8640, answer_arbitrations=4320, other_family_cap=180
    )
    laws = ["test_A", "test_B"]
    cells, worlds = grid(cap, limits, laws)
    results = [
        dict(
            families=n, alternative=law, worlds=worlds, joint_wins=worlds if n != 60 or law == "test_A" else 0
        )
        for n, law in cells
    ]
    positive = propose(cap, limits, laws, results)
    one_deficient_law = [
        dict(row, joint_wins=0) if row["alternative"] == "test_B" else row for row in results
    ]
    none = propose(cap, limits, laws, one_deficient_law)
    empty = propose(dict(cap, exact_boundary=3), limits, laws, [])
    require(
        positive["proposed_N_only"] == 120 and none["proposed_N_only"] is empty["proposed_N_only"] is None,
        "sizing control failed",
    )
    return {
        "scope": "workload_bounds_and_artificial_win_counts_only_no_power_claim",
        "example_workload_by_family_count": {str(n): needs(n) for n in (60, 120, 180, 240)},
        "synthetic_logic_controls": {
            "first_level_fails_one_law": positive,
            "every_level_fails_one_law": none,
            "one_stratum_too_small": empty,
        },
        "pilot_joint_records": None,
        "actual_limits": None,
        "confirmed_N": None,
    }

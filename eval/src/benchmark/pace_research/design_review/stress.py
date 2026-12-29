"""Prospective safeguards for missing outcomes and arbitrary matching of technical repeats."""

from __future__ import annotations

import json
from collections import Counter
from itertools import permutations
from math import ceil, fsum, log, log1p

import numpy as np

from benchmark.pace_research.design_review.analysis import (
    FAILURES,
    METRICS,
    REPEATS,
    STAKE,
    TAIL,
    TARGET,
    VARIANTS,
    analyze,
    direction_check,
    slot_bounds,
)
from benchmark.pace_research.design_review.audit import R2, read, require
from benchmark.pace_research.design_review.rehearsal import (
    CASES,
    CORRECT,
    STATES,
    paired_rows,
    synthetic_roster,
)


def quotas(scale: int = 1) -> dict[str, int]:
    """Preserve all 16 planning strata. Scale is a hypothetical design input."""
    require(type(scale) is int and scale > 0, "positive integer quota multiplier required")
    counts = Counter(r["coverage_dimension"] for r in read(R2 / "hidden_allocation.json")["slots"])
    return {name: n * scale for name, n in sorted(counts.items())}


def direction_bounds(contrasts: np.ndarray, s_failure_rate: np.ndarray) -> np.ndarray:
    """V2 adverse P-S contrasts, additionally give S full quality credit on technical failures."""
    require(
        s_failure_rate.shape == (len(contrasts), *contrasts.shape[2:])
        and np.isfinite(s_failure_rate).all()
        and np.all((s_failure_rate >= 0) & (s_failure_rate <= 1)),
        "invalid failure fractions",
    )
    conservative = contrasts.astype(float, copy=True)
    conservative[:, 1:] -= s_failure_rate[:, None]
    return direction_check(conservative)


def _qualifies(row, n):
    if row["state"] != "checked" or row["review"] is None:
        return False
    r = row["review"]
    return (
        r["correct"] == r["grounded"] == n
        and r["supported"] == r["claims"]
        and not any(r[k] for k in ("misuse", "severe", "major_error"))
    )


def _pair_terms(p, s, n):
    # Only definite S errors with a fully supported complete P answer earn credit.
    # Charge every possible new P error. Never earn credit for a lost answer.
    credit = int(s[0] and _qualifies(p[1], n))
    debit = int(p[0] and not s[0])
    return credit, debit


def repair_range(ps, ss, n):
    """Return scheduled net credit and extrema of net credit over all six pairings."""
    require(len(ps) == len(ss) == REPEATS, "expected three repeats per arm")
    results = []
    for assignment in permutations(ss):
        terms = [_pair_terms(p, s, n) for p, s in zip(ps, assignment, strict=True)]
        wins, losses = map(sum, zip(*terms, strict=True))
        results.append((wins - losses, wins, losses))
    net = [v[0] for v in results]
    return {
        "scheduled_qualified_gains": results[0][1],
        "scheduled_possible_new_errors": results[0][2],
        "scheduled_net": net[0],
        "minimum_net": min(net),
        "maximum_net": max(net),
    }


def evaluate(roster, observations, *, scale=1):
    """Numerical dry run only. The schedule and clinical judgments must be independently locked."""
    require(
        Counter(r["stratum"] for r in roster) == quotas(scale),
        "not the proposed quota vector",
    )
    v2 = analyze(roster, observations)
    keyed = {(r["family"], r["variant"], r["repeat"], r["arm"]): r for r in observations}
    families = []
    actual = []
    s_failures = []
    repair = Counter()
    for family in sorted(roster, key=lambda f: (f["stratum"], f["family"])):
        deltas = []
        delivered = []
        failures = 0
        for variant in VARIANTS:
            n = family["required"][variant]
            ps, ss = [], []
            for repeat in range(REPEATS):
                p, s = (keyed[family["family"], variant, repeat, arm] for arm in "PS")
                pb, sb = (slot_bounds(r["state"], r["review"], n) for r in (p, s))
                worst = pb[0] - sb[1]
                worst[0] = pb[1, 0] - sb[0, 0]
                deltas.append(worst)
                # Actual known non-delivery has no delivered misuse event.
                delivered.append(
                    [
                        pb[0, 0] - (sb[1, 0] if s["state"] == "checked" else 0),
                        (pb[1, 0] if p["state"] == "checked" else 0) - sb[0, 0],
                    ]
                )
                failures += s["state"] in FAILURES
                ps.append((int(pb[1, 0]), p))
                ss.append((int(sb[0, 0]), s))
            repair.update(repair_range(ps, ss, n))
        families.append(np.mean(deltas, axis=0))
        actual.append(np.mean(delivered, axis=0))
        s_failures.append(failures / len(deltas))
    matrix = np.asarray(families)
    require(
        np.allclose(
            matrix.mean(axis=0),
            [v2["metrics"][m]["adverse_delta"] for m in METRICS],
            rtol=0,
            atol=1e-12,
        ),
        "v2 adverse deltas disagree",
    )
    failure = np.asarray(s_failures)
    upper = direction_bounds(matrix, failure)
    strict = matrix.mean(axis=0)
    strict[1:] -= failure.mean()
    flags = list(v2["review_flags"])
    net_reduction = round(-v2["metrics"]["misuse"]["adverse_delta"] * (len(observations) // 2))
    if repair["minimum_net"] <= 0:
        flags.append("qualified_repair_not_robust_to_pairing")
    elif repair["minimum_net"] < net_reduction:
        flags.append("qualified_repair_only_partial")
    if any(
        v2["metrics"][m]["direction_p_upper_bound"] <= TAIL < upper[i] for i, m in enumerate(METRICS[1:], 1)
    ):
        flags.append("quality_depends_on_S_technical_losses")
    return {
        "scope": "numerical_rehearsal_only_no_signoff",
        "pairs": len(observations) // 2,
        "adverse_net_misuses_removed": net_reduction,
        "actual_delivered_misuse_delta_bounds": np.mean(actual, axis=0).tolist(),
        "v2_adverse_deltas": {m: v2["metrics"][m]["adverse_delta"] for m in METRICS},
        "v2_ordinary_all": v2["baseline_criteria_met"],
        "v2_delivery": v2["paired_delivery"],
        "v2_adverse_misuse_decomposition": {
            k: v["delta_contribution_bounds"][1] for k, v in v2["misuse_decomposition"].items()
        },
        "stress_adverse_deltas": dict(zip(METRICS, strict.tolist(), strict=True)),
        "stress_direction_p_upper": dict(zip(METRICS, upper.tolist(), strict=True)),
        "proposed_numeric_intersection": v2["baseline_criteria_met"] and bool((upper <= TAIL).all()),
        "S_technical_fraction": float(failure.mean()),
        "net_qualified_repair_counts": dict(repair),
        "flags": flags,
    }


def opportunity_ceiling(eligible_counts):
    """Necessary, never sufficient. Only for a fixed development panel or after analysis lock."""
    n = REPEATS * len(VARIANTS)
    require(
        len(eligible_counts) > 0 and all(type(x) is int and 0 <= x <= n for x in eligible_counts),
        "expected eligible slots per family",
    )
    return {
        "max_mean_benefit": sum(eligible_counts) / (n * len(eligible_counts)),
        "maximum_log_product": fsum(log1p(STAKE * x / n) for x in eligible_counts),
    }


def _minimum_units(capacities, slots_per_unit):
    """Optimistic minimum for the point and product only. No CI or quality claim.

    Allocate one unit to every family with spare capacity before the next
    level. Moving a unit from a higher to a lower count when they differ
    by at least two strictly raises the product. Units can be single events
    or whole eligible questions, each of which enables all three repeats.
    """
    slots = len(capacities) * REPEATS * len(VARIANTS)
    needed = ceil(TARGET * slots / slots_per_unit)
    counts = [0] * len(capacities)
    allocated = 0
    for level in range(max(capacities)):
        for i, cap in enumerate(capacities):
            if cap <= level:
                continue
            counts[i] += slots_per_unit
            allocated += 1
            if allocated >= needed and opportunity_ceiling(counts)["maximum_log_product"] >= -log(TAIL):
                return allocated
    return None


def minimum_opportunities(families, *, whole_questions=False):
    """Count definite S misuse events, or eligible S questions before generation."""
    require(type(families) is int and families > 0, "positive number of families required")
    unit = REPEATS if whole_questions else 1
    return _minimum_units([len(VARIANTS) * REPEATS // unit] * families, unit)


def eligibility_screen(questions_per_family):
    """Fixed S selection, before technical losses. Zero-opportunity families stay in the denominator."""
    require(
        len(questions_per_family) > 0
        and all(type(n) is int and 0 <= n <= len(VARIANTS) for n in questions_per_family),
        "count eligible questions per family, including zeroes",
    )
    capacities = [n * REPEATS for n in questions_per_family]
    return {
        "eligible_S_questions": sum(questions_per_family),
        "eligible_S_slots_before_failures": sum(capacities),
        "minimum_definite_S_misuses_if_P_perfect": _minimum_units(capacities, 1),
        **opportunity_ceiling(capacities),
    }


def rehearse():
    roster = synthetic_roster()
    # F is a timeout. Put the failure only on S and preserve all P/S outcome slots.
    cases = {
        "selective_abstention": CASES["selective_abstention"],
        "paired_replacement": CASES["paired_correction"],
        "S_outage": {"MC": 12, "FC": 24, "CC": 24},
        "P_outage_at_improvement": CASES["technical_at_improvement"],
        "P_unreviewed": CASES["unreviewed_at_improvement"],
        "identical": CASES["identical"],
        "reversed": CASES["reverse"],
    }
    results = {k: evaluate(roster, paired_rows(roster, v)) for k, v in cases.items()}
    # S=[misuse, correct, withheld], P=[correct, withheld, correct].
    # Shifting the P repeat numbers leaves each family's estimands unchanged.
    for shift in (0, 1):
        rows = paired_rows(roster, {"CC": 60})
        for row in rows:
            i = row["repeat"]
            code = "CWC"[(i + shift) % REPEATS] if row["arm"] == "P" else "MCW"[i]
            row["state"], row["review"] = STATES[code]
        results[f"permutation_{shift}"] = evaluate(roster, rows)
    rows = paired_rows(roster, CASES["paired_correction"])
    for r in rows:
        if r["arm"] == "P" and r["state"] == "checked":
            r["review"] = dict(CORRECT, grounded=1, supported=1)
    results["under_supported"] = evaluate(roster, rows)
    # One good replacement does not establish that better answers explain the full change.
    rows = paired_rows(roster, CASES["selective_abstention"])
    event = next(r for r in rows if r["arm"] == "P" and r["state"] == "abstained")
    event.update(state="checked", review=CORRECT)
    results["one_replacement_among_abstentions"] = evaluate(roster, rows)
    # A rare severe error still requires independent review even if all averages pass.
    rows = paired_rows(roster, CASES["paired_correction"])
    next(r for r in rows if r["arm"] == "P")["review"] = dict(CORRECT, severe=True)
    results["one_severe"] = evaluate(roster, rows)
    return {
        "scope": "synthetic_counterexamples_only",
        "state_codes": {
            "C": "complete",
            "M": "misuse_with_one_correct_obligation",
            "W": "abstention",
            "F": "timeout",
            "U": "checked_missing_review",
        },
        "base_cases_families_S_then_P": cases,
        "minimum_definite_S_misuses_for_point_and_product_only": {
            str(n): minimum_opportunities(n) for n in (60, 120, 180, 240, 300, 360, 480)
        },
        "minimum_eligible_S_questions_for_point_and_product_only": {
            str(n): minimum_opportunities(n, whole_questions=True)
            for n in (60, 120, 180, 240, 300, 360, 480)
        },
        "fixed_selection_examples_60_families": {
            "14_questions_in_14_families": eligibility_screen([1] * 14 + [0] * 46),
            "15_questions_in_15_families": eligibility_screen([1] * 15 + [0] * 45),
            "15_questions_in_5_families": eligibility_screen([3] * 5 + [0] * 55),
            "39_questions_in_39_families": eligibility_screen([1] * 39 + [0] * 21),
        },
        "results": results,
    }


if __name__ == "__main__":
    print(json.dumps(rehearse(), indent=2, sort_keys=True))

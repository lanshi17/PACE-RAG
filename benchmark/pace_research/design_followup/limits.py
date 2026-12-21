"""Exact planning counterexample to treating larger N as a remedy for every paired law."""

from __future__ import annotations

import json
from math import exp, fsum, log, log1p

from benchmark.pace_research.design_review import analysis as a
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.calibration import CODES
from benchmark.pace_research.design_review.stress import quotas

# Each independent family repeats one pair in all nine positions. WW and WC
# are the neither and P-only gates. The remaining 24% have both calls.
LAWS = {
    "shared_misuse": {"WW": 56, "WC": 20, "MC": 6, "MM": 6, "CC": 12},
    "disjoint_misuse": {"WW": 56, "WC": 20, "MC": 12, "CM": 6, "CC": 6},
}
POWER = 0.25


def _binomial(n, p):
    """Recursion at small n and small p for these particular two laws."""
    require(0 <= p < 0.5 and 0 <= n <= 480, "outside enumerated comparison")
    mass = (1 - p) ** n
    yield mass
    for i in range(n):
        mass *= (n - i) * p / ((i + 1) * (1 - p))
        yield mass


def event_ceiling(n, table):
    """Enumerate the trinomial law of favorable, adverse and tied families."""
    plus, minus = table["MC"] / 100, table.get("CM", 0) / 100
    terms = []
    for y, py in enumerate(_binomial(n, minus)):
        if not py:
            continue
        for x, px in enumerate(_binomial(n - y, plus / (1 - minus))):
            if (x - y) / n + a.EPS < a.TARGET:
                continue
            if x * log1p(a.STAKE) + y * log1p(-a.STAKE) >= -log(a.TAIL):
                terms.append(px * py)
    return fsum(terms)


def summarize(table):
    require(
        sum(table.values()) == 100
        and all(type(n) is int and n > 0 for n in table.values()),
        "invalid family law",
    )
    marginals = {}
    for i, side in enumerate("SP"):
        marginals[side] = [
            round(
                fsum(n * float(CODES[pair[i]][j]) / 100 for pair, n in table.items()),
                12,
            )
            for j in range(len(a.METRICS))
        ]
    delta = [
        round(p - s, 12) for p, s in zip(marginals["P"], marginals["S"], strict=True)
    ]
    log_factors = {
        k: log1p(a.STAKE * float(CODES[k[0]][0] - CODES[k[1]][0])) for k in table
    }
    growth = fsum(n * log_factors[k] / 100 for k, n in table.items())
    moment = fsum(n * exp(POWER * log_factors[k]) / 100 for k, n in table.items())
    # Markov applied to T**POWER. Not a new test, and no adaptive stake.
    ceiling = {
        str(n): min(1.0, exp(n * log(moment) + POWER * log(a.TAIL)))
        for n in (sum(quotas(k).values()) for k in (1, 4, 8))
    }
    numeric = {key: event_ceiling(int(key), table) for key in ceiling}
    require(
        all(numeric[k] <= ceiling[k] + a.EPS for k in ceiling),
        "probability bound failed",
    )
    return {
        "family_percent_S_then_P": table,
        "means": marginals,
        "P_minus_S": delta,
        "expected_log_misuse_factor": growth,
        "moment": moment,
        "joint_upper_bounds": ceiling,
        "probability_misuse_point_and_product_only": numeric,
        "all_positive_N_upper_bound": a.TAIL**POWER if moment <= 1 else 1.0,
    }


def run():
    laws = {key: summarize(value) for key, value in LAWS.items()}
    first, second = laws.values()
    require(
        first["means"] == second["means"]
        and first["expected_log_misuse_factor"] > 0
        and second["expected_log_misuse_factor"] < 0
        and second["moment"] < 1,
        "matched counterexample drift",
    )
    return {
        "scope": "artificial_independent_family_laws_only_identical_nine_positions_within_family",
        "metrics": list(a.METRICS),
        "stake": a.STAKE,
        "threshold": 1 / a.TAIL,
        "fractional_power_for_probability_bound": POWER,
        "scenarios": laws,
        "decision_rule_changed": False,
        "confirmed_N": None,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

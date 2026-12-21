"""Prospective, private pilot planning. Inputs must precede the hidden draw. No automatic sign-off."""

from __future__ import annotations

from collections import Counter
from itertools import product
from math import isfinite

import numpy as np

from benchmark.pace_research.design_review.analysis import (
    FAILURES,
    REPEATS,
    TAIL,
    VARIANTS,
    bootstrap_weights,
    criteria,
    intervals,
    roster_index,
    slot_bounds,
)
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.calibration import BATCH, planning_lower_bound
from benchmark.pace_research.design_review.stress import direction_bounds, quotas


def pilot_blocks(roster, observations):
    """Retain complete paired family profiles, including failures and missing reviews.

    One profile per independent family, never per answer. No implicit borrowing
    from an unobserved stratum. This only models the supplied empirical law.
    """
    families = roster_index(roster)
    keyed = {}
    for r in observations:
        key = r["family"], r["variant"], r["repeat"], r["arm"]
        require(type(r["repeat"]) is int and key not in keyed, "duplicate or invalid pilot slot")
        require(r["state"] != "not_run", "incomplete pilot execution")
        keyed[key] = r
    require(set(keyed) == set(product(families, VARIANTS, range(REPEATS), "PS")), "pilot roster mismatch")
    blocks = {k: [] for k in quotas()}
    for f in sorted(families):
        row = families[f]
        require(row["stratum"] in blocks, "unknown pilot stratum")
        paired = []
        for v, rep in product(VARIANTS, range(REPEATS)):
            p, s = (keyed[f, v, rep, arm] for arm in "PS")
            pb, sb = (slot_bounds(x["state"], x["review"], row["required"][v]) for x in (p, s))
            paired.append([pb[1, 0] - sb[0, 0], *(pb[0, 1:] - sb[1, 1:]), float(s["state"] in FAILURES)])
        blocks[row["stratum"]].append(np.mean(paired, axis=0))
    return blocks


def pilot_simulation(blocks, scale, *, worlds, seed):
    """Plug-in diagnostic only. Pilot sampling uncertainty requires additional design scenarios."""
    sizes = quotas(scale)
    require(
        blocks.keys() == sizes.keys() and all(len(b) >= 2 for b in blocks.values()),
        "cannot resample absent or singleton pilot strata",
    )
    require(
        type(worlds) is int and worlds > 0 and type(seed) is int and seed >= 0, "invalid simulation plan"
    )
    rng = np.random.default_rng(seed)
    weights = bootstrap_weights(list(sizes.values()))
    wins = 0
    for start in range(0, worlds, BATCH):
        b = min(BATCH, worlds - start)
        sample = np.concatenate(
            [np.asarray(blocks[k])[rng.integers(len(blocks[k]), size=(n, b))] for k, n in sizes.items()],
            axis=0,
        )
        d = sample[:, :, :-1].transpose(0, 2, 1)
        passed = criteria(*intervals(d, weights)) & (direction_bounds(d, sample[:, :, -1]) <= TAIL)
        wins += int(passed.all(axis=0).sum())
    return {"N": sum(sizes.values()), "worlds": worlds, "wins": wins}


def _nonnegative(v):
    return type(v) in (float, int) and isfinite(v) and v >= 0


def assess_grid(scales, scenarios, trials, *, capacity, budget):
    """Use all prespecified alternatives and capacities. Null calibration is assessed separately."""
    require(
        scales
        and scenarios
        and all(type(s) is int and s > 0 for s in scales)
        and all(isinstance(s, str) and s.strip() for s in scenarios)
        and len(set(scales)) == len(scales)
        and len(set(scenarios)) == len(scenarios),
        "missing or duplicate design alternatives",
    )
    expected = set(product([sum(quotas(s).values()) for s in scales], scenarios))
    require(Counter((x["N"], x["scenario"]) for x in trials) == Counter(expected), "incomplete grid")
    require(
        set(capacity) == set(quotas()) and all(type(v) is int and v >= 0 for v in capacity.values()),
        "expected independent eligible component counts by stratum",
    )
    require(
        budget
        and all(
            set(v) == {"fixed", "per_family", "limit"} and all(_nonnegative(x) for x in v.values())
            for v in budget.values()
        ),
        "supply measured costs, reserves and resource ceilings",
    )
    results, candidate = [], None
    for s in sorted(scales):
        counts = quotas(s)
        n = sum(counts.values())
        deficit = {k: v - capacity[k] for k, v in counts.items() if capacity[k] < v}
        exceeded = [k for k, v in budget.items() if v["fixed"] + n * v["per_family"] > v["limit"]]
        lower = {
            x["scenario"]: planning_lower_bound(x["wins"], x["worlds"], len(expected))
            for x in trials
            if x["N"] == n
        }
        if candidate is None and not deficit and not exceeded and min(lower.values()) >= 0.8:
            candidate = n
        results.append(
            {
                "N": n,
                "short_by_stratum": deficit,
                "over_budget": sorted(exceeded),
                "conditional_MC_lower": lower,
            }
        )
    return {
        "candidate_for_statistical_review_only": candidate,
        "grid": results,
        "hidden_execution_allowed": False,
        "confirmed_N": None,
    }

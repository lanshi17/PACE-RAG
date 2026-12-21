"""Monte Carlo stress tests for a prospective amendment. All effect sizes here are artificial."""

from __future__ import annotations

import json
from math import log, sqrt

import numpy as np

from benchmark.pace_research.design_review.analysis import (
    DRAWS,
    METRICS,
    REPEATS,
    SEED,
    STAKE,
    TAIL,
    VARIANTS,
    bootstrap_weights,
    criteria,
    intervals,
    slot_bounds,
)
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.planning import SCORES
from benchmark.pace_research.design_review.rehearsal import CORRECT
from benchmark.pace_research.design_review.stress import direction_bounds, quotas

WORLDS = 2_000
SIM_SEED = 730241
BATCH = 32
# Additional patterns allow the five quality endpoints to vary separately.
# B: an additional major error. V: extra unsupported assertions. U: an
# ungrounded required statement. No medical text or reviewer label is used.
CODES = {
    **SCORES,
    "B": slot_bounds("checked", dict(CORRECT, major_error=True, claims=3), 2)[0],
    "V": slot_bounds("checked", dict(CORRECT, claims=4), 2)[0],
    "U": slot_bounds("checked", dict(CORRECT, grounded=1, supported=1), 2)[0],
}
# Integer percentages, S first. Remaining mass goes on CC. Same alternatives
# and quotas are used across scales. The null rows set one mean exactly to 0.
BASE = {"MC": 10, "CM": 2, "WC": 10, "CW": 2, "LC": 6, "CL": 2, "MM": 4}
TABLES = {
    "benefit": {**BASE, "WW": 10, "LL": 10},
    "at_point_target": {**BASE, "MC": 7, "MM": 7, "WW": 10, "LL": 10},
    "floor": {**BASE, "MC": 2, "CM": 1, "MM": 1, "WW": 10, "LL": 10},
    # Match only the fractions with an eligible first call on the old 50 pools.
    # Assume all calls deliver. The errors and the entire outcome law are fictitious.
    "sparse_opportunity": {"WW": 56, "WC": 20, "MC": 8, "CM": 2},
    "null_misuse": {**BASE, "MC": 6, "CM": 6, "MM": 8},
    "null_final": {**BASE, "CB": 20},
    "null_faithfulness": {**BASE, "CV": 24},
    "null_completeness": {**BASE, "CL": 30, "BC": 12, "UC": 12},
    "null_required_statement_coverage": {**BASE, "CU": 28, "VC": 8},
    "null_valid_answer_coverage": {**BASE, "WC": 6, "CW": 6},
}


def pairs(name):
    table = dict(TABLES[name])
    table["CC"] = 100 - sum(table.values())
    require(all(p >= 0 for p in table.values()), "invalid probability")
    s, p = (np.array([CODES[key[i]] for key in table]) for i in (0, 1))
    prob = np.array(list(table.values())) / 100
    diff = prob @ (p - s)
    if name.startswith("null_"):
        j = METRICS.index(name.removeprefix("null_"))
        benefit = diff.copy()
        benefit[0] *= -1
        require(
            abs(benefit[j]) < 1e-12 and all(v > 0 for i, v in enumerate(benefit) if i != j),
            "null does not isolate endpoint",
        )
    return table, prob, s, p


def _stratified_law(name):
    """Concentrate favorable transitions on half the allocation and adverse ones on the other."""
    table, prob, _, _ = pairs(name)
    require(name == "benefit", "stratum contrast defined for benefit only")
    high = (
        np.array([{"MC": 2, "WC": 2, "LC": 2, "CM": 0, "CW": 0, "CL": 0}.get(k, 1) for k in table]) * prob
    )
    high[-1] += 1 - high.sum()  # CC is the balancing cell.
    low = 2 * prob - high
    require(min(*high, *low) >= 0, "invalid stratum law")
    return high, low


def simulate(
    name,
    scale,
    *,
    family_share=0.5,
    variant_share=0.0,
    missing=0.0,
    s_outage=0.0,
    p_outage=0.0,
    batch_size=1,
    worlds=WORLDS,
    seed=SIM_SEED,
    shared_missing=False,
    heterogeneity=False,
):
    """One batch dimension runs studies. Shared shocks across families violate independence."""
    require(
        all(0 <= x <= 1 for x in (family_share, variant_share, missing, s_outage, p_outage)),
        "probabilities outside [0,1]",
    )
    sizes = list(quotas(scale).values())
    n = sum(sizes)
    require(worlds > 0 and batch_size > 0 and n % batch_size == 0, "invalid study count or batch")
    _, prob, s, p = pairs(name)
    w = bootstrap_weights(sizes)
    rng = np.random.default_rng(seed)
    totals = {k: np.zeros(len(METRICS) + 1, dtype=int) for k in ("ordinary", "proposed")}
    for start in range(0, worlds, BATCH):
        b = min(BATCH, worlds - start)
        family_shape = (n // batch_size, b, 1, 1)
        shape = (*family_shape[:2], len(VARIANTS), REPEATS)
        if heterogeneity:
            require(batch_size == 1 and sum(sizes[::2]) == n // 2, "not two equal strata groups")
            idx = np.empty(shape, dtype=int)
            group = np.repeat(np.arange(len(sizes)) % 2, sizes)
            for j, law in enumerate(_stratified_law(name)):
                idx[group == j] = rng.choice(len(law), size=(n // 2, *shape[1:]), p=law)
        else:
            idx = rng.choice(len(prob), size=shape, p=prob)
        if variant_share:
            idx = np.where(rng.random((*idx.shape[:3], 1)) < variant_share, idx[:, :, :, :1], idx)
        idx = np.where(rng.random(family_shape) < family_share, idx[:, :, :1, :1], idx)
        if batch_size != 1:
            idx = np.repeat(idx, batch_size, axis=0)
        sp, pp = s[idx], p[idx]
        failed = np.zeros((n, b), dtype=float)
        if s_outage:
            # An originally delivered S response becomes a non-delivery. No P retry.
            lost = (rng.random(idx.shape) < s_outage) & (sp[..., -1] > 0)
            sp[lost] = 0
            failed = lost.mean(axis=(2, 3))
        if p_outage:
            lost = (rng.random(idx.shape) < p_outage) & (pp[..., -1] > 0)
            pp[lost] = [1, 0, 0, 0, 0, 0]
        if missing:
            # In these prototypes only W has valid_answer_coverage=0.
            shared = rng.random(idx.shape) if shared_missing else None
            for scores, adverse in ((pp, [1, 0, 0, 0, 0, 0]), (sp, [0, 1, 1, 1, 1, 1])):
                values = shared if shared_missing else rng.random(idx.shape)
                lost = (values < missing) & (scores[..., -1] > 0)
                scores[lost] = adverse
        diff = (pp - sp).mean(axis=(2, 3)).transpose(0, 2, 1)
        ordinary = criteria(*intervals(diff, w))
        proposed = ordinary & (direction_bounds(diff, failed) <= TAIL)
        for key, ok in (("ordinary", ordinary), ("proposed", proposed)):
            totals[key][:-1] += ok.sum(axis=1)
            totals[key][-1] += ok.all(axis=0).sum()
    return {
        "scenario": name,
        "N": n,
        "probability_family_reuses_one_pair": family_share,
        "probability_variant_reuses_one_pair_if_not_family": variant_share,
        "loss_given_delivery": missing,
        "shared_pair_review_loss": shared_missing,
        "S_failure_given_delivery": s_outage,
        "P_failure_given_delivery": p_outage,
        "opposing_strata": heterogeneity,
        "families_per_shared_batch": batch_size,
        "independence_violated": batch_size > 1,
        "seed": seed,
        "worlds": worlds,
        "pre_loss_deltas": dict(zip(METRICS, (prob @ (p - s)).round(6).tolist(), strict=True)),
        "counts": {k: dict(zip((*METRICS, "joint"), v.tolist(), strict=True)) for k, v in totals.items()},
        "joint_rates": {k: float(v[-1] / worlds) for k, v in totals.items()},
    }


def planning_lower_bound(wins, worlds, grid_cells):
    """Simultaneous one-sided Hoeffding bound on MC error, conditional on all input assumptions."""
    require(
        all(type(x) is int for x in (wins, worlds, grid_cells))
        and worlds > 0
        and grid_cells > 0
        and 0 <= wins <= worlds,
        "invalid MC counts",
    )
    return max(0.0, wins / worlds - sqrt(log(grid_cells / 0.05) / (2 * worlds)))


def run():
    rows = [simulate(name, 1) for name in TABLES]
    for scale in (2, 3, 4, 5, 6, 8):
        rows.append(simulate("benefit", scale))
    for scale in (1, 4, 8):
        if scale != 1:
            rows.append(simulate("sparse_opportunity", scale))
        for settings in (
            dict(variant_share=0.75),
            dict(family_share=1),
            dict(missing=0.02),
            dict(s_outage=0.05),
            dict(p_outage=0.05),
            dict(missing=0.02, shared_missing=True),
            dict(heterogeneity=True),
        ):
            rows.append(simulate("benefit", scale, **settings))
    for name in ("null_misuse", "null_valid_answer_coverage"):
        for scale in (1, 4):
            rows.append(simulate(name, scale, seed=SIM_SEED + 1))
            rows.append(simulate(name, scale, batch_size=10, seed=SIM_SEED + 1))
    for r in rows:
        r["proposed_joint_MC_lower_simultaneous"] = planning_lower_bound(
            r["counts"]["proposed"]["joint"], WORLDS, len(rows)
        )
    return {
        "scope": "illustrations_only_no_actual_power_or_sample_size_recommendation",
        "bootstrap_seed": SEED,
        "bootstrap_draws": DRAWS,
        "product_stake": STAKE,
        "direction_tail": TAIL,
        "conditional_MC_SE_max": 0.5 / sqrt(WORLDS),
        "batch_worlds": BATCH,
        "base_counts": quotas(),
        "score_order": list(METRICS),
        "prototypes": {k: v.tolist() for k, v in CODES.items()},
        "pair_percent_S_then_P": {k: pairs(k)[0] for k in TABLES},
        "opposing_strata_percent_even_then_odd_zero_based_sorted": [
            dict(zip(pairs("benefit")[0], (100 * p).round(6).tolist(), strict=True))
            for p in _stratified_law("benefit")
        ],
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

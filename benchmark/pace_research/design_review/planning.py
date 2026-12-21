"""Hypothetical joint decision sensitivity. No observed event rates, patient data or expert gold."""

from __future__ import annotations

import argparse
import json
from collections import Counter

import numpy as np

from benchmark.pace_research.design_review.analysis import (
    DRAWS,
    METRICS,
    SEED,
    STAKE,
    TAIL,
    bootstrap_weights,
    criteria,
    direction_check,
    intervals,
    slot_bounds,
)
from benchmark.pace_research.design_review.audit import R2, read

TRIALS = 2000
BATCH = 40
SIM_SEED = 20261220
CHECK_SEED = 824371


def prototype(correct: int, misuse: bool = False) -> np.ndarray:
    return slot_bounds(
        "checked",
        {
            "misuse": misuse,
            "major_error": misuse,
            "severe": False,
            "correct": correct,
            "grounded": correct,
            "claims": 2,
            "supported": 1 if misuse else 2,
        },
        2,
    )[0]


# Complete, partially complete, misuse and withheld. Codes are S first, P second.
SCORES = {
    "C": prototype(2),
    "L": prototype(1),
    "M": prototype(1, True),
    "W": slot_bounds("abstained", None, 2)[0],
}
DEFAULT = {"MC": 10, "CM": 2, "WC": 10, "CW": 2, "LC": 6, "CL": 2}
SCENARIOS = {
    "floor": (3, {**DEFAULT, "MC": 2, "CM": 1}),
    "withhold_instead": (14, {"MW": 8}),
    "minus5_coverage_identical": (14, {"MC": 7, "CM": 2}),
    "minus8_coverage_null": (14, {**DEFAULT, "WC": 6, "CW": 6}),
    "no_misuse_effect": (14, {**DEFAULT, "MC": 5, "CM": 5}),
    "minus5_all_guards_improve": (14, {**DEFAULT, "MC": 7, "CM": 2}),
    "minus8_all_guards_improve": (14, DEFAULT),
}


def distribution(name: str) -> dict[str, float]:
    misuse, moves = SCENARIOS[name]
    table = dict(moves)
    for state, share in {"M": misuse, "W": 20, "L": 16, "C": 64 - misuse}.items():
        table[state * 2] = share - sum(v for key, v in moves.items() if key[0] == state)
    if min(table.values()) < 0 or sum(table.values()) != 100:
        raise ValueError("invalid hypothetical pair distribution")
    return {k: v / 100 for k, v in sorted(table.items())}


def simulate(
    name: str,
    sizes: list[int],
    rho: float,
    missing: float,
    *,
    trials: int = TRIALS,
    raw: bool = False,
    seed: int = SIM_SEED,
) -> dict:
    """With probability rho all nine entries of a family share one pair, otherwise draw nine."""
    rng = np.random.default_rng(seed)
    table = distribution(name)
    s = np.array([SCORES[key[0]] for key in table])
    p = np.array([SCORES[key[1]] for key in table])
    prob = np.array(list(table.values()))
    weights = bootstrap_weights(sizes)
    corrected = bootstrap_weights(sizes, corrected=True) if not raw else None
    n = sum(sizes)
    counts = np.zeros(len(METRICS), dtype=int)
    corrected_counts = np.zeros_like(counts)
    corrected_joint = 0
    joint = 0
    half_widths = []
    for start in range(0, trials, BATCH):
        b = min(trials - start, BATCH)
        idx = rng.choice(len(prob), size=(n, b, 9), p=prob)
        idx = np.where(rng.random((n, b, 1)) < rho, idx[:, :, :1], idx)
        dp, ds = p[idx], s[idx]
        if missing:
            # Independent missing expert adjudications on delivered responses only.
            for scores, conservative in [(dp, [1, 0, 0, 0, 0, 0]), (ds, [0, 1, 1, 1, 1, 1])]:
                lost = (rng.random(idx.shape) < missing) & (scores[..., -1] > 0)
                scores[lost] = conservative
        deltas = (dp - ds).mean(axis=2).transpose(0, 2, 1)
        point, lo, hi = intervals(deltas, weights)
        ok = criteria(point, lo, hi)
        if corrected is not None:
            rescaled = criteria(*intervals(deltas, corrected))
            corrected_counts += rescaled.sum(axis=1)
            corrected_joint += int(rescaled.all(axis=0).sum())
            ok &= rescaled & (direction_check(deltas) <= TAIL)
        counts += ok.sum(axis=1)
        joint += int(ok.all(axis=0).sum())
        half_widths.extend((hi[0] - lo[0]) / 2)
    result = {
        "scenario": name,
        "families": n,
        "rho_before_missing": rho,
        "missing_per_delivered_arm": missing,
        "true_deltas_before_missing": dict(zip(METRICS, (prob @ (p - s)).round(6).tolist(), strict=True)),
        "S_misuse": round(float(prob @ s[:, 0]), 6),
        "misuse_discordance": round(float(prob @ abs(p[:, 0] - s[:, 0])), 6),
        "criterion_rates": dict(zip(METRICS, (counts / trials).tolist(), strict=True)),
        "joint_count": joint,
        "joint_rate": joint / trials,
        "median_adverse_misuse_ci_half_width": round(float(np.median(half_widths)), 6),
    }
    if not raw:
        result["rescaled_only_rates"] = dict(zip(METRICS, (corrected_counts / trials).tolist(), strict=True))
        result["rescaled_only_joint_rate"] = corrected_joint / trials
    return result


def run(*, raw: bool = False) -> dict:
    slots = read(R2 / "hidden_allocation.json")["slots"]
    sizes = Counter(slot["coverage_dimension"] for slot in slots)
    base = [sizes[k] for k in sorted(sizes)]
    best_case = "minus8_all_guards_improve"
    rows = [simulate(name, base, 0.5, 0, raw=raw) for name in SCENARIOS]
    for scale in (1, 2, 4):
        for rho, missing in [(0, 0), (0.5, 0), (1, 0), (0.5, 0.02)]:
            if scale == 1 and rho == 0.5 and missing == 0:
                continue
            rows.append(simulate(best_case, [scale * n for n in base], rho, missing, raw=raw))
    result = {
        "status": "hypothetical_sensitivity_only_not_a_sample_size_recommendation",
        "scores": {k: v.tolist() for k, v in SCORES.items()},
        "score_order": list(METRICS),
        "pair_probabilities_S_then_P": {name: distribution(name) for name in SCENARIOS},
        "base_substrata": sizes,
        "worlds_per_row": TRIALS,
        "simulation_seed": SIM_SEED,
        "bootstrap_draws_per_world": DRAWS,
        "bootstrap_seed": SEED,
        "max_conditional_mc_se": round(0.5 / TRIALS**0.5, 6),
        "rows": rows,
    }
    if not raw:
        result["decision"] = {"requires_original_and_rescaled": True, "stake": STAKE, "tail": TAIL}
        result["boundary_check_seed"] = CHECK_SEED
        result["boundary_checks"] = [
            simulate(name, [scale * n for n in base], 0.5, 0, seed=CHECK_SEED)
            for name in ("minus8_coverage_null", "no_misuse_effect")
            for scale in (1, 2, 4)
        ]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--raw", action="store_true", help="Reproduce the initial percentile-only diagnostic."
    )
    print(json.dumps(run(raw=parser.parse_args().raw), indent=2, sort_keys=True))

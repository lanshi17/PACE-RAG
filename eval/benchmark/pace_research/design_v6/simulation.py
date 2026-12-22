"""Finite-frame numerical rehearsal. No modeled treatment effect or pilot estimate is supplied."""

from __future__ import annotations

from itertools import groupby
from random import Random

import numpy as np

from benchmark.pace_research.design_review import analysis as a, stress
from benchmark.pace_research.design_review.audit import require

SEED = 2026122107
WORLDS = 128


def simulate(populations, *, capacity, scale, worlds, seed):
    """Each world supplies (stratum -> M_h x 7 profiles in fixed ID order, global pause).

    First six columns match feasibility.pilot_blocks, last is the S failure fraction.
    Freeze the generating law and its own independent random stream externally.
    This function samples without replacement within each supplied population.
    """
    q = stress.quotas(scale)
    require(
        capacity.keys() == q.keys()
        and all(type(capacity[h]) is int and capacity[h] >= n for h, n in q.items())
        and type(seed) is int
        and seed >= 0
        and type(worlds) is int
        and worlds > 0,
        "invalid simulation plan or inadequate frame",
    )
    rng = Random(seed)
    weights = a.bootstrap_weights(list(q.values()))
    outcomes, permitted, widths = [], [], []
    batch = []
    for i, (population, pause) in enumerate(populations):
        require(i < worlds and type(pause) is bool and population.keys() == q.keys(), "unplanned world")
        sample = []
        for h, n in q.items():
            profiles = np.asarray(population[h], dtype=float)
            require(
                profiles.shape == (capacity[h], len(a.METRICS) + 1)
                and np.isfinite(profiles).all()
                and (abs(profiles) <= 1 + a.EPS).all()
                and (profiles[:, -1] >= 0).all()
                and (profiles[:, -1] <= 1).all()
                and (profiles[:, 1:-1] - profiles[:, -1:] >= -1 - a.EPS).all(),
                "invalid family or S technical failure profile",
            )
            indices = sorted(rng.sample(range(capacity[h]), n))
            sample.extend(profiles[indices])
        batch.append(sample)
        permitted.append(not pause)
        if len(batch) == 16 or i + 1 == worlds:
            x = np.asarray(batch).transpose(1, 2, 0)
            d = x[:, :-1, :]
            point, lo, hi = a.intervals(d, weights)
            passed = a.criteria(point, lo, hi) & (stress.direction_bounds(d, x[:, -1, :]) <= a.TAIL)
            outcomes.extend(passed.T.tolist())
            widths.extend((hi - lo).T.tolist())
            batch.clear()
    require(len(outcomes) == worlds, "missing simulation worlds")
    joint = np.asarray(outcomes).all(axis=1)
    return {
        "families": sum(q.values()),
        "worlds": worlds,
        "joint_numerical": int(joint.sum()),
        "joint_wins": int((joint & permitted).sum()),
        "integrity_pauses": permitted.count(False),
        "endpoint_failures": dict(
            zip(a.METRICS, (worlds - np.asarray(outcomes).sum(axis=0)).tolist(), strict=True)
        ),
        "width_quantiles_10_50_90": dict(
            zip(a.METRICS, np.percentile(widths, [10, 50, 90], axis=0).T.tolist(), strict=True)
        ),
    }


def _profile(pairs):
    """Nine stipulated pairs in S then P order, with one required obligation."""
    correct = dict(
        correct=1, grounded=1, claims=1, supported=1, misuse=False, major_error=False, severe=False
    )
    error = dict(correct, correct=0, grounded=0, supported=0, misuse=True)
    codes = {
        "C": ("checked", correct),
        "M": ("checked", error),
        "U": ("checked", None),
        "F": ("timeout", None),
        "W": ("abstained", None),
    }
    require(len(pairs) == 9, "incomplete synthetic family")
    rows = []
    for s, p in pairs:
        pb, sb = (a.slot_bounds(*codes[k], 1) for k in (p, s))
        rows.append([pb[1, 0] - sb[0, 0], *(pb[0, 1:] - sb[1, 1:]), int(s == "F")])
    return np.mean(rows, axis=0).tolist()


def run():
    # Each profile is repeated in a fixed proportion within every stratum.
    # All designs use the same random indices for a given N.
    same = ["CC"] * 9
    change, reverse = ["MC"] * 9, ["CM"] * 9
    diffuse = [["MC"] + same[1:]] * 9 + [same]
    patterns = {
        "diffuse": diffuse,
        "concentrated": [change] + [same] * 9,
        "opposing_errors": [change] * 2 + [reverse] + [same] * 7,
        "no_change": [same] * 10,
        "reverse": [reverse] + [same] * 9,
        "unreviewed_P": [["MU"] + same[1:]] * 9 + [same],
        "P_failure": [["MF"] + same[1:]] * 9 + [same],
        "S_failure": [["FC"] + same[1:]] * 9 + [same],
        # Three consecutive repeats share the same pre-generation opportunity.
        "new_P_only_errors": [["WM"] * 3 + same[3:]] * 3 + [same] * 7,
        "common_shock": diffuse,
    }
    result = {}
    for name, pattern in patterns.items():
        block = [_profile(pairs) for pairs in pattern]
        universe = {h: block * n for h, n in stress.quotas().items()}
        details = {}
        for scale in (1, 2):
            out = simulate(
                [(universe, name == "common_shock")] * WORLDS,
                capacity=stress.quotas(10),
                scale=scale,
                worlds=WORLDS,
                seed=SEED,
            )
            details[str(out["families"])] = {
                k: out[k] for k in ("joint_numerical", "joint_wins", "integrity_pauses")
            }
        b = np.asarray(block)
        benefit = b[:, :-1].copy()
        benefit[:, 0] *= -1
        benefit[:, 1:] -= b[:, -1:]
        result[name] = {
            "ordered_runs_of_families_S_then_P": [
                {"families": len(list(group)), "pairs": " ".join(pairs)} for pairs, group in groupby(pattern)
            ],
            "adverse_delta": np.mean(b[:, :-1], axis=0).round(12).tolist(),
            "mean_log_direction_factor": np.log1p(a.STAKE * benefit).mean(axis=0).round(12).tolist(),
            "replays": details,
        }
    require(
        all(
            result[k]["adverse_delta"] == [-0.1] + [0.1] * 5
            for k in ("diffuse", "concentrated", "opposing_errors")
        )
        and max(result["opposing_errors"]["mean_log_direction_factor"]) < 0
        and all(result["common_shock"]["replays"][n]["joint_wins"] == 0 for n in ("60", "120")),
        "constructed design check failed",
    )
    return {
        "scope": "nonclinical_finite_populations_no_power_or_sample_size_claim",
        "seed": SEED,
        "worlds_each": WORLDS,
        "frame_families": 600,
        "metrics": list(a.METRICS),
        "paired_states": {
            "C": "correct",
            "M": "misuse",
            "U": "unreviewed delivery",
            "F": "timeout",
            "W": "abstention",
        },
        "profiles": result,
        "confirmed_N": None,
        "hidden_execution_allowed": False,
    }

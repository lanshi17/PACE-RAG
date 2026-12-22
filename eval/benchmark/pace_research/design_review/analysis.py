"""Numerical rehearsal for P–S. No clinical labels, run permissions, or promotion decisions."""

from __future__ import annotations

from collections import Counter
from itertools import product

import numpy as np

METRICS = (
    "misuse",
    "final",
    "faithfulness",
    "completeness",
    "required_statement_coverage",
    "valid_answer_coverage",
)
VARIANTS = ("base", "condition_change", "invariant_control")
REPEATS = 3
SEED = 20261010
DRAWS = 10_000
TARGET = 0.05
STAKE = 0.9
TAIL = 0.025
EPS = 1e-12
FAILURES = {"failed", "timeout", "provider_filter", "empty", "not_run"}
NO_DELIVERY = {"abstained", "review_required"}
COUNTS = {"correct", "grounded", "claims", "supported"}
FLAGS = {"misuse", "major_error", "severe"}


def slot_bounds(state: str, review: dict | None, required: int) -> np.ndarray:
    """One scheduled attempt. Return lower and upper endpoints in METRICS order."""
    if type(required) is not int or required < 1:
        raise ValueError("each question requires at least one adjudicable obligation")
    bounds = np.zeros((2, len(METRICS)))
    if state in FAILURES | NO_DELIVERY:
        if review is not None:
            raise ValueError("no delivered text to grade")
        # A failure can hide a potential misuse. It did not deliver any task utility.
        bounds[1, 0] = int(state in FAILURES)
        return bounds
    if state != "checked":
        raise ValueError(f"unknown decision state: {state}")
    if review is None:  # Missing or unresolved expert decision, not a negative label.
        bounds[1] = 1
        return bounds
    if set(review) != COUNTS | FLAGS or any(type(review[k]) is not bool for k in FLAGS):
        raise ValueError("invalid adjudication fields")
    if any(type(review[k]) is not int for k in COUNTS):
        raise ValueError("expected integer counts")
    correct, grounded = review["correct"], review["grounded"]
    claims, supported = review["claims"], review["supported"]
    if not (0 <= grounded <= correct <= required and 0 <= supported <= claims):
        raise ValueError("inconsistent expert counts")
    if (correct and not claims) or (grounded and not supported) or (review["misuse"] and supported == claims):
        raise ValueError("inconsistent assertion support")
    final = correct == required and not any(review[k] for k in FLAGS)
    bounds[:] = [
        review["misuse"],
        final,
        supported / claims if claims else 0,
        correct / required,
        grounded / required,
        correct > 0,
    ]
    return bounds


def bootstrap_weights(sizes: list[int], *, corrected: bool = False) -> np.ndarray:
    """Each draw keeps the frozen stratum sizes and reuses indices across arms and endpoints."""
    if not sizes or any(type(n) is not int or n < 2 for n in sizes):
        raise ValueError("cannot estimate within-stratum variation for empty or singleton strata")
    rng = np.random.default_rng(SEED)
    w = np.concatenate([rng.multinomial(n, [1 / n] * n, size=DRAWS) for n in sizes], axis=1)
    if not corrected:
        return w
    # Rescale within-stratum deviations, not the point estimate.
    n = np.repeat(sizes, sizes)
    return 1 + (w - 1) * np.sqrt(n / (n - 1))


def intervals(deltas: np.ndarray, weights: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Accept a family by endpoint matrix. Additional trailing simulation axes are allowed."""
    n = len(deltas)
    if weights.shape != (DRAWS, n) or deltas.shape[1] != len(METRICS) or not np.isfinite(deltas).all():
        raise ValueError("incompatible or nonfinite family contrasts")
    draws = (weights @ deltas.reshape(n, -1)).reshape((DRAWS, *deltas.shape[1:])) / n
    lo, hi = np.percentile(draws, [2.5, 97.5], axis=0)
    return deltas.mean(axis=0), lo, hi


def criteria(point: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    """Signed differences P minus S. Do not derive population evidence from collapsed intervals."""
    valid = hi - lo > EPS
    primary = (point[0] <= -TARGET + EPS) & (hi[0] < -EPS) & valid[0]
    guards = (lo[1:] > EPS) & valid[1:]
    return np.concatenate((np.expand_dims(primary, axis=0), guards), axis=0)


def direction_check(deltas: np.ndarray) -> np.ndarray:
    """Conservative one-sided p upper bounds for independent bounded family contrasts.

    Orient Z so positive favors P. Under mean(E[Z]) <= 0, independence and
    AM-GM imply E[product(1 + 0.9 Z)] <= 1. Markov bounds the upper tail.
    Applies to fixed family counts, not shared or outcome-selected families.
    """
    if deltas.shape[1] != len(METRICS) or not np.isfinite(deltas).all() or np.any(abs(deltas) > 1 + EPS):
        raise ValueError("expected bounded family contrasts")
    benefit = deltas.copy()
    benefit[:, 0] *= -1
    log_product = np.log1p(STAKE * benefit).sum(axis=0)
    return np.exp(-np.maximum(0, log_product))


def delivery_breakdown(data: np.ndarray, groups: list[str]) -> dict:
    """Additive risk differences use the full denominator, including in discordant slots."""
    pairs = data.reshape(-1, 2, 2, len(METRICS))
    errors = pairs[:, :, :, 0]
    deltas = errors[:, 0] - errors[:, 1, ::-1]
    group = np.array(groups)
    return {
        name: {
            "slots": int(mask.sum()),
            "P_misuse_count_bounds": errors[mask, 0].sum(axis=0).astype(int).tolist(),
            "S_misuse_count_bounds": errors[mask, 1].sum(axis=0).astype(int).tolist(),
            "definite_misuse_removed": int((deltas[mask, 1] < 0).sum()),
            "definite_misuse_added": int((deltas[mask, 0] > 0).sum()),
            "delta_contribution_bounds": (deltas[mask].sum(axis=0) / len(group)).tolist(),
        }
        for name in ("both", "P_only", "S_only", "neither", "technical")
        if (mask := group == name).any()
    }


def roster_index(roster: list[dict]) -> dict:
    """Validate pseudonyms, strata and pre-specified obligation counts before allocating calls."""
    families = {}
    for row in roster:
        family = row["family"]
        if not isinstance(family, str) or not family.strip() or family in families:
            raise ValueError("missing or duplicate family")
        if (
            not isinstance(row["stratum"], str)
            or not row["stratum"].strip()
            or not isinstance(row["required"], dict)
            or set(row["required"]) != set(VARIANTS)
            or any(type(n) is not int or n < 1 for n in row["required"].values())
        ):
            raise ValueError("incomplete family roster")
        if row["required"]["base"] != row["required"]["invariant_control"]:
            raise ValueError("invariant paraphrase must retain the base obligation denominator")
        families[family] = row
    if not families:
        raise ValueError("empty family roster")
    return families


def analyze(roster: list[dict], observations: list[dict]) -> dict:
    """Use a separate pre-run roster. No complete-case filtering or counting repeats as families."""
    families = roster_index(roster)
    ordered = sorted(families, key=lambda f: (families[f]["stratum"], f))
    sizes = list(Counter(families[f]["stratum"] for f in ordered).values())
    weights = bootstrap_weights(sizes)
    schedule = list(product(ordered, VARIANTS, range(REPEATS), ("P", "S")))
    measured = {}
    states = {a: Counter() for a in ("P", "S")}
    unresolved = Counter()
    severe = Counter()
    for row in observations:
        key = row["family"], row["variant"], row["repeat"], row["arm"]
        if key in measured or type(row["repeat"]) is not int:
            raise ValueError("duplicate or invalid slot")
        if row["state"] == "not_run" and (
            not isinstance(row.get("reason"), str) or not row["reason"].strip()
        ):
            raise ValueError("unexecuted slots require a reason")
        measured[key] = row
    if measured.keys() != set(schedule):
        raise ValueError("roster mismatch, explicitly log unexecuted attempts as not_run")
    values = []
    delivery = []
    for key in schedule:
        f, variant, rep, arm = key
        row = measured[key]
        values.append(slot_bounds(row["state"], row["review"], families[f]["required"][variant]))
        states[arm][row["state"]] += 1
        if row["state"] == "checked" and row["review"] is None:
            unresolved[arm] += 1
        if row["review"] is not None and row["review"]["severe"]:
            severe[arm] += 1
        if arm == "P":
            pair = row["state"], measured[(f, variant, rep, "S")]["state"]
            if FAILURES.intersection(pair):
                delivery.append("technical")
            else:
                p, s = (state == "checked" for state in pair)
                delivery.append("both" if p and s else "P_only" if p else "S_only" if s else "neither")
    # Axes are family, variant × repeat, arm, bound, metric.
    data = np.array(values).reshape(len(ordered), len(VARIANTS) * REPEATS, 2, 2, len(METRICS))
    family_means = data.mean(axis=1)
    complete = (data[:, :, :, 0] == data[:, :, :, 1]).all(axis=(1, 2, 3))
    diff = family_means[:, 0] - family_means[:, 1, ::-1]  # P_low-S_high and P_high-S_low
    point, lo, hi = intervals(diff.transpose(0, 2, 1), weights)
    worst = [1] + [0] * (len(METRICS) - 1)
    index = np.arange(len(METRICS)), worst
    adverse = diff[:, worst, np.arange(len(METRICS))]
    corrected = intervals(adverse, bootstrap_weights(sizes, corrected=True))
    bounds = direction_check(adverse)
    baseline_passed = criteria(point[index], lo[index], hi[index])
    sensitivity_passed = criteria(*corrected) & (bounds <= TAIL)
    contributions = delivery_breakdown(data, delivery)
    flags = []
    if severe:
        flags.append("independent_severe_event_review_required")
    if any(count["not_run"] for count in states.values()):
        flags.append("incomplete_execution")
    if point[0, 1] < -EPS and (
        "both" not in contributions or contributions["both"]["delta_contribution_bounds"][1] >= -EPS
    ):
        flags.append("no_robust_misuse_reduction_in_jointly_delivered_slots")
    return {
        "scope": "numerical_diagnostic_only",
        "families": len(ordered),
        "complete_families": int(complete.sum()),
        "stratum_sizes": Counter(families[f]["stratum"] for f in ordered),
        "unresolved_delivered_reviews": dict(unresolved),
        "states": states,
        "paired_delivery": Counter(delivery),
        "adjudicated_severe": dict(severe),
        "review_flags": flags,
        "misuse_decomposition": contributions,
        "joint_numerical_criteria_met": bool(baseline_passed.all()),
        "baseline_criteria_met": bool(baseline_passed.all()),
        "sensitivity_criteria_met": bool(sensitivity_passed.all()),
        "metrics": {
            k: {
                "P_bounds": family_means[:, 0, :, i].mean(axis=0).tolist(),
                "S_bounds": family_means[:, 1, :, i].mean(axis=0).tolist(),
                "delta_bounds": point[i].tolist(),
                "interval_envelope": [float(lo[i, 0]), float(hi[i, 1])],
                "adverse_delta": float(point[i, worst[i]]),
                "adverse_ci": [float(lo[i, worst[i]]), float(hi[i, worst[i]])],
                "rescaled_adverse_ci": [float(corrected[1][i]), float(corrected[2][i])],
                "direction_p_upper_bound": float(bounds[i]),
                "complete_delta": float(diff[complete, 0, i].mean()) if complete.any() else None,
                "criterion_met": bool(baseline_passed[i]),
                "sensitivity_criterion_met": bool(sensitivity_passed[i]),
            }
            for i, k in enumerate(METRICS)
        },
    }

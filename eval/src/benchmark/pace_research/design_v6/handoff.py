"""Offline cross-checks from a precommitted allocation to whole-family contrasts."""

from __future__ import annotations

from collections import Counter
from itertools import product
from math import fsum

from benchmark.pace_research.design_followup import pilot
from benchmark.pace_research.design_review import analysis as a, ratings, stress
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_v6 import frame, schedule
from benchmark.pace_research.design_validation import dependence


def audit(roster, ordered, plan, runtime, execution, *, frozen_inputs, sealed_execution):
    """Use the actual sealed v6 order. The v3 checker regenerates a different order."""
    require(
        fingerprint([roster, ordered, plan, runtime]) == frozen_inputs
        and fingerprint(execution) == sealed_execution
        and ratings._sha256(runtime),
        "unbound protocol inputs or log",
    )
    balance = schedule.balance(roster, ordered)
    require(
        all(balance["max_first_count_difference"][k] == 1 for k in ("family", "question", "repeat"))
        and balance["blocks_with_all_variants"] == balance["blocks"],
        "wrong within-family counterbalance",
    )
    by_question, _ = pilot._validate_plan(roster, plan, fingerprint(plan))
    planned = [(pair, arm) for pair in ordered for arm in pair["arms"]]
    require(len(execution) == len(planned) == 18 * len(roster), "incomplete or repeated execution")
    delivery = []
    for row, (pair, arm) in zip(execution, planned, strict=True):
        require(
            type(row["repeat"]) is type(row["wave"]) is int
            and row["runtime_sha256"] == runtime
            and row["arm"] == arm
            and all(row[k] == pair[k] for k in ("wave", "family", "variant", "repeat")),
            "runtime, sequence or wave drift",
        )
        q = by_question[row["family"], row["variant"]]
        # selection_sha256 covers ordered evidence, labels, source mapping and verification inputs.
        expected = (q["pool_sha256"], q[arm]["selection_sha256"], q[arm]["first_prompt_sha256"])
        got = tuple(row[k + "_sha256"] for k in ("pool", "selection", "first_prompt"))
        state = row["state"]
        if state in a.FAILURES:
            require(
                ratings._text(row.get("reason"))
                and any(got == expected[:i] + (None,) * (3 - i) for i in range(4))
                and (state != "not_run" or got == (None, None, None)),
                "fault has no explanation or inconsistent stages",
            )
        else:
            require(
                got == expected and (expected[-1] is not None or state == "abstained"),
                "pool, selected inputs, eligibility or first message changed",
            )
        if state == "checked":
            require(ratings._sha256(row["delivered_sha256"]), "unbound delivery")
        else:
            a.slot_bounds(state, None, 1)
            require(row["delivered_sha256"] is None, "unexpected delivery")
        delivery.append({k: row.get(k) for k in (*ratings.SLOT, "state", "reason", "delivered_sha256")})
    return ratings._delivery_digest(delivery)


def decompose(roster, plan, observations, *, sealed_plan):
    """Reconcile opportunity and delivery partitions, with the same 9N denominator for both."""
    gated = pilot.describe(roster, plan, observations, sealed_plan=sealed_plan)
    by_delivery = {k: Counter() for k in ("both", "P_only", "S_only", "neither", "technical")}
    families = a.roster_index(roster)
    slots = {tuple(row[k] for k in ratings.SLOT): row for row in observations}
    for f, v, rep in product(families, a.VARIANTS, range(a.REPEATS)):
        p, s = (slots[f, v, rep, arm] for arm in "PS")
        pb, sb = (a.slot_bounds(r["state"], r["review"], families[f]["required"][v]) for r in (p, s))
        pc, sc = p["state"] == "checked", s["state"] == "checked"
        key = "both" if pc and sc else "P_only" if pc else "S_only" if sc else "neither"
        if a.FAILURES.intersection((p["state"], s["state"])):
            key = "technical"
        group = by_delivery[key]
        group["pairs"] += 1
        group["low"] += int(pb[0, 0] - (sb[1, 0] if sc else 0))
        group["high"] += int((pb[1, 0] if pc else 0) - sb[0, 0])
        group["adverse"] += int(pb[1, 0] - sb[0, 0])
    n = gated["pairs"]
    tables = {
        "by_opportunity": gated["by_opportunity"],
        "by_delivery": {
            k: {
                "pairs": c["pairs"],
                "actual_misuse_contribution": [c["low"] / n, c["high"] / n],
                "adverse_misuse_contribution": c["adverse"] / n,
            }
            for k, c in by_delivery.items()
        },
    }
    for table in tables.values():
        rows = table.values()
        require(
            sum(r["pairs"] for r in rows) == n
            and all(
                abs(fsum(r["actual_misuse_contribution"][i] for r in rows) - y) < a.EPS
                for i, y in enumerate(gated["actual_delivered_misuse_bounds"])
            )
            and abs(
                fsum(r["adverse_misuse_contribution"] for r in rows) - gated["stress_P_minus_S"]["misuse"]
            )
            < a.EPS,
            "nonadditive partition",
        )
    return {
        **tables,
        "pairs": n,
        "actual_delivered_misuse_bounds": gated["actual_delivered_misuse_bounds"],
        "adverse_misuse": gated["stress_P_minus_S"]["misuse"],
    }


def limits(roster, observations):
    """Compute marginal product limits using both ends of the partial-identification bounds."""
    families = a.roster_index(roster)
    worst = dependence.family_vectors(roster, observations)
    scores = {f: [] for f in families}
    for row in observations:
        f, v = row["family"], row["variant"]
        b = a.slot_bounds(row["state"], row["review"], families[f]["required"][v])
        # Best plausible benefit. Actual failure has zero delivered quality in either arm.
        scores[f].append([-b[0, 0], *b[1, 1:]] if row["arm"] == "P" else [b[1, 0], *(-b[0, 1:])])
    result = {}
    for i, name in enumerate(a.METRICS):
        sign = -1 if i == 0 else 1
        low = [sign * worst[f]["technical_stress"][i] for f in families]
        high = [fsum(t[i] for t in scores[f]) / 9 for f in families]
        # Protect exact endpoint ties from a last-bit difference in two summation paths.
        require(all(x <= y + a.EPS for x, y in zip(low, high, strict=True)), "inverted endpoints")
        best = [max(x, y) for x, y in zip(low, high, strict=True)]
        lo, hi = frame.direction_limits(low, best)
        result[name] = [lo, hi] if i else [-hi, -lo]
    return result


def interpretation(result, *, any_reader_alerts, integrity_deviations):
    """Ceiling on the wording of a result. Never a signature, permission or safety determination."""
    require(
        type(any_reader_alerts) is int
        and any_reader_alerts >= 0
        and isinstance(integrity_deviations, list)
        and all(ratings._text(v) for v in integrity_deviations),
        "provide explicit count of alert slots and integrity deviation list",
    )
    if (
        any_reader_alerts
        or integrity_deviations
        or {"independent_severe_event_review_required", "incomplete_execution"}.intersection(result["flags"])
    ):
        return "pause_preserve_ITT"
    if not result["proposed_numeric_intersection"]:
        return "joint_criterion_not_met"
    net = result["net_qualified_repair_counts"]["minimum_net"]
    both = result["v2_adverse_misuse_decomposition"].get("both", 0)
    if both >= 0 or net <= 0:
        return "delivery_tradeoff_only"
    if net < result["adverse_net_misuses_removed"]:
        return "partial_qualified_replacement_only"
    return "within_frame_strategy_contrast_with_robust_replacement_pattern"


def evaluate(roster, observations, *, scale, any_reader_alerts, integrity_deviations):
    rules = stress.evaluate(roster, observations, scale=scale)
    bounds = limits(roster, observations)
    for i, name in enumerate(a.METRICS):
        endpoint = bounds[name][0 if i else 1]
        beneficial = endpoint if i else -endpoint
        p = rules["stress_direction_p_upper"][name]
        require(
            abs(beneficial) <= a.EPS or (beneficial > 0) == (p <= a.TAIL),
            "interval inversion disagrees with direction check",
        )
    return {
        "joint_numerical_rule": rules["proposed_numeric_intersection"],
        "marginal_product_limits_P_minus_S": bounds,
        "adverse_delta": rules["v2_adverse_deltas"],
        "actual_misuse_delta_bounds": rules["actual_delivered_misuse_delta_bounds"],
        "definite_net_reduction": rules["adverse_net_misuses_removed"],
        "minimum_qualified_replacement": rules["net_qualified_repair_counts"]["minimum_net"],
        "interpretation_limit": interpretation(
            rules, any_reader_alerts=any_reader_alerts, integrity_deviations=integrity_deviations
        ),
    }

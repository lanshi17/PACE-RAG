"""Fixed question eligibility, stochastic repeated deliveries. All outcomes are hypothetical."""

from __future__ import annotations

import json
from math import sqrt

import numpy as np

from benchmark.pace_research.design_review import analysis as a
from benchmark.pace_research.design_review import calibration as c
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.stress import direction_bounds, quotas

# Match the three v3 sparse-opportunity marginals. Rejection never changes a gate.
GATE = {"neither": 56, "P_only": 20, "both": 24}
BOTH = {"MC": 8, "CM": 2, "CC": 14}  # Conditional weights; not percentages
SEED = 1327621
SCALES = (1, 4, 8)
SCENARIOS = {
    "fixed": {},
    "independent_questions": {"family_share": 0},
    "repeat_same_75": {"repeat_share": 0.75},
    "repeat_same_100": {"repeat_share": 1},
    "family_identical": {"family_share": 1},
    "P_only_error_05": {"added_risk": 0.05},
    "P_only_error_10": {"added_risk": 0.10},
    "P_only_error_30_null": {"added_risk": 0.30},
    "half_both_same": {"same_inputs": 0.5},
    "no_effect_on_both": {"same_inputs": 1},
    "review_loss": {"missing": 0.02},
    "review_loss_question": {"missing": 0.02, "question_loss": True},
    "S_failure": {"s_outage": 0.05},
    "P_failure": {"p_outage": 0.05},
    "joint_stress": {
        "added_risk": 0.05,
        "repeat_share": 0.75,
        "missing": 0.02,
        "s_outage": 0.05,
        "p_outage": 0.05,
    },
}


def required_drop(total, both, only_p, added_risk, *, identical=0):
    """Minimum conditional S minus P risk on differing joint opportunities for a target mean.

    With identical complete inputs assume the same expected outcomes. No S-only gates.
    No adverse missingness or failures. This is not a finite-sample rejection rule.
    """
    require(
        all(type(v) is int and v >= 0 for v in (total, both, only_p, identical))
        and total > 0
        and identical <= both
        and both + only_p <= total
        and type(added_risk) in (int, float)
        and 0 <= added_risk <= 1,
        "invalid opportunity profile",
    )
    return (
        (a.TARGET * total + added_risk * only_p) / (both - identical)
        if both > identical
        else None
    )


def headroom(panels):
    rows = {}
    for name, panel in panels.items():
        diff = panel["contrasts"]["P_vs_S"]
        require(
            diff["alternate_only"] == 0, "S-only opportunity invalidates this bound"
        )
        n, b, extra = panel["questions"], diff["both_reached"], diff["baseline_only"]
        same = b - diff.get("both_different_response", 0)
        rows[name] = {
            "total": n,
            "both": b,
            "P_only": extra,
            "same_response_on_both": same,
            "upper_mean_drop_if_only_direct_membership_matters": diff[
                "both_different_direct_sets"
            ]
            / n,
            "upper_mean_drop_if_only_ordered_direct_matters": diff[
                "both_different_direct_order_or_set"
            ]
            / n,
            "hypothetical_risk_on_P_only_and_required_conditional_drop": [
                {
                    "P_only_risk": risk,
                    "all_both": required_drop(n, b, extra, risk),
                    "different_responses": required_drop(
                        n, b, extra, risk, identical=same
                    ),
                }
                for risk in (0, 0.05, 0.10)
            ],
        }
    return rows


def _batch(rng, n, b, *, family_share=0.5, repeat_share=0, added_risk=0, same_inputs=0):
    """Share gates within a question, irrespective of answer and review variation."""
    question = (n, b, len(a.VARIANTS), 1)
    full = (*question[:3], a.REPEATS)
    share = rng.random((n, b, 1, 1)) < family_share
    gate = rng.choice(3, size=question, p=np.array(list(GATE.values())) / 100)
    gate = np.where(share, gate[:, :, :1], gate)
    same = rng.random(question) < same_inputs
    same = np.where(share, same[:, :, :1], same) & (gate == 2)
    # Codes index WW, WC, WM, MC, CM, CC, MM. When both see identical inputs
    # duplicate the S outcome as a sensitivity case; preserve its marginal law.
    dual = (
        rng.choice(3, size=full, p=np.array(list(BOTH.values())) / sum(BOTH.values()))
        + 3
    )
    dual = np.where(same, np.where(dual == 3, 6, 5), dual)
    extra = np.where(rng.random(full) < added_risk, 2, 1)
    codes = np.where(gate == 0, 0, np.where(gate == 1, extra, dual))
    codes = np.where(rng.random(question) < repeat_share, codes[:, :, :, :1], codes)
    codes = np.where(share, codes[:, :, :1, :1], codes)
    require(
        np.all((codes > 0) == (gate > 0)) and np.all((codes >= 3) == (gate == 2)),
        "gate differs across repeats",
    )
    return codes, gate


def _law(added_risk=0, same_inputs=0):
    x = GATE["both"] / 100 / sum(BOTH.values())
    q = GATE["P_only"] / 100
    law = {
        "WW": GATE["neither"] / 100,
        "WC": q * (1 - added_risk),
        "WM": q * added_risk,
        "MC": x * BOTH["MC"] * (1 - same_inputs),
        "CM": x * BOTH["CM"] * (1 - same_inputs),
        "CC": x * (BOTH["CC"] + BOTH["CM"] * same_inputs),
        "MM": x * BOTH["MC"] * same_inputs,
    }
    s, p = (np.array([c.CODES[key[i]] for key in law]) for i in (0, 1))
    require(abs(sum(law.values()) - 1) < 1e-12, "invalid paired law")
    return law, s, p


def _adverse(rng, sp, pp, *, missing, question_loss, s_outage, p_outage):
    """Failures precede review. Return unscaled P-S contrasts plus S outage fraction."""
    shape = sp.shape[:-1]
    lost_s = (rng.random(shape) < s_outage) & (sp[..., -1] > 0)
    lost_p = (rng.random(shape) < p_outage) & (pp[..., -1] > 0)
    sp[lost_s] = 0
    pp[lost_p] = [1, 0, 0, 0, 0, 0]
    shared = rng.random((*shape[:3], 1)) if question_loss else None
    for scores, adverse in ((pp, [1, 0, 0, 0, 0, 0]), (sp, [0, 1, 1, 1, 1, 1])):
        values = shared if question_loss else rng.random(shape)
        scores[(values < missing) & (scores[..., -1] > 0)] = adverse
    return (pp - sp).mean(axis=(2, 3)).transpose(0, 2, 1), lost_s.mean(axis=(2, 3))


def simulate(
    name,
    scale,
    *,
    worlds=c.WORLDS,
    seed=SEED,
    family_share=0.5,
    repeat_share=0,
    added_risk=0,
    same_inputs=0,
    missing=0,
    question_loss=False,
    s_outage=0,
    p_outage=0,
):
    params = dict(
        family_share=family_share,
        repeat_share=repeat_share,
        added_risk=added_risk,
        same_inputs=same_inputs,
    )
    loss = dict(missing=missing, s_outage=s_outage, p_outage=p_outage)
    require(
        all(0 <= x <= 1 for x in (*params.values(), *loss.values()))
        and type(question_loss) is bool
        and type(worlds) is int
        and worlds > 0,
        "invalid fixed-opportunity scenario",
    )
    sizes = list(quotas(scale).values())
    n = sum(sizes)
    w = a.bootstrap_weights(sizes)
    law, s, p = _law(added_risk, same_inputs)
    rng = np.random.default_rng(seed)
    totals = np.zeros(len(a.METRICS), dtype=int)
    ordinary = joint = point = 0
    gates = np.zeros(3, dtype=int)
    for start in range(0, worlds, c.BATCH):
        b = min(c.BATCH, worlds - start)
        codes, gate = _batch(rng, n, b, **params)
        for i in range(3):
            gates[i] += (gate == i).sum()
        d, failed = _adverse(
            rng, s[codes], p[codes], **loss, question_loss=question_loss
        )
        estimates = a.intervals(d, w)
        point += int((estimates[0][0] <= -a.TARGET + a.EPS).sum())
        ok = a.criteria(*estimates)
        ordinary += int(ok.all(axis=0).sum())
        ok &= direction_bounds(d, failed) <= a.TAIL
        totals += ok.sum(axis=1)
        joint += int(ok.all(axis=0).sum())
    require(gates.sum() == n * worlds * len(a.VARIANTS), "gate denominator drift")
    return {
        "scenario": name,
        "N": n,
        "worlds": worlds,
        "seed": seed,
        "parameters": {**params, **loss, "question_loss": question_loss},
        "pre_loss_law_S_then_P": {k: round(x, 9) for k, x in law.items()},
        "pre_loss_P_minus_S": dict(
            zip(
                a.METRICS,
                (np.array(list(law.values())) @ (p - s)).round(9).tolist(),
                strict=True,
            )
        ),
        "simulated_gate_counts_questions": dict(zip(GATE, gates.tolist(), strict=True)),
        "point_target_passed": point,
        "v2_joint_passed": ordinary,
        "v3_each_passed": dict(zip(a.METRICS, totals.tolist(), strict=True)),
        "v3_joint_passed": joint,
        "joint_rate": joint / worlds,
    }


def run():
    rows = [
        simulate(name, scale, **params)
        for scale in SCALES
        for name, params in SCENARIOS.items()
    ]
    for r in rows:
        r["simultaneous_MC_lower"] = c.planning_lower_bound(
            r["v3_joint_passed"], r["worlds"], len(rows)
        )
    return {
        "scope": "synthetic_fixed_gate_stress_only_no_pilot_estimates_or_power_recommendation",
        "gate_percent": GATE,
        "conditional_both_weights_S_then_P": BOTH,
        "bootstrap_draws": a.DRAWS,
        "bootstrap_seed": a.SEED,
        "batch_worlds": c.BATCH,
        "max_MC_SE": 0.5 / sqrt(c.WORLDS),
        "rows": rows,
        "confirmed_N": None,
        "hidden_execution_allowed": False,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

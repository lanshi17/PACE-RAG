"""Size for the interpretable contrast using the same sampled families for every check."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from itertools import product
from math import isfinite
from random import Random

import numpy as np

from benchmark.pace_research.design_review import analysis as a, stress
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_v6 import handoff, planning

RULE = "v7_six_endpoints_no_pause_at_least_partial_qualified_replacement"
PAUSE = "pause_preserve_ITT"
FAIL = "joint_criterion_not_met"
TRADE = "delivery_tradeoff_only"
PART = "partial_qualified_replacement_only"
FULL = "within_frame_strategy_contrast_with_robust_replacement_pattern"
TIERS = (PAUSE, FAIL, TRADE, PART, FULL)
PAIRS = a.REPEATS * len(a.VARIANTS)


@dataclass(frozen=True, slots=True)
class Profile:
    """One whole family from a simulated world. Keep repeats paired within questions."""

    ordinary: tuple[float, ...]
    s_failures: int
    both_delta_count: int
    minimum_net: int
    pause: bool

    def __post_init__(self):
        require(
            type(self.pause) is bool
            and type(self.s_failures) is int
            and 0 <= self.s_failures <= PAIRS
            and type(self.both_delta_count) is int
            and abs(self.both_delta_count) <= PAIRS - self.s_failures
            and type(self.minimum_net) is int
            and abs(self.minimum_net) <= PAIRS
            and isinstance(self.ordinary, tuple)
            and len(self.ordinary) == len(a.METRICS)
            and all(isfinite(x) and abs(x) <= 1 + a.EPS for x in self.ordinary)
            and all(x - self.s_failures / PAIRS >= -1 - a.EPS for x in self.ordinary[1:]),
            "invalid whole-family outcome",
        )
        removed = -self.ordinary[0] * PAIRS
        require(
            abs(removed - round(removed)) <= a.EPS
            and self.minimum_net <= round(removed)
            and self.minimum_net <= -self.both_delta_count,
            "misuse and replacement counts disagree",
        )


def profile(family, rows, *, any_reader_alerts):
    """Reduce all 18 scheduled slots, including failures. The caller supplies original alerts."""
    fid = family["family"]
    a.roster_index([family])
    require(type(any_reader_alerts) is int and 0 <= any_reader_alerts <= 2 * PAIRS, "invalid alert count")
    slots = {}
    for row in rows:
        key = row["variant"], row["repeat"], row["arm"]
        require(
            row["family"] == fid and type(row["repeat"]) is int and key not in slots,
            "wrong family, invalid repeat or duplicate slot",
        )
        slots[key] = row
    require(set(slots) == set(product(a.VARIANTS, range(a.REPEATS), "PS")), "incomplete family")
    pause = any_reader_alerts > 0
    failures = both = net = 0
    bounds = {"P": [], "S": []}
    for variant in a.VARIANTS:
        required = family["required"][variant]
        ps, ss = [], []
        for repeat in range(a.REPEATS):
            p, s = (slots[variant, repeat, arm] for arm in "PS")
            for row in (p, s):
                if row["state"] == "not_run":
                    require(isinstance(row.get("reason"), str) and row["reason"].strip(), "missing reason")
                    pause = True
                b = a.slot_bounds(row["state"], row["review"], required)
                bounds[row["arm"]].append(b)
                if row["review"] and row["review"]["severe"]:
                    pause = True
            p_high, s_low = int(bounds["P"][-1][1, 0]), int(bounds["S"][-1][0, 0])
            failures += s["state"] in a.FAILURES
            if p["state"] == s["state"] == "checked":
                both += p_high - s_low
            ps.append((p_high, p))
            ss.append((s_low, s))
        net += stress.repair_range(ps, ss, required)["minimum_net"]
    p_mean, s_mean = (np.mean(bounds[arm], axis=0) for arm in "PS")
    adverse = p_mean[0] - s_mean[1]
    adverse[0] = p_mean[1, 0] - s_mean[0, 0]
    return Profile(tuple(adverse.tolist()), failures, both, net, pause)


def _interpret(sample, joint, pause):
    # Reuse the final reporting rule, including priority of integrity holds.
    return handoff.interpretation(
        {
            "flags": [],
            "proposed_numeric_intersection": joint,
            "net_qualified_repair_counts": {"minimum_net": sum(p.minimum_net for p in sample)},
            "v2_adverse_misuse_decomposition": {"both": sum(p.both_delta_count for p in sample)},
            "adverse_net_misuses_removed": -sum(round(p.ordinary[0] * PAIRS) for p in sample),
        },
        any_reader_alerts=0,
        integrity_deviations=["hold"] if pause or any(p.pause for p in sample) else [],
    )


def simulate(populations, *, capacity, scale, worlds, seed):
    """Each world supplies (stratum -> profiles in frozen ID order, shared integrity hold)."""
    q = stress.quotas(scale)
    require(
        q.keys() == capacity.keys()
        and all(type(capacity[h]) is int and capacity[h] >= n for h, n in q.items())
        and type(seed) is int
        and seed >= 0
        and type(worlds) is int
        and worlds > 0,
        "invalid simulation plan or inadequate capacity",
    )
    rng = Random(seed)
    weights = a.bootstrap_weights(list(q.values()))
    outcomes, widths, batch = [], [], []
    tiers = Counter(dict.fromkeys(TIERS, 0))
    for i, (population, pause) in enumerate(populations):
        require(i < worlds and type(pause) is bool and population.keys() == q.keys(), "unplanned world")
        sample = []
        for h, n in q.items():
            group = population[h]
            require(
                len(group) == capacity[h] and all(isinstance(p, Profile) for p in group),
                "expected full frame of paired family profiles",
            )
            sample.extend(group[j] for j in sorted(rng.sample(range(capacity[h]), n)))
        batch.append((sample, pause))
        if len(batch) < 16 and i + 1 < worlds:
            continue
        # Same stratum/ID order, bootstrap weights, failure stress and direction rule as v6.
        d = np.asarray([[p.ordinary for p in s] for s, _ in batch]).transpose(1, 2, 0)
        failure = np.asarray([[p.s_failures for p in s] for s, _ in batch]).T / PAIRS
        point, lo, hi = a.intervals(d, weights)
        passed = a.criteria(point, lo, hi) & (stress.direction_bounds(d, failure) <= a.TAIL)
        for (sample, hold), ok in zip(batch, passed.all(axis=0), strict=True):
            tiers[_interpret(sample, bool(ok), hold)] += 1
        outcomes.extend(passed.T.tolist())
        widths.extend((hi - lo).T.tolist())
        batch.clear()
    require(sum(tiers.values()) == worlds, "missing simulation worlds")
    passed = np.asarray(outcomes)
    return {
        "rule": RULE,
        "capacity_sha256": fingerprint(capacity),
        "seed": seed,
        "families": sum(q.values()),
        "worlds": worlds,
        "joint_numerical": int(passed.all(axis=1).sum()),
        "interpretations": dict(tiers),
        "joint_wins": tiers[PART] + tiers[FULL],
        "endpoint_failures": dict(zip(a.METRICS, (worlds - passed.sum(axis=0)).tolist(), strict=True)),
        "width_quantiles_10_50_90": dict(
            zip(a.METRICS, np.percentile(widths, [10, 50, 90], axis=0).T.tolist(), strict=True)
        ),
    }


def propose(capacity, limits, alternatives, results):
    """Reject marginal-only counts before applying the original full-grid MC lower bound."""
    for row in results:
        require(
            row.get("rule") == RULE and row.get("capacity_sha256") == fingerprint(capacity),
            "missing v7 interpretation counts or changed frame sizes",
        )
        t = row["interpretations"]
        require(
            set(t) == set(TIERS)
            and all(type(v) is int and v >= 0 for v in t.values())
            and sum(t.values()) == row["worlds"]
            and t[PART] + t[FULL] == row["joint_wins"]
            and type(row["joint_numerical"]) is int
            and row["joint_wins"] + t[TRADE] <= row["joint_numerical"] <= row["worlds"] - t[FAIL],
            "inconsistent simulation counts",
        )
    return {**planning.propose(capacity, limits, alternatives, results), "rule": RULE}

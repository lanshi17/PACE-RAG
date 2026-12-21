"""Custodian-only pilot description by frozen pre-generation opportunity. No efficacy decision."""

from __future__ import annotations

from collections import Counter
from itertools import product
from math import fsum, log1p

from benchmark.pace_research.design_review import analysis as a
from benchmark.pace_research.design_review import ratings
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_review.stress import eligibility_screen

GROUPS = ("neither", "P_only", "both_identical", "both_different")


def _validate_plan(roster, plan, sealed_plan):
    require(fingerprint(plan) == sealed_plan, "opportunity record drift")
    families = a.roster_index(roster)
    expected = set(product(families, a.VARIANTS))
    records, groups = {}, {}
    for item in plan:
        key = item["family"], item["variant"]
        require(
            key in expected and ratings._sha256(item["pool_sha256"]),
            "unexpected pool or question",
        )
        expected.remove(key)
        for arm in "PS":
            entry = item[arm]
            prompt = entry["first_prompt_sha256"]
            require(
                ratings._sha256(entry["selection_sha256"])
                and (prompt is None or ratings._sha256(prompt)),
                "invalid selection or first prompt",
            )
        p, s = (item[arm]["first_prompt_sha256"] for arm in "PS")
        require(
            p is not None or s is None,
            "S-only gate outside frozen one-role configuration",
        )
        identical = item["P"]["selection_sha256"] == item["S"]["selection_sha256"]
        require(
            not identical or p == s,
            "identical packages imply identical prompts and eligibility",
        )
        groups[key] = (
            "neither"
            if p is None
            else "P_only"
            if s is None
            else "both_identical"
            if identical
            else "both_different"
        )
        records[key] = item
    require(not expected, "incomplete opportunity record")
    return records, groups


def audit_handoff(
    roster, plan, execution, *, sealed_plan, sealed_execution, runtime_sha256
):
    """Retain the v3 checks. Additionally bind the pre-failure gate of *every* technical repeat."""
    records, _ = _validate_plan(roster, plan, sealed_plan)
    sealed_delivery = ratings.audit_handoff(
        roster,
        execution,
        sealed_execution=sealed_execution,
        runtime_sha256=runtime_sha256,
    )
    for row in execution:
        q = records[row["family"], row["variant"]]
        arm = q[row["arm"]]
        expected = (
            q["pool_sha256"],
            arm["selection_sha256"],
            arm["first_prompt_sha256"],
        )
        actual = tuple(
            row[k + "_sha256"] for k in ("pool", "selection", "first_prompt")
        )
        require(
            all(
                got is None or got == want
                for got, want in zip(actual, expected, strict=True)
            ),
            "unexpected pool, selection or prompt",
        )
        if row["state"] in a.FAILURES:
            require(
                isinstance(row.get("reason"), str) and row["reason"].strip(),
                "technical loss requires a reason",
            )
            if row["state"] == "not_run":
                require(not any(actual), "not_run reached the pipeline")
        else:
            require(actual == expected, "missing stage or changed eligibility")
            require(
                expected[-1] is not None or row["state"] == "abstained",
                "without a direct item the only nonfailure outcome is abstention",
            )
    return sealed_delivery


def describe(roster, plan, observations, *, sealed_plan):
    """Use post-join ratings; include empty and singleton strata without forming intervals."""
    _, groups = _validate_plan(roster, plan, sealed_plan)
    families = a.roster_index(roster)
    slots = set(product(families, a.VARIANTS, range(a.REPEATS), "PS"))
    by_key = {}
    for row in observations:
        slot = tuple(row[k] for k in ratings.SLOT)
        require(
            type(row["repeat"]) is int and slot in slots, "unexpected pilot observation"
        )
        slots.remove(slot)
        family, variant, _, arm = slot
        group = groups[family, variant]
        if group == "neither" or (group == "P_only" and arm == "S"):
            require(
                row["state"] in a.FAILURES | {"abstained"},
                "ineligible arm produced an answer",
            )
        required = families[family]["required"][variant]
        by_key[slot] = (
            a.slot_bounds(row["state"], row["review"], required),
            row["state"],
        )
    require(not slots, "missing observations must remain explicitly scheduled")
    n = len(observations) // 2
    counts = Counter(groups.values())
    opp = {k: Counter() for k in GROUPS}
    vectors = []
    s_eligible = []
    for fid in families:
        scores = []
        s_eligible.append(sum(groups[fid, v].startswith("both") for v in a.VARIANTS))
        for v, r in product(a.VARIANTS, range(a.REPEATS)):
            group = opp[groups[fid, v]]
            (p, ps), (s, ss) = (by_key[fid, v, r, arm] for arm in "PS")
            group["pairs"] += 1
            group["P_technical"] += ps in a.FAILURES
            group["S_technical"] += ss in a.FAILURES
            group["actual_misuse_lower"] += int(
                p[0, 0] - (s[1, 0] if ss == "checked" else 0)
            )
            group["actual_misuse_upper"] += int(
                (p[1, 0] if ps == "checked" else 0) - s[0, 0]
            )
            group["adverse_misuse"] += int(p[1, 0] - s[0, 0])
            scores.append(
                [p[1, 0] - s[0, 0], *(p[0, 1:] - s[1, 1:] - int(ss in a.FAILURES))]
            )
        vectors.append([fsum(col) / len(scores) for col in zip(*scores, strict=True)])
    contributions = {
        k: {
            "questions": counts[k],
            "pairs": v["pairs"],
            "technical": {s: v[s + "_technical"] for s in "PS"},
            "actual_misuse_contribution": [
                v["actual_misuse_" + t] / n for t in ("lower", "upper")
            ],
            "adverse_misuse_contribution": v["adverse_misuse"] / n,
        }
        for k, v in opp.items()
    }
    means = [fsum(col) / len(vectors) for col in zip(*vectors, strict=True)]
    require(
        sum(v["pairs"] for v in contributions.values()) == n
        and abs(
            fsum(v["adverse_misuse_contribution"] for v in contributions.values())
            - means[0]
        )
        < a.EPS,
        "nonadditive pilot attribution",
    )
    log_means = [
        fsum(log1p(a.STAKE * (-x if i == 0 else x)) for x in col) / len(vectors)
        for i, col in enumerate(zip(*vectors, strict=True))
    ]
    return {
        "scope": "descriptive_only_per_review_set_no_efficacy_test",
        "pairs": n,
        "families": len(families),
        "by_opportunity": contributions,
        "opportunity_ceiling": eligibility_screen(s_eligible),
        "stress_P_minus_S": dict(zip(a.METRICS, means, strict=True)),
        "mean_log_factors": dict(zip(a.METRICS, log_means, strict=True)),
        "actual_delivered_misuse_bounds": [
            fsum(v["actual_misuse_contribution"][j] for v in contributions.values())
            for j in (0, 1)
        ],
        "confirmed_N": None,
        "hidden_execution_allowed": False,
    }

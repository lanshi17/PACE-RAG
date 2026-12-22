"""Counterexamples on the public quota shape. No actual family, question, or reviewer records."""

from __future__ import annotations

import json
from collections import Counter
from itertools import product

from benchmark.pace_research.design_review.analysis import REPEATS, VARIANTS, analyze
from benchmark.pace_research.design_review.audit import R2, read, require

# Codes in S then P order. The first two scenarios have the same per-arm marginals.
CORRECT = dict(correct=2, grounded=2, claims=2, supported=2, misuse=False, major_error=False, severe=False)
ERROR = dict(CORRECT, correct=1, grounded=1, supported=1, misuse=True, major_error=True)
STATES = {
    "C": ("checked", CORRECT),
    "M": ("checked", ERROR),
    "W": ("abstained", None),
    "F": ("timeout", None),
    "U": ("checked", None),
}
CASES = {
    "selective_abstention": {"MW": 9, "WC": 42, "CC": 9},
    "paired_correction": {"MC": 9, "WC": 33, "WW": 9, "CC": 9},
    "unreviewed_at_improvement": {"MU": 9, "WC": 33, "WW": 9, "CC": 9},
    "technical_at_improvement": {"MF": 9, "WC": 33, "WW": 9, "CC": 9},
    "identical": {"MM": 9, "WW": 42, "CC": 9},
    "reverse": {"CM": 9, "CW": 33, "WW": 9, "CC": 9},
}


def synthetic_roster() -> list[dict]:
    # Use only stratum counts. Cycle through strata to avoid concentrating the first 9 cases.
    slots = read(R2 / "hidden_allocation.json")["slots"]
    sizes = Counter(s["coverage_dimension"] for s in slots)
    require(len(sizes) == 16 and len(slots) == 60, "counterexample requires the draft v1 quota pattern")
    return [
        {"family": f"synthetic-{i:02}-{j}", "stratum": k, "required": dict.fromkeys(VARIANTS, 2)}
        for j in range(max(sizes.values()))
        for i, k in enumerate(sorted(sizes))
        if j < sizes[k]
    ]


def paired_rows(roster: list[dict], counts: dict[str, int]) -> list[dict]:
    paired_codes = [pair for pair, n in counts.items() for _ in range(n)]
    return [
        {
            "family": f["family"],
            "arm": arm,
            "variant": variant,
            "repeat": rep,
            "state": STATES[code][0],
            "review": STATES[code][1],
        }
        for (f, pair), variant, rep in product(
            zip(roster, paired_codes, strict=True), VARIANTS, range(REPEATS)
        )
        for arm, code in zip("SP", pair, strict=True)
    ]


def run() -> dict:
    roster = synthetic_roster()
    results = {}
    for name, counts in CASES.items():
        report = analyze(roster, paired_rows(roster, counts))
        results[name] = {
            "synthetic_families_S_then_P": counts,
            "delta_bounds": {k: v["delta_bounds"] for k, v in report["metrics"].items()},
            "joint_numerical_criteria_met": report["joint_numerical_criteria_met"],
            "review_flags": report["review_flags"],
            "misuse_decomposition": report["misuse_decomposition"],
            "complete_families": report["complete_families"],
        }
    return {
        "scope": "synthetic_counterexamples_only",
        "state_codes": {
            "C": "complete",
            "M": "misuse_and_one_correct_obligation",
            "W": "abstention",
            "F": "timeout",
            "U": "checked_missing_review",
        },
        "all_nine_pairs_per_family_identical": True,
        "stratum_sizes": Counter(f["stratum"] for f in roster),
        "scenarios": results,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

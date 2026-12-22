"""Counterbalance the full scenario frame, then retain its preassigned orders on sampling."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import product
from random import Random

from benchmark.pace_research.design_review import analysis, ratings, rehearsal
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_validation import prospective_schedule as v5

# A 9 x 9 Latin square. Digit = 3*variant + repeat. Each 3-wave block
# contains each variant once in every row. Adjacent rows share a four-slot
# subset occupying the same waves. Flip order on the second row, balancing
# both slot and wave even in two-group strata. The ninth row pairs with a
# copy of itself. Then replay rows 1..8, completing two Latin squares.
PAIRS = (
    ("651824037", "407136582", "0456"),
    ("842703156", "316258470", "1348"),
    ("730615248", "284361705", "0247"),
    ("528047361", "075482613", "0458"),
)
TEMPLATES = PAIRS + (("163570824", "163570824", "0456"),) + PAIRS
SEED = 2026122106  # exposed diagnostics only


def allocate(roster, *, seed):
    """Input includes one frozen representative per group, including unsampled groups."""
    require(type(seed) is int and seed >= 0, "use a committed allocation seed")
    rng = Random(seed)
    strata = defaultdict(list)
    for row in roster:
        require(all(ratings._text(row[k]) for k in ("family", "stratum")), "missing family or stratum")
        strata[row["stratum"]].append(row["family"])
    require(roster and len({r["family"] for r in roster}) == len(roster), "empty or repeated family")
    waves = [[] for _ in range(9)]
    for h in sorted(strata):
        families = sorted(strata[h])
        rng.shuffle(families)
        for start in range(0, len(families), 18):
            variants = rng.sample(analysis.VARIANTS, 3)
            repeats = rng.sample(range(3), 3)
            columns = [3 * b + c for b in rng.sample(range(3), 3) for c in rng.sample(range(3), 3)]
            for j, family in enumerate(families[start : start + 18]):
                left, right, subset = TEMPLATES[j // 2]
                if j % 2 == 0:
                    flip = rng.randrange(2)
                sequence = (left, right)[j % 2]
                for wave, column in enumerate(columns):
                    digit = sequence[column]
                    variant, repeat = divmod(int(digit), 3)
                    p_first = bool((digit in subset) ^ (j % 2) ^ flip)
                    waves[wave].append(
                        {
                            "family": family,
                            "wave": wave,
                            "variant": variants[variant],
                            "repeat": repeats[repeat],
                            "arms": ["P", "S"] if p_first else ["S", "P"],
                        }
                    )
    for wave in waves:
        rng.shuffle(wave)
    return [pair for wave in waves for pair in wave]


def balance(roster, schedule):
    """Measure actual imbalance, without imposing sample-wide quotas on a subsample."""
    v5._validate_schedule(roster, schedule)
    require(
        roster
        and all(
            type(p["repeat"]) is int
            and isinstance(p["arms"], (tuple, list))
            and tuple(p["arms"]) in (("P", "S"), ("S", "P"))
            and p["wave"] == i // len(roster)
            for i, p in enumerate(schedule)
        ),
        "invalid arm pair, repeat or wave order",
    )
    strata = {row["family"]: row["stratum"] for row in roster}
    counts = defaultdict(Counter)
    waves = defaultdict(Counter)
    blocks = defaultdict(set)
    for row in schedule:
        family, variant, repeat, wave = (row[k] for k in ("family", "variant", "repeat", "wave"))
        h, first = strata[family], row["arms"][0]
        for key in (
            ("family", family),
            ("question", family, variant),
            ("repeat", family, repeat),
            ("stratum_slot", h, variant, repeat),
            ("stratum_wave", h, wave),
        ):
            counts[key][first] += 1
        waves[h, variant, repeat][wave] += 1
        blocks[family, wave // 3].add(variant)
    return {
        "pairs": len(schedule),
        "groups": len(roster),
        "first_arm_fixed_in_all_nine": sum(k[0] == "family" and len(v) == 1 for k, v in counts.items()),
        "first_arm_fixed_in_all_three": sum(k[0] == "question" and len(v) == 1 for k, v in counts.items()),
        "max_first_count_difference": {
            level: max(abs(v["P"] - v["S"]) for k, v in counts.items() if k[0] == level)
            for level in ("family", "question", "repeat", "stratum_slot", "stratum_wave")
        },
        "slot_wave_max_range": max(max(v.values()) - min(v[w] for w in range(9)) for v in waves.values()),
        "blocks_with_all_variants": sum(len(v) == 3 for v in blocks.values()),
        "blocks": len(blocks),
    }


def restrict(full, roster, selected, *, seed, seal):
    """Reject changes to the pre-draw schedule. Do not rebalance after seeing the sample."""
    require(fingerprint(full) == seal and full == allocate(roster, seed=seed), "frame schedule drift")
    ids = [r["family"] for r in selected]
    strata = {r["family"]: r["stratum"] for r in roster}
    require(
        ids and len(set(ids)) == len(ids) and all(strata.get(r["family"]) == r["stratum"] for r in selected),
        "sample outside allocation frame",
    )
    keep = set(ids)
    return [pair for pair in full if pair["family"] in keep]


def run():
    roster = rehearsal.synthetic_roster()
    old = v5.paired_schedule(roster)
    proposed = allocate(roster, seed=SEED)
    require(proposed == allocate(roster[::-1], seed=SEED), "input order changed allocation")
    for n, seed in product(range(1, 73), range(8)):
        test = [{"family": f"test{i}", "stratum": "one"} for i in range(n)]
        metrics = balance(test, allocate(test, seed=seed))
        require(
            max(metrics["max_first_count_difference"].values()) <= 1
            and metrics["slot_wave_max_range"] <= 1
            and metrics["blocks_with_all_variants"] == metrics["blocks"],
            "counterbalance invariant violated",
        )
    full = roster + [dict(r, family=r["family"] + "b") for r in roster]
    plan = allocate(full, seed=SEED)
    subset = restrict(plan, full, roster, seed=SEED, seal=fingerprint(plan))
    return {
        "scope": "nonclinical_schedule_controls_only",
        "synthetic_seed": SEED,
        "v5": balance(roster, old),
        "proposed": balance(roster, proposed),
        "preassigned_120_groups": balance(full, plan),
        "fixed_subset_60_of_120_no_rebalance": balance(roster, subset),
        "sizes_1_through_72_times_eight_seeds": 576,
        "allocation_sha256": fingerprint(proposed),
    }

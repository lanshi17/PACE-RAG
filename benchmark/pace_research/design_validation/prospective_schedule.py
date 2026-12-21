"""Compare the frozen draft schedule with a prospective within-stratum counterbalance."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import product
import random

from benchmark.pace_research.design_review.analysis import REPEATS, VARIANTS
from benchmark.pace_research.design_review.schedule import (
    paired_schedule as legacy_schedule,
)

SEED = 20261221
WAVES = REPEATS * len(VARIANTS)
SLOTS = tuple(product(VARIANTS, range(REPEATS)))
COPRIME_STEPS = (1, 2, 4, 5, 7, 8)


def paired_schedule(roster: list[dict], *, seed: int = SEED) -> list[dict]:
    """Counterbalance the nine variant-repeat pairs over waves within each stratum.

    Every family receives each pair once. Family-specific cyclic offsets spread each
    pair across waves, while arm order is balanced by family within each stratum.
    The caller must retain the allocation privately and execute each P/S pair adjacent.
    """
    if type(seed) is not int:
        raise ValueError("integer seed required")
    strata: dict[str, list[str]] = defaultdict(list)
    seen = set()
    for row in roster:
        family, stratum = row.get("family"), row.get("stratum")
        if not isinstance(family, str) or not family.strip() or family in seen:
            raise ValueError("missing or duplicate family")
        if not isinstance(stratum, str) or not stratum.strip():
            raise ValueError("missing stratum")
        seen.add(family)
        strata[stratum].append(family)
    if not strata or any(len(families) < 2 for families in strata.values()):
        raise ValueError("each stratum needs at least two independent families")

    rng = random.Random(seed)
    waves: list[list[dict]] = [[] for _ in range(WAVES)]
    for stratum in sorted(strata):
        families = sorted(strata[stratum])
        rng.shuffle(families)
        slot_order = list(SLOTS)
        rng.shuffle(slot_order)
        offset = rng.randrange(WAVES)
        step = rng.choice(COPRIME_STEPS)
        arm_phase = rng.randrange(2)
        for family_index, family in enumerate(families):
            for wave in range(WAVES):
                variant, repeat = slot_order[
                    (wave + family_index * step + offset) % WAVES
                ]
                arms = ("P", "S") if (family_index + arm_phase) % 2 == 0 else ("S", "P")
                waves[wave].append(
                    {
                        "wave": wave,
                        "family": family,
                        "variant": variant,
                        "repeat": repeat,
                        "arms": arms,
                    }
                )
    for wave in waves:
        rng.shuffle(wave)
    return [row for wave in waves for row in wave]


def _validate_schedule(roster: list[dict], schedule: list[dict]) -> None:
    family_stratum = {row["family"]: row["stratum"] for row in roster}
    expected = Counter(
        (family, variant, repeat)
        for family in family_stratum
        for variant, repeat in SLOTS
    )
    actual = Counter((row["family"], row["variant"], row["repeat"]) for row in schedule)
    if actual != expected or len(schedule) != len(roster) * WAVES:
        raise ValueError("schedule does not assign each family all nine pairs once")
    if any(
        type(row["wave"]) is not int
        or not 0 <= row["wave"] < WAVES
        or set(row["arms"]) != {"P", "S"}
        or family_stratum.get(row["family"]) is None
        for row in schedule
    ):
        raise ValueError("invalid wave, arm order or family")
    if Counter((row["family"], row["wave"]) for row in schedule) != Counter(
        product(family_stratum, range(WAVES))
    ):
        raise ValueError("family appears more than once or is absent in a wave")


def _balance(roster: list[dict], schedule: list[dict]) -> dict:
    family_stratum = {row["family"]: row["stratum"] for row in roster}
    wave_counts: dict[tuple[str, str, int], Counter] = defaultdict(Counter)
    first_counts: dict[tuple[str, str], Counter] = defaultdict(Counter)
    condition_waves: dict[tuple[str, str, int], set[int]] = defaultdict(set)
    for row in schedule:
        stratum = family_stratum[row["family"]]
        slot = row["variant"], row["repeat"]
        wave_counts[stratum, *slot][row["wave"]] += 1
        first_counts[stratum, *slot][row["arms"][0]] += 1
        condition_waves[stratum, *slot].add(row["wave"])

    counts_by_stratum = Counter(family_stratum.values())
    cell_ranges = []
    max_slot_wave_range = 0
    max_arm_order_imbalance = 0
    for stratum, n in counts_by_stratum.items():
        for variant, repeat in SLOTS:
            counts = [wave_counts[stratum, variant, repeat][w] for w in range(WAVES)]
            cell_ranges.append(max(counts) - min(counts))
            max_slot_wave_range = max(max_slot_wave_range, max(counts) - min(counts))
            arms = first_counts[stratum, variant, repeat]
            max_arm_order_imbalance = max(
                max_arm_order_imbalance,
                abs(arms["P"] - arms["S"]),
            )
            if (
                len(condition_waves[stratum, variant, repeat]) < 2
                or max(counts) - min(counts) > 1
            ):
                raise ValueError("variant-repeat pair is wave-locked or imbalanced")

    legacy = legacy_schedule(roster)
    legacy_condition_waves: dict[tuple[str, str, int], set[int]] = defaultdict(set)
    for row in legacy:
        condition = (
            family_stratum[row["family"]],
            row["variant"],
            row["repeat"],
        )
        legacy_condition_waves[condition].add(row["wave"])

    return {
        "families": len(roster),
        "strata": len(counts_by_stratum),
        "stratum_sizes": dict(sorted(counts_by_stratum.items())),
        "scheduled_pairs": len(schedule),
        "waves": WAVES,
        "legacy_condition_wave_cells_mixed": sum(
            len(legacy_condition_waves[stratum, *slot]) > 1
            for stratum in counts_by_stratum
            for slot in SLOTS
        ),
        "prospective_condition_wave_cells_mixed": sum(
            len(condition_waves[stratum, *slot]) > 1
            for stratum in counts_by_stratum
            for slot in SLOTS
        ),
        "condition_wave_cells": len(counts_by_stratum) * len(SLOTS),
        "max_wave_count_range_within_condition": max_slot_wave_range,
        "max_arm_order_imbalance_within_condition": max_arm_order_imbalance,
        "wave_count_ranges": sorted(set(cell_ranges)),
    }


def compare(roster: list[dict]) -> dict:
    old = legacy_schedule(roster)
    new = paired_schedule(roster)
    _validate_schedule(roster, new)
    _validate_schedule(roster, old)
    balance = _balance(roster, new)
    if (
        balance["prospective_condition_wave_cells_mixed"]
        != balance["condition_wave_cells"]
    ):
        raise ValueError("not every stratum-condition cell spans multiple waves")
    if balance["max_arm_order_imbalance_within_condition"] > 1:
        raise ValueError("arm order is not balanced within conditions")
    return {
        "scope": "synthetic_schedule_only_no_hidden_roster_or_outcome_data",
        "seed": SEED,
        "legacy_schedule_sha256": _digest(old),
        "prospective_schedule_sha256": _digest(new),
        "input_order_invariant": new == paired_schedule(roster[::-1]),
        "balance": balance,
    }


def _digest(value: object) -> str:
    import hashlib
    import json

    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(payload).hexdigest()


def run() -> dict:
    from benchmark.pace_research.design_review.rehearsal import synthetic_roster

    return compare(synthetic_roster())


if __name__ == "__main__":
    import json

    print(json.dumps(run(), ensure_ascii=False, indent=2, sort_keys=True))

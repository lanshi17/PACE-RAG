"""Pair order for an isolated custodian. Never send obligation counts or arm IDs to a reviewer."""

from collections import defaultdict
from itertools import product

import numpy as np

from benchmark.pace_research.design_review.analysis import REPEATS, SEED, VARIANTS, roster_index


def paired_schedule(roster: list[dict]) -> list[dict]:
    """Interleave families in nine waves. Alternate the starting arm and balance within stratum."""
    strata = defaultdict(list)
    for family, row in roster_index(roster).items():
        strata[row["stratum"]].append(family)
    rng = np.random.default_rng(SEED)
    waves = [[] for _ in range(REPEATS * len(VARIANTS))]
    for label in sorted(strata):
        families = sorted(strata[label])
        rng.shuffle(families)
        phase = int(rng.integers(2))
        slots = list(product(VARIANTS, range(REPEATS)))
        rng.shuffle(slots)
        for index, family in enumerate(families):
            for wave, (variant, repeat) in enumerate(slots):
                arms = ("P", "S") if (index + phase + wave) % 2 == 0 else ("S", "P")
                waves[wave].append(
                    {"wave": wave, "family": family, "variant": variant, "repeat": repeat, "arms": arms}
                )
    for wave in waves:
        rng.shuffle(wave)
    return [pair for wave in waves for pair in wave]

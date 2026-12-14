"""Statistical aggregation: mean, 95% CI, paired bootstrap.

Per the unified experimental controls: at least 3 repeats per cell, report
mean, 95% confidence interval, and paired bootstrap significance for the
primary system-vs-baseline comparison.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

import numpy as np


@dataclass
class MeanCI:
    mean: float
    lo: float
    hi: float
    n: int

    def __str__(self) -> str:
        return f"{self.mean:.4f} [{self.lo:.4f}, {self.hi:.4f}]"


def mean_ci(values: list[float], alpha: float = 0.05) -> MeanCI:
    arr = np.asarray(values, dtype=float)
    n = len(arr)
    if n == 0:
        return MeanCI(0.0, 0.0, 0.0, 0)
    mean = float(arr.mean())
    if n < 2:
        return MeanCI(mean, mean, mean, n)
    # bootstrap CI over the mean (robust for small n)
    boot = []
    rng = np.random.default_rng(0)
    for _ in range(2000):
        sample = rng.choice(arr, size=n, replace=True)
        boot.append(float(sample.mean()))
    lo = float(np.percentile(boot, 100 * alpha / 2))
    hi = float(np.percentile(boot, 100 * (1 - alpha / 2)))
    return MeanCI(mean, lo, hi, n)


def paired_bootstrap(
    ours: list[float],
    baseline: list[float],
    *,
    n_boot: int = 10000,
    seed: int = 0,
) -> dict[str, float]:
    """Paired bootstrap on per-item paired scores.

    Returns the mean difference, its 95% CI, and a two-sided p-value for the
    null hypothesis that the mean difference is zero. Items must be aligned
    (same questions in the same order); a ragged pair is rejected rather than
    truncated, because silently dropping items fabricates a contrast.
    """
    a = np.asarray(ours, dtype=float)
    b = np.asarray(baseline, dtype=float)
    if a.shape != b.shape:
        raise ValueError(
            f"paired_bootstrap needs equal-length aligned lists; got {a.size} and {b.size}"
        )
    n = int(a.size)
    if n == 0:
        raise ValueError("paired_bootstrap needs at least one paired item")
    diff = a - b
    observed = float(diff.mean())
    rng = np.random.default_rng(seed)
    boot_means = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, size=n)
        boot_means.append(float(diff[idx].mean()))
    boot_means = np.asarray(boot_means)
    lo = float(np.percentile(boot_means, 2.5))
    hi = float(np.percentile(boot_means, 97.5))
    # Correct two-sided bootstrap p-value: shift the resampled distribution to be
    # centered at zero (the null), then measure tail mass beyond +/- observed.
    null_centered = boot_means - observed
    extreme = float(np.mean(np.abs(null_centered) >= abs(observed)))
    p = (extreme * n_boot + 1) / (n_boot + 1)
    return {
        "mean_diff": observed,
        "ci_lo": lo,
        "ci_hi": hi,
        "p_value": p,
        "n": n,
        "significant": bool(lo > 0 or hi < 0),
    }


def aggregate_repeats(per_repeat: list[list[float]]) -> dict[str, object]:
    """Aggregate per-item scores across R repeats.

    per_repeat[r] = list of per-item scores for repeat r. Returns per-repeat
    means, their mean/CI, and pooled per-item mean (for paired tests).
    """
    repeat_means = [float(np.mean(r)) if r else 0.0 for r in per_repeat]
    ci = mean_ci(repeat_means)
    # Ragged repeats (partial completion) must not index past the shortest repeat.
    min_len = min((len(r) for r in per_repeat), default=0)
    pooled = [float(np.mean([per_repeat[r][i] for r in range(len(per_repeat))]))
              for i in range(min_len)] if min_len else []
    return {
        "repeat_means": repeat_means,
        "mean": ci.mean,
        "ci_lo": ci.lo,
        "ci_hi": ci.hi,
        "n_repeats": len(per_repeat),
        "pooled_item_mean": pooled,
    }

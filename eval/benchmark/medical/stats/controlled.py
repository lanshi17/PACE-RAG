"""Question-level estimates for controlled generation experiments."""

from statistics import mean

import numpy as np


def question_scores(rows: list[dict], metric: str) -> dict[str, float]:
    groups: dict[str, list[float]] = {}
    for row in rows:
        value = row.get(metric)
        if value is not None:
            groups.setdefault(row["qid"], []).append(value)
    return {qid: mean(values) for qid, values in sorted(groups.items())}


def conflict_f1_bootstrap(rows: list[dict]) -> tuple[float, np.ndarray] | None:
    """Pool repeat-mean confusion counts; bootstrap questions within each label."""
    positive = list(question_scores([r for r in rows if r["is_conflict"]], "conflict_signal").values())
    negative = list(question_scores([r for r in rows if not r["is_conflict"]], "conflict_signal").values())
    if not positive or not negative:
        return None
    # With the same question IDs in each label, all systems draw the same
    # positions and the resulting bootstrap scores can be paired.
    rng = np.random.default_rng(0)
    draws_pos = rng.integers(len(positive), size=(10_000, len(positive)))
    draws_neg = rng.integers(len(negative), size=(10_000, len(negative)))
    tp = np.asarray(positive)[draws_pos].sum(axis=1)
    fp = np.asarray(negative)[draws_neg].sum(axis=1)
    observed = 2 * sum(positive) / (len(positive) + sum(positive) + sum(negative))
    return observed, 2 * tp / (len(positive) + tp + fp)


def bootstrap_ci95(samples: np.ndarray) -> list[float]:
    return np.percentile(samples, [2.5, 97.5]).tolist()


def paired_conflict_f1(ours: tuple[float, np.ndarray], baseline: tuple[float, np.ndarray], n: int) -> dict:
    delta = ours[0] - baseline[0]
    sampled = ours[1] - baseline[1]
    lo, hi = bootstrap_ci95(sampled)
    extreme = np.count_nonzero(np.abs(sampled - delta) >= abs(delta))
    return {"mean_diff": delta, "ci_lo": lo, "ci_hi": hi,
            "p_value": float((1 + extreme) / (len(sampled) + 1)), "n": n}

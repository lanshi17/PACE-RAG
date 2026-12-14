from __future__ import annotations

import pytest

from benchmark.medical.stats import mean_ci, paired_bootstrap
from benchmark.medical.stats.controlled import (
    conflict_f1_bootstrap,
    paired_conflict_f1,
    question_scores,
)


def test_paired_bootstrap_reports_null_for_identical_arms() -> None:
    scores = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0]

    result = paired_bootstrap(scores, scores, n_boot=200)

    assert result["mean_diff"] == 0.0
    assert result["n"] == len(scores)
    assert result["significant"] is False


def test_paired_bootstrap_fails_closed_on_ragged_lists() -> None:
    with pytest.raises(ValueError, match="equal-length"):
        paired_bootstrap([1.0, 1.0, 1.0, 0.0], [0.0, 0.0], n_boot=200)


def test_paired_bootstrap_rejects_empty_input() -> None:
    with pytest.raises(ValueError, match="at least one paired item"):
        paired_bootstrap([], [], n_boot=200)


def test_paired_bootstrap_detects_a_large_paired_gap() -> None:
    ours = [1.0] * 40
    baseline = [0.0] * 40

    result = paired_bootstrap(ours, baseline, n_boot=500)

    assert result["mean_diff"] == 1.0
    assert result["ci_lo"] == 1.0 and result["ci_hi"] == 1.0
    assert result["significant"] is True


def test_question_scores_average_repeats_per_question() -> None:
    rows = [
        {"qid": "q1", "acc": 1.0},
        {"qid": "q1", "acc": 0.0},
        {"qid": "q2", "acc": 1.0},
        {"qid": "q3", "acc": None},
    ]

    assert question_scores(rows, "acc") == {"q1": 0.5, "q2": 1.0}


def test_conflict_f1_is_undefined_with_one_label_only() -> None:
    rows = [{"qid": "q1", "is_conflict": True, "conflict_signal": 1.0}]

    assert conflict_f1_bootstrap(rows) is None


def test_conflict_f1_bootstrap_draws_match_the_question_count() -> None:
    rows = [
        {"qid": "p1", "is_conflict": True, "conflict_signal": 1.0},
        {"qid": "p2", "is_conflict": True, "conflict_signal": 0.0},
        {"qid": "n1", "is_conflict": False, "conflict_signal": 0.0},
    ]

    observed, samples = conflict_f1_bootstrap(rows)

    assert 0.0 <= observed <= 1.0
    assert samples.shape == (10_000,)
    assert float(samples.min()) >= 0.0 and float(samples.max()) <= 1.0


def test_paired_conflict_f1_matches_the_point_estimate() -> None:
    ours = conflict_f1_bootstrap([
        {"qid": "p1", "is_conflict": True, "conflict_signal": 1.0},
        {"qid": "n1", "is_conflict": False, "conflict_signal": 0.0},
    ])
    baseline = conflict_f1_bootstrap([
        {"qid": "p1", "is_conflict": True, "conflict_signal": 0.0},
        {"qid": "n1", "is_conflict": False, "conflict_signal": 1.0},
    ])
    assert ours is not None and baseline is not None

    paired = paired_conflict_f1(ours, baseline, n=2)

    assert paired["mean_diff"] == pytest.approx(ours[0] - baseline[0])
    assert paired["n"] == 2


def test_mean_ci_of_one_value_has_no_spread() -> None:
    ci = mean_ci([0.5])

    assert (ci.mean, ci.lo, ci.hi, ci.n) == (0.5, 0.5, 0.5, 1)

from collections import Counter, defaultdict

import pytest

from benchmark.pace_research.design_review.analysis import VARIANTS
from benchmark.pace_research.design_review.rehearsal import synthetic_roster
from benchmark.pace_research.design_validation import prospective_schedule


def test_prospective_schedule_breaks_condition_wave_lock_and_balances_pair_order():
    roster = synthetic_roster()
    schedule = prospective_schedule.paired_schedule(roster)
    assert schedule == prospective_schedule.paired_schedule(roster[::-1])
    assert len(schedule) == 540

    family_stratum = {row["family"]: row["stratum"] for row in roster}
    condition_waves = defaultdict(set)
    first_arm = defaultdict(Counter)
    wave_count = defaultdict(Counter)
    for row in schedule:
        group = family_stratum[row["family"]]
        condition = (group, row["variant"], row["repeat"])
        condition_waves[condition].add(row["wave"])
        first_arm[condition][row["arms"][0]] += 1
        wave_count[condition][row["wave"]] += 1

    assert len(condition_waves) == 16 * 9
    assert all(len(waves) > 1 for waves in condition_waves.values())
    assert all(abs(x["P"] - x["S"]) <= 1 for x in first_arm.values())
    assert all(
        max(x.get(wave, 0) for wave in range(9))
        - min(x.get(wave, 0) for wave in range(9))
        <= 1
        for x in wave_count.values()
    )

    audit = prospective_schedule.compare(roster)
    assert audit["balance"]["legacy_condition_wave_cells_mixed"] == 0
    assert audit["balance"]["prospective_condition_wave_cells_mixed"] == 144
    assert audit["input_order_invariant"] is True


def test_prospective_schedule_rejects_singleton_strata_and_duplicate_families():
    with pytest.raises(ValueError, match="at least two"):
        prospective_schedule.paired_schedule([{"family": "a", "stratum": "only"}])
    with pytest.raises(ValueError, match="duplicate"):
        prospective_schedule.paired_schedule(
            [{"family": "a", "stratum": "x"}, {"family": "a", "stratum": "x"}]
        )


def test_prospective_schedule_covers_all_nine_pairs_for_odd_stratum_size():
    roster = [{"family": f"f{i}", "stratum": "odd"} for i in range(3)]
    schedule = prospective_schedule.paired_schedule(roster)
    assert len(schedule) == 27
    for family in (row["family"] for row in roster):
        rows = [row for row in schedule if row["family"] == family]
        assert len({(row["variant"], row["repeat"]) for row in rows}) == 9
        assert len({row["wave"] for row in rows}) == 9
    counts = Counter(row["arms"][0] for row in schedule)
    assert abs(counts["P"] - counts["S"]) <= 9


@pytest.mark.parametrize("family_count", [2, 3, 4, 8, 9, 10, 16, 32])
def test_prospective_schedule_preserves_balance_across_stratum_sizes(family_count):
    roster = [
        {
            "family": f"f{i:02d}",
            "stratum": "stratum",
            "required": {variant: 1 for variant in VARIANTS},
        }
        for i in range(family_count)
    ]
    audit = prospective_schedule.compare(roster)
    balance = audit["balance"]
    assert balance["prospective_condition_wave_cells_mixed"] == 9
    assert balance["max_wave_count_range_within_condition"] <= 1
    assert balance["max_arm_order_imbalance_within_condition"] <= 1

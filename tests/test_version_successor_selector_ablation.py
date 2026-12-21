from __future__ import annotations

from pathlib import Path

import pytest

from benchmark.pace_research.version_successor_selector_ablation import (
    _source_version_policy_ids,
    run,
)


def test_successor_policy_protects_only_terminal_source_candidates() -> None:
    reserve, suppressed = _source_version_policy_ids(
        [426, 291, 542, 900],
        {
            426: "cardiac-2006",
            291: "cardiac-2013",
            542: "cardiac-2023",
            900: "unrelated",
        },
        {"cardiac-2006": "cardiac-2013", "cardiac-2013": "cardiac-2023"},
        comparison_intent=False,
    )

    assert reserve == {542}
    assert suppressed == {426, 291}


def test_successor_policy_does_nothing_without_a_successor_candidate() -> None:
    assert _source_version_policy_ids(
        [426, 900],
        {426: "cardiac-2006", 900: "unrelated"},
        {"cardiac-2006": "cardiac-2013", "cardiac-2013": "cardiac-2023"},
        comparison_intent=False,
    ) == (set(), set())


def test_explicit_version_comparison_preserves_both_sides() -> None:
    assert _source_version_policy_ids(
        [426, 542],
        {426: "cardiac-2006", 542: "cardiac-2023"},
        {"cardiac-2006": "cardiac-2013", "cardiac-2013": "cardiac-2023"},
        comparison_intent=True,
    ) == (set(), set())


@pytest.mark.skipif(
    not Path("docs/archive/2026-12-01/pace-incomplete-view-retrieval-replay-v5-metadata.json").is_file(),
    reason="version-aware frozen replay is unavailable",
)
def test_fifty_question_version_successor_factorial_reproduces_baseline(
    tmp_path: Path,
) -> None:
    payload = run(output_path=tmp_path / "version-successor-ablation.json")

    assert payload["external_requests"] == 0
    assert payload["metadata_version"] == "pace-metadata-20261030-v3"
    assert payload["question_count"] == 50
    assert payload["summary"]["baseline"]["macro_claim_overlap"]["mean"] == 0.8834
    assert all(
        arm["selection"]["budget"]["within_budget"]
        for row in payload["rows"]
        for arm in row["arms"].values()
    )
    target = next(row for row in payload["rows"] if row["question_id"] == "PU-L2-019")
    assert target["successor_reserve_ids"] == [542]
    assert target["superseded_omission_ids"] == [426]

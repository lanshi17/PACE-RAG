from __future__ import annotations

import pytest

from benchmark.pace_research.facet_boundary_reserve_ablation import (
    EVIDENCE_STORE,
    SOURCE,
    _expanded_protected_ids,
    run,
)
from benchmark.pace_research.incomplete_view_retrieval_experiment import (
    DEFAULT_DATASET,
)


def test_boundary_reserves_only_expand_protection_for_multi_query_search() -> None:
    assert _expanded_protected_ids([[1, 2, 3]], [1, 2, 3], {2}) == {2}
    assert _expanded_protected_ids(
        [[1, 2, 3], [4, 5, 6]], [1, 2, 3, 4, 5, 6], {2}
    ) == {1, 2, 3, 4, 6}


def test_boundary_policy_rejects_boundary_missing_from_frozen_pool() -> None:
    with pytest.raises(ValueError, match="boundary candidates are missing"):
        _expanded_protected_ids([[1, 2, 3], [4, 5, 6]], [1, 2, 3], set())


@pytest.mark.skipif(
    not SOURCE.is_file()
    or not DEFAULT_DATASET.is_file()
    or not (EVIDENCE_STORE / "evidence.sqlite3").is_file(),
    reason="local frozen replay inputs are unavailable",
)
def test_fifty_question_replay_reproduces_baseline_and_emits_paired_result(
    tmp_path,
) -> None:
    payload = run(output_path=tmp_path / "reserve-ablation.json")

    assert payload["external_requests"] == 0
    assert payload["status"] == "completed_posthoc_no_requests"
    assert len(payload["rows"]) == 50
    target = next(row for row in payload["rows"] if row["question_id"] == "PU-L2-019")
    assert 542 not in target["arms"]["baseline"]["anchor_ids"]
    assert 542 in target["arms"]["expanded_boundary_reserves"]["anchor_ids"]
    assert target["arms"]["baseline"]["metrics"]["gold_source_recall"] == 0.5
    assert (
        target["arms"]["expanded_boundary_reserves"]["metrics"]["gold_source_recall"]
        == 1.0
    )
    assert all(
        arm["budget"]["within_budget"]
        for row in payload["rows"]
        for arm in row["arms"].values()
    )

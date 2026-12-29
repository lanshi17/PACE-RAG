from __future__ import annotations

from pathlib import Path

import pytest

from benchmark.pace_research.facet_endpoint_reserve_factorial import (
    EVIDENCE_STORE,
    SOURCE,
    _protected_ids,
    run,
)
from benchmark.pace_research.incomplete_view_retrieval_experiment import (
    DEFAULT_DATASET,
)


def test_query_head_and_tail_reserve_factors_are_independent() -> None:
    rankings = [[1, 2, 3], [4, 5, 6]]
    candidate_ids = [1, 2, 4, 5, 6, 3]
    existing = {3}

    assert _protected_ids(
        rankings, candidate_ids, existing, protect_heads=False, protect_tails=False
    ) == {3}
    assert _protected_ids(
        rankings, candidate_ids, existing, protect_heads=True, protect_tails=False
    ) == {1, 3, 4}
    assert _protected_ids(
        rankings, candidate_ids, existing, protect_heads=False, protect_tails=True
    ) == {3, 6}
    assert _protected_ids(
        rankings, candidate_ids, existing, protect_heads=True, protect_tails=True
    ) == {1, 3, 4, 6}


def test_single_query_does_not_apply_facet_endpoint_reserves() -> None:
    assert _protected_ids(
        [[1, 2, 3]],
        [1, 2, 3],
        {2},
        protect_heads=True,
        protect_tails=True,
    ) == {2}


@pytest.mark.skipif(
    not SOURCE.is_file()
    or not DEFAULT_DATASET.is_file()
    or not (EVIDENCE_STORE / "evidence.sqlite3").is_file(),
    reason="local frozen replay inputs are unavailable",
)
def test_fifty_question_factorial_replays_baseline_before_scoring(tmp_path) -> None:
    payload = run(output_path=tmp_path / "endpoint-reserve-factorial.json")

    assert payload["external_requests"] == 0
    assert len(payload["rows"]) == 50
    target = next(row for row in payload["rows"] if row["question_id"] == "PU-L2-019")
    assert 542 in target["head_candidate_ids"]
    assert 542 not in target["tail_candidate_ids"]
    assert 542 in target["arms"]["head_only"]["anchor_ids"]
    assert 542 not in target["arms"]["tail_only"]["anchor_ids"]
    assert all(
        arm["budget"]["within_budget"]
        for row in payload["rows"]
        for arm in row["arms"].values()
    )


@pytest.mark.skipif(
    not Path("docs/archive/2026-12-01/pace-incomplete-view-retrieval-replay-v4-metadata.json").is_file()
    or not DEFAULT_DATASET.is_file()
    or not (EVIDENCE_STORE / "evidence.sqlite3").is_file(),
    reason="version-aware frozen replay inputs are unavailable",
)
def test_metadata_aware_factorial_uses_current_version_gates(tmp_path) -> None:
    source = Path("docs/archive/2026-12-01/pace-incomplete-view-retrieval-replay-v4-metadata.json")
    metadata = Path(
        "eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata"
    )
    payload = run(
        output_path=tmp_path / "versioned-factorial.json",
        source_path=source,
        metadata_path=metadata,
    )

    assert payload["metadata_enabled"] is True
    assert payload["metadata_version"] == "pace-metadata-20261030-v3"
    target = next(row for row in payload["rows"] if row["question_id"] == "PU-L2-019")
    assert 542 not in target["arms"]["baseline"]["anchor_ids"]
    assert 542 in target["arms"]["head_only"]["anchor_ids"]
    assert all(
        arm["budget"]["within_budget"]
        for row in payload["rows"]
        for arm in row["arms"].values()
    )

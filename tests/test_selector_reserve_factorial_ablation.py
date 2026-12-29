from __future__ import annotations

from pathlib import Path

import pytest

from benchmark.pace_research.selector_reserve_factorial_ablation import (
    _select_candidates,
    _policy_inputs,
)
from prenatal_rag.evidence.metadata import load_metadata
from prenatal_rag.evidence_store import EvidenceStore


def test_factorial_controls_separate_rank_cap_from_reserve_bonus() -> None:
    candidate_ids = [1, 2, 3, 4, 5, 6, 542]
    baseline_reserves = {2, 4}

    baseline = _policy_inputs(
        candidate_ids,
        baseline_reserves,
        target_anchor=542,
        rank_cap_enabled=False,
        protect_reserve=False,
    )
    rank_only = _policy_inputs(
        candidate_ids,
        baseline_reserves,
        target_anchor=542,
        rank_cap_enabled=True,
        protect_reserve=False,
    )
    reserve_only = _policy_inputs(
        candidate_ids,
        baseline_reserves,
        target_anchor=542,
        rank_cap_enabled=False,
        protect_reserve=True,
    )
    both = _policy_inputs(
        candidate_ids,
        baseline_reserves,
        target_anchor=542,
        rank_cap_enabled=True,
        protect_reserve=True,
    )

    assert baseline == (candidate_ids, baseline_reserves)
    assert rank_only == ([1, 2, 3, 4, 5, 542, 6], baseline_reserves)
    assert reserve_only == (candidate_ids, baseline_reserves | {542})
    assert both == ([1, 2, 3, 4, 5, 542, 6], baseline_reserves | {542})


def test_rank_cap_never_demotes_anchor_already_inside_target_slot() -> None:
    candidate_ids = [1, 2, 3, 4, 542, 5, 6]

    ranked_ids, _ = _policy_inputs(
        candidate_ids,
        set(),
        target_anchor=542,
        rank_cap_enabled=True,
        protect_reserve=False,
    )

    assert ranked_ids == candidate_ids


def test_rank_promotion_rejects_target_outside_frozen_pool() -> None:
    with pytest.raises(ValueError, match="absent from the frozen candidate pool"):
        _policy_inputs(
            [1, 2, 3],
            {2},
            target_anchor=542,
            rank_cap_enabled=True,
            protect_reserve=False,
        )


def test_version_metadata_downgrades_superseded_cardiac_source() -> None:
    store_path = Path("tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store")
    metadata_path = Path(
        "eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata"
    )
    with EvidenceStore(store_path, read_only=True) as store:
        metadata = load_metadata(metadata_path, store=store)
        selected = _select_candidates([426, 542], set(), store, metadata=metadata)

    by_anchor = {int(step["anchor_id"]): step for step in selected["trace"]}
    assert by_anchor[426]["bucket"] == "comparative"
    assert by_anchor[542]["bucket"] == "primary_support"

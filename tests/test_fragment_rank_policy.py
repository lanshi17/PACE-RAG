from dataclasses import replace

import pytest

from benchmark.pace_research.fragment_rank_policy import apply_fragment_policy
from benchmark.pace_research.fragment_rank_policy_replay_check import selected_items_equivalent
from prenatal_rag.evidence.joint_selection import JointCandidate


def test_policies_match_frozen_experiment_and_preserve_provenance():
    candidates = [
        JointCandidate(id='4:1', text='a', source_id='s', retrieval_rank=7,
                       relevance=0.4, metadata={'anchor_id': 4}),
        JointCandidate(id='5:0', text='b', source_id='t', retrieval_rank=3,
                       relevance=0.8, metadata={'anchor_id': 5}),
    ]
    baseline = apply_fragment_policy(candidates, policy='baseline')
    ranked = apply_fragment_policy(candidates, policy='rank_only')
    weighted = apply_fragment_policy(candidates, policy='rank_plus_relevance')
    assert baseline == candidates and baseline is not candidates
    assert ranked == [replace(c, retrieval_rank=i + 1) for i, c in enumerate(candidates)]
    assert weighted == [replace(c, retrieval_rank=i + 1, relevance=round((2-i)/2, 9))
                        for i, c in enumerate(candidates)]
    assert candidates[0].retrieval_rank == 7 and candidates[0].relevance == 0.4
    assert weighted[0].metadata == {'anchor_id': 4}


def test_empty_and_invalid_policies():
    assert apply_fragment_policy([], policy='rank_plus_relevance') == []
    with pytest.raises(ValueError, match='unknown'):
        apply_fragment_policy([], policy='invalid')
    candidate = JointCandidate(id='1', text='text', source_id='s', retrieval_rank=1)
    with pytest.raises(ValueError, match='unique'):
        apply_fragment_policy([candidate, candidate], policy='rank_only')


def test_replay_comparison_accepts_legacy_missing_line_but_requires_current_line():
    current = [{'anchor_id': '1', 'text': 'evidence', 'line': '[E1] evidence'}]
    historical = [{'anchor_id': '1', 'text': 'evidence'}]
    assert selected_items_equivalent(current, historical)
    assert not selected_items_equivalent([{'anchor_id': '1', 'text': 'changed', 'line': '[E1] evidence'}], historical)
    assert not selected_items_equivalent([{'anchor_id': '1', 'text': 'evidence', 'line': ''}], historical)

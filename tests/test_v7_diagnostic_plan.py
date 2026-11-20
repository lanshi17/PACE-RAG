from __future__ import annotations

import pytest

from benchmark.pace_research.v7_diagnostic_plan import build_plan, build_prompt_ablation_plan, select_development_cases


def test_development_selection_ignores_scores_and_gold():
    cases = [
        {'question_id': f'{level}-{n}', 'difficulty': level, 'score': 3 - n, 'gold': 'irrelevant'}
        for level in ('L1', 'L2', 'L3', 'L4') for n in (3, 1, 2)
    ]
    chosen = select_development_cases(cases)
    assert [row['question_id'] for row in chosen] == [f'{level}-{n}' for level in ('L1','L2','L3','L4') for n in (1,2)]
    for row in cases:
        row['score'], row['gold'] = 999, 'changed'
    assert [row['question_id'] for row in select_development_cases(cases)] == [row['question_id'] for row in chosen]
    with pytest.raises(ValueError, match='duplicate'):
        select_development_cases(cases + [cases[0]])


def test_real_development_plan_is_not_executable_and_reserves_both_arms():
    plan = build_plan()
    assert plan['status'] == 'offline_estimate_not_executable'
    assert plan['external_requests'] == 0
    assert plan['question_count'] == 8
    assert plan['generation_reuse'] is False and plan['judge_reuse'] is False
    assert plan['estimate']['n_generation_requests'] == 16
    assert plan['estimate']['n_answer_judge_requests'] == 16
    assert plan['estimate']['n_safety_judge_requests'] == 4
    assert plan['estimate']['reserved_cost_usd_upper_bound'] > 0


def test_prompt_ablation_plan_changes_only_prompt_and_shares_pace_context():
    plan=build_prompt_ablation_plan()
    assert plan['status']=='offline_estimate_not_executable'
    assert plan['external_requests']==0
    assert plan['question_ids']==['PU-L1-001','PU-L2-017','PU-L3-024','PU-L4-001']
    assert plan['same_pace_selected_evidence_for_both_arms'] is True
    assert plan['prompts']['PACE']=='pace-v7-evidence-detail-fidelity'
    assert plan['prompts']['ReMe']=='pace-v4-evidence-linked-completeness'
    assert plan['estimate']['n_generation_requests']==8
    assert plan['estimate']['n_answer_judge_requests']==8
    assert plan['estimate']['n_safety_judge_requests']==2


def test_prompt_ablation_can_skip_a_question_with_unknown_prior_send_status():
    plan=build_prompt_ablation_plan(excluded_question_ids={'PU-L1-001'})
    assert plan['question_ids']==['PU-L1-002','PU-L2-017','PU-L3-024','PU-L4-001']
    assert plan['excluded_question_ids']==['PU-L1-001']
    assert plan['external_requests']==0


def test_prompt_ablation_selects_next_untried_development_cases():
    excluded={'PU-L1-001','PU-L1-002','PU-L1-003','PU-L2-017','PU-L2-018','PU-L2-019',
              'PU-L3-024','PU-L3-025','PU-L3-026','PU-L4-001','PU-L4-003'}
    plan=build_prompt_ablation_plan(excluded_question_ids=excluded)
    assert plan['question_ids']==['PU-L1-004','PU-L2-020','PU-L3-027','PU-L4-002']
    assert not set(plan['question_ids']) & excluded
    assert plan['external_requests']==0

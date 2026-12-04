import pytest

from benchmark.pace_research.lexical_metric_sensitivity import ARMS, summarize


def test_rejects_unpaired_claims():
    rows = [{'question_id': 'q', 'arm': arm, 'claim': 'different' if arm == ARMS[1] else 'claim'} for arm in ARMS]
    with pytest.raises(ValueError, match='not paired'):
        summarize(rows)


def test_question_level_average_preserves_equal_question_weight():
    rows = []
    for qid, claims in [('q1', ['a']), ('q2', ['b', 'c'])]:
        for arm in ARMS:
            for claim in claims:
                score = 1.0 if qid == 'q1' else 0.0
                rows.append({'question_id': qid, 'arm': arm, 'claim': claim,
                             'legacy_substring_union': score, 'exact_token_union': score,
                             'best_single_anchor_exact': score})
    result = summarize(rows)
    assert result['question_count'] == 2
    assert result['metrics']['exact_token_union']['baseline_mean'] == 0.5

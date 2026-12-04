import copy

import pytest

from benchmark.pace_research.fragment_rank_review_validate import validate


@pytest.fixture
def packet():
    pending = {'status': 'pending', 'verdict': None, 'reviewer': None, 'evidence_basis': None}
    return {'artifact': 'pace-fragment-rank-evidence-review-packet', 'questions': [{
        'question_id': 'q', 'question': 'question',
        'contexts': {'baseline': [{'index': 1, 'text': 'baseline evidence'}],
                     'candidate': [{'index': 1, 'text': 'candidate evidence'}]},
        'claims': [{'index': 1, 'text': 'claim',
                    'reviews': {'baseline': copy.deepcopy(pending), 'candidate': copy.deepcopy(pending)}}],
    }]}


def test_validated_review_must_quote_its_own_arm(packet):
    result = copy.deepcopy(packet)
    review = result['questions'][0]['claims'][0]['reviews']['baseline']
    review.update(status='completed', verdict='supported', reviewer='reviewer',
                  evidence_basis={'index': 1, 'quote': 'baseline evidence'})
    assert validate(packet, result)['completed'] == 1
    review['evidence_basis']['quote'] = 'candidate evidence'
    with pytest.raises(ValueError, match='selected arm'):
        validate(packet, result)


def test_rejects_changed_context_and_unsubstantiated_verdict(packet):
    result = copy.deepcopy(packet)
    result['questions'][0]['contexts']['baseline'][0]['text'] = 'changed'
    with pytest.raises(ValueError, match='content changed'):
        validate(packet, result)
    result = copy.deepcopy(packet)
    result['questions'][0]['claims'][0]['reviews']['candidate'].update(
        status='completed', verdict='supported', reviewer='reviewer')
    with pytest.raises(ValueError, match='requires evidence'):
        validate(packet, result)


def test_uncertainty_can_be_recorded_without_a_quote(packet):
    result = copy.deepcopy(packet)
    result['questions'][0]['claims'][0]['reviews']['candidate'].update(
        status='completed', verdict='uncertain', reviewer='reviewer')
    assert validate(packet, result)['by_verdict']['uncertain'] == 1
    assert validate(packet, result)['pending'] == 1


def test_three_arm_review_keeps_evidence_bound_to_its_arm(packet):
    packet['questions'][0]['contexts']['rank_only'] = [{'index': 1, 'text': 'rank-only evidence'}]
    reviews = packet['questions'][0]['claims'][0]['reviews']
    reviews['rank_only'] = copy.deepcopy(reviews['baseline'])
    result = copy.deepcopy(packet)
    review = result['questions'][0]['claims'][0]['reviews']['rank_only']
    review.update(status='completed', verdict='supported', reviewer='reviewer',
                  evidence_basis={'index': 1, 'quote': 'rank-only evidence'})
    assert validate(packet, result)['completed'] == 1
    review['evidence_basis']['quote'] = 'baseline evidence'
    with pytest.raises(ValueError, match='selected arm'):
        validate(packet, result)

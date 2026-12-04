import copy

from benchmark.pace_research.fragment_rank_review_summary import summarize


def test_paired_summary_separates_pending_uncertain_and_discordance():
    pending = {'status': 'pending', 'verdict': None, 'reviewer': None, 'evidence_basis': None}
    packet = {'artifact': 'pace-fragment-rank-evidence-review-packet', 'questions': [{
        'question_id': 'q', 'contexts': {
            'baseline': [{'index': 1, 'text': 'base'}],
            'candidate': [{'index': 1, 'text': 'candidate'}]},
        'claims': [{'index': i, 'text': str(i), 'reviews': {'baseline': dict(pending), 'candidate': dict(pending)}}
                   for i in (1, 2, 3)],
    }]}
    review = copy.deepcopy(packet)
    a, b, c = review['questions'][0]['claims']
    a['reviews']['baseline'].update(status='completed', verdict='contradicted', reviewer='r',
                                   evidence_basis={'index': 1, 'quote': 'base'})
    a['reviews']['candidate'].update(status='completed', verdict='supported', reviewer='r',
                                    evidence_basis={'index': 1, 'quote': 'candidate'})
    b['reviews']['baseline'].update(status='completed', verdict='uncertain', reviewer='r')
    b['reviews']['candidate'].update(status='completed', verdict='insufficient', reviewer='r')
    result = summarize(packet, review)
    pairs = result['paired_vs_baseline']['candidate']
    assert pairs['contradicted_to_supported'] == 1
    assert pairs['indeterminate'] == 1
    assert pairs['incomplete'] == 1
    assert result['decision'] == 'not_assessed'

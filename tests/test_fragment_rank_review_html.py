from benchmark.pace_research.fragment_rank_review_html import render


def test_review_html_escapes_evidence_and_question():
    pending = {'status': 'pending', 'verdict': None, 'reviewer': None, 'evidence_basis': None}
    packet = {'artifact': 'pace-fragment-rank-evidence-review-packet', 'questions': [{
        'question_id': 'q', 'question': '<script>alert(1)</script>',
        'contexts': {'baseline': [{'index': 1, 'source_id': 's', 'anchor_id': '1', 'text': '<img src=x>'}],
                     'candidate': [{'index': 1, 'source_id': 's', 'anchor_id': '1', 'text': 'text'}]},
        'claims': [{'index': 1, 'text': 'claim', 'reviews': {'baseline': dict(pending), 'candidate': dict(pending)}}],
    }]}
    page = render(packet)
    assert '<script>' not in page and '<img src=x>' not in page
    assert '&lt;script&gt;' in page and '&lt;img src=x&gt;' in page

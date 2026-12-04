from benchmark.pace_research.lexical_metric_audit import compare_claim


def test_reports_numeric_substrings_without_counting_them_as_exact_tokens():
    result = compare_claim('threshold 110 bpm', [{'text': 'threshold 1100 bpm'}])
    assert result['legacy_substring_union'] == 1.0
    assert result['exact_token_union'] < 1.0
    assert result['substring_only_terms'] == ['110']


def test_reports_terms_split_between_evidence_anchors():
    result = compare_claim('persistent bradycardia 110 bpm', [
        {'text': 'persistent bradycardia'}, {'text': '110 bpm'}
    ])
    assert result['exact_token_union'] == 1.0
    assert result['best_single_anchor_exact'] == 0.5

from __future__ import annotations

import hashlib
import json

import pytest

from benchmark.pace_research.evidence_gap_review import build_review, references
from benchmark.pace_research.gold_facet_evidence_coverage import classify_retrieval_gap


def test_reference_resolution_is_per_arm_and_reports_invalid_indices():
    items = [{'source_id': 'source-a', 'text': 'first'}, {'source_id': 'source-b', 'text': 'second'}]
    result = references('根据[E2、E1]与 E9；E2 重复。', items)
    assert [(x['evidence_id'], x['source_id']) for x in result['referenced_items']] == [('E1', 'source-a'), ('E2', 'source-b')]
    assert result['invalid_reference_ids'] == ['E9']
    assert references('没有列出具体引用', items)['referenced_items'] == []


def test_gold_aware_queue_checks_provenance_and_preserves_evidence(tmp_path):
    dataset = tmp_path / 'dataset.json'
    dataset.write_text(json.dumps([{'question_id': 'Q', 'question': 'Question?', 'must_have_statements': ['Gold claim']}]))
    (tmp_path / 'protocol.json').write_text(json.dumps({'materials': {'dataset': {'sha256': hashlib.sha256(dataset.read_bytes()).hexdigest()}, 'question_ids': ['Q']}}))
    (tmp_path / 'cases.jsonl').write_text(json.dumps({'question_id': 'Q', 'question': 'Question?', 'difficulty': 'L1', 'systems': {
        'PACE': [{'source_id': 'p', 'text': 'pace evidence'}], 'ReMe': [{'source_id': 'r', 'text': 'reme evidence'}]}}) + '\n')
    def arm(verdict, reason):
        return {'answer': 'answer', 'judge': {'score': {'claim_assessments': [{'must_have_index': 1, 'verdict': verdict, 'reason': reason}]}}}
    (tmp_path / 'paired-results.json').write_text(json.dumps({'status': 'completed', 'all_answer_judges_scored': True, 'results': [{
        'question_id': 'Q', 'PACE': arm('not_expressed', 'E1 may contain it'), 'ReMe': arm('expressed_supported', 'E1 supports it')}]}))
    review = build_review(run_dir=tmp_path, dataset_path=dataset)
    assert review['selected_item_count'] == 1
    item = review['items'][0]
    assert item['review_status'] == 'unreviewed'
    assert item['arms']['PACE']['referenced_items'][0]['source_id'] == 'p'
    assert item['arms']['ReMe']['referenced_items'][0]['source_id'] == 'r'
    assert review['external_requests'] == 0
    dataset.write_text('[]')
    with pytest.raises(ValueError, match='dataset does not match'):
        build_review(run_dir=tmp_path, dataset_path=dataset)


def test_retrieval_gap_classifier_separates_answer_and_selection_failures():
    assert classify_retrieval_gap(selected_ratio=.9, answer_ratio=.2, fragment_ratios=[.9], anchor_ratios=[.9]) == 'selected_evidence_present_answer_omission_candidate'
    assert classify_retrieval_gap(selected_ratio=.3, answer_ratio=.0, fragment_ratios=[.8], anchor_ratios=[.8]) == 'retrieved_fragment_not_selected_by_pace_candidate'
    assert classify_retrieval_gap(selected_ratio=.3, answer_ratio=.0, fragment_ratios=[.4], anchor_ratios=[.9]) == 'retrieved_anchor_fragmentation_loss_candidate'
    assert classify_retrieval_gap(selected_ratio=.3, answer_ratio=.0, fragment_ratios=[.4], anchor_ratios=[.4]) == 'bm25_top16_retrieval_gap_candidate'

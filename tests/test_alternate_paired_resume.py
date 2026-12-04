from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

import benchmark.pace_research.alternate_paired_diagnostic as diagnostic
from benchmark.pace_research.paired_framework_run import render_generation_messages


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_seed_reuses_only_hash_bound_complete_generation_and_scores_pair(tmp_path, monkeypatch):
    monkeypatch.setenv('RAG_API_BASE', 'https://relay.example/v1')
    monkeypatch.setenv('RAG_API_KEY', 'test-key')
    cases_path = tmp_path / 'cases.jsonl'
    dataset_path = tmp_path / 'dataset.json'
    seed_dir = tmp_path / 'seed'
    out_dir = tmp_path / 'continued'
    seed_dir.mkdir()
    case = {
        'question_id': 'Q1',
        'question': 'Which parameter is measured?',
        'systems': {
            'PACE': [{'candidate_id': 1, 'fragment_id': '1:1', 'source_id': 'g', 'text': 'BPD can be routinely measured.'}],
            'ReMe': [{'anchor_id': 2, 'source_id': 'g', 'text': 'BPD can be routinely measured.'}],
        },
    }
    cases_path.write_text(json.dumps(case) + '\n')
    dataset_path.write_text(json.dumps([{
        'question_id': 'Q1', 'gold_answer': 'BPD', 'must_have_statements': ['BPD is measured'],
    }]))
    system, user = render_generation_messages('Which parameter is measured?', case['systems']['PACE'], prompt_version='pace-v2')
    seed_row = {
        'kind': 'generate', 'question_id': 'Q1', 'system': 'PACE', 'model': 'test-model',
        'messages_sha256': hashlib.sha256((system + '\n' + user).encode()).hexdigest(),
        'finish_reason': 'completed', 'status': 'response_received', 'text': 'BPD.',
    }
    seed_results = seed_dir / 'results.jsonl'
    seed_results.write_text(json.dumps(seed_row) + '\n')
    (seed_dir / 'manifest.json').write_text(json.dumps({
        'model': 'test-model', 'cases_sha256': _sha(cases_path), 'dataset_sha256': _sha(dataset_path),
        'prompt_versions': {'PACE': 'pace-v2', 'ReMe': 'pace-v2'},
    }))

    calls = []

    class FakeClient:
        async def close(self):
            return None

    async def fake_complete_once(client, *, model, system_prompt, user_prompt, max_output_tokens, text_format=None):
        calls.append({'system_prompt': system_prompt, 'user_prompt': user_prompt})
        if text_format is None:
            text = 'BPD.'
        else:
            text = json.dumps({
                'scores': {'faithfulness': 1, 'answer_relevance': 1, 'completeness': 1, 'answer_correctness': 1},
                'rationale': 'supported',
                'claim_assessments': [{
                    'must_have_index': 1, 'verdict': 'expressed_supported', 'reason': 'directly stated',
                    'answer_quote': 'BPD', 'context_quote': 'BPD can be routinely measured',
                }],
            })
        return {'text': text, 'request_id': f'r{len(calls)}', 'request_model': model,
                'response_model': model, 'usage': {'prompt_tokens': 10, 'completion_tokens': 10},
                'finish_reason': 'completed'}

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr(diagnostic, 'build_client', lambda **kwargs: FakeClient())
    monkeypatch.setattr(diagnostic, 'complete_once', fake_complete_once)
    monkeypatch.setattr(asyncio, 'sleep', no_wait)
    result = asyncio.run(diagnostic.run(
        cases_path=cases_path, dataset_path=dataset_path, output_dir=out_dir,
        question_ids=('Q1',), model='test-model', interval_seconds=600,
        pace_prompt_version='pace-v2', seed_generation_path=seed_results,
        seed_initial_delay_seconds=0,
    ))
    rows = [json.loads(line) for line in (out_dir / 'results.jsonl').read_text().splitlines()]
    assert result['status'] == 'completed'
    assert result['external_requests'] == 3
    assert result['summary']['n_pairs'] == 1, [(row['kind'], row['system'], row['status'], row.get('error')) for row in rows]
    assert result['reused_generation_count'] == 1
    assert [(row['kind'], row['system']) for row in rows] == [
        ('generate', 'ReMe'), ('judge', 'PACE'), ('judge', 'ReMe')]
    assert len(calls) == 3


def test_seed_hash_mismatch_fails_before_creating_output(tmp_path):
    cases_path = tmp_path / 'cases.jsonl'
    dataset_path = tmp_path / 'dataset.json'
    seed_dir = tmp_path / 'seed'
    out_dir = tmp_path / 'out'
    seed_dir.mkdir()
    cases_path.write_text(json.dumps({'question_id': 'Q', 'question': 'q', 'systems': {'PACE': [], 'ReMe': []}}) + '\n')
    dataset_path.write_text(json.dumps([{'question_id': 'Q', 'gold_answer': '', 'must_have_statements': []}]))
    seed_results = seed_dir / 'results.jsonl'
    seed_results.write_text('')
    (seed_dir / 'manifest.json').write_text(json.dumps({
        'model': 'test-model', 'cases_sha256': 'wrong', 'dataset_sha256': _sha(dataset_path),
        'prompt_versions': {'PACE': 'pace-v2', 'ReMe': 'pace-v2'},
    }))
    with pytest.raises(ValueError, match='seed manifest'):
        asyncio.run(diagnostic.run(cases_path=cases_path, dataset_path=dataset_path, output_dir=out_dir,
                                  question_ids=('Q',), model='test-model', interval_seconds=600,
                                  pace_prompt_version='pace-v2', seed_generation_path=seed_results))
    assert not out_dir.exists()


@pytest.mark.parametrize(('finish_reason', 'text'), [('max_output_tokens', 'partial answer'), ('completed', '  ')])
def test_incomplete_new_generation_is_never_judged(tmp_path, monkeypatch, finish_reason, text):
    monkeypatch.setenv('RAG_API_BASE', 'https://relay.example/v1')
    monkeypatch.setenv('RAG_API_KEY', 'test-key')
    cases_path = tmp_path / 'cases.jsonl'
    dataset_path = tmp_path / 'dataset.json'
    out_dir = tmp_path / 'out'
    cases_path.write_text(json.dumps({'question_id': 'Q', 'question': 'q', 'systems': {'PACE': [], 'ReMe': []}}) + '\n')
    dataset_path.write_text(json.dumps([{'question_id': 'Q', 'gold_answer': '', 'must_have_statements': []}]))
    calls = []

    class FakeClient:
        async def close(self):
            pass

    async def fake_complete_once(*args, **kwargs):
        calls.append(kwargs)
        return {'text': text, 'finish_reason': finish_reason, 'request_model': 'test-model', 'response_model': 'test-model'}

    monkeypatch.setattr(diagnostic, 'build_client', lambda **kwargs: FakeClient())
    monkeypatch.setattr(diagnostic, 'complete_once', fake_complete_once)
    result = asyncio.run(diagnostic.run(cases_path=cases_path, dataset_path=dataset_path,
        output_dir=out_dir, question_ids=('Q',), model='test-model', interval_seconds=600,
        pace_prompt_version='pace-v2'))
    assert result['status'] == 'aborted_on_incomplete_generation'
    assert result['external_requests'] == 1
    assert len(calls) == 1
    assert not (out_dir / 'scores.jsonl').exists()

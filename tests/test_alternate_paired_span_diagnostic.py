from __future__ import annotations

import asyncio
import hashlib
import json

import benchmark.pace_research.alternate_paired_span_diagnostic as diagnostic
from benchmark.pace_research.paired_framework_run import render_generation_messages


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_span_pair_runner_reuses_only_reme_answer_with_exact_message_binding(tmp_path, monkeypatch):
    monkeypatch.setenv('RAG_API_BASE', 'https://relay.example/v1')
    monkeypatch.setenv('RAG_API_KEY', 'test-key')
    cases_path=tmp_path/'cases.jsonl'; dataset_path=tmp_path/'dataset.json'
    seed_dir=tmp_path/'seed'; seed_dir.mkdir(); out=tmp_path/'out'
    case={'question_id':'Q','question':'Which parameter is measured?','systems':{
        'PACE':[{'candidate_id':1,'fragment_id':'1:1','source_id':'guide','text':'BPD can be used.'}],
        'ReMe':[{'anchor_id':2,'source_id':'guide','text':'BPD can be used.'}]}}
    cases_path.write_text(json.dumps(case)+'\n')
    dataset_path.write_text(json.dumps([{'question_id':'Q','gold_answer':'BPD','must_have_statements':['BPD is used']}]))
    system,user=render_generation_messages(case['question'],case['systems']['ReMe'],prompt_version='pace-v2')
    seedrow={'kind':'generate','question_id':'Q','system':'ReMe','model':'test-model','status':'response_received',
             'finish_reason':'completed','response_model':'test-model','messages_sha256':hashlib.sha256((system+'\n'+user).encode()).hexdigest(),'text':'BPD'}
    seedpath=seed_dir/'results.jsonl'; seedpath.write_text(json.dumps(seedrow)+'\n')
    (seed_dir/'manifest.json').write_text(json.dumps({'model':'test-model','dataset_sha256':_sha(dataset_path),
        'prompt_versions':{'PACE':'pace-v21-recommendation-strength-fidelity','ReMe':'pace-v2'}}))
    calls=[]
    class Client:
        async def close(self): pass
    async def fake_complete(client,*,model,system_prompt,user_prompt,max_output_tokens,text_format=None):
        calls.append((system_prompt,user_prompt,text_format))
        if text_format is None:
            text='BPD'
        else:
            text=json.dumps({'scores':{'faithfulness':1,'answer_relevance':1,'completeness':1,'answer_correctness':1},
                'rationale':'supported','claim_assessments':[{'must_have_index':1,'verdict':'expressed_supported',
                'reason':'direct','answer_refs':['A1'],'context_refs':['C1']}]})
        return {'text':text,'request_id':str(len(calls)),'request_model':model,'response_model':model,
            'usage':{'prompt_tokens':10,'completion_tokens':10},'finish_reason':'completed'}
    async def no_wait(_): pass
    monkeypatch.setattr(diagnostic,'build_client',lambda **kwargs:Client())
    monkeypatch.setattr(diagnostic,'complete_once',fake_complete)
    monkeypatch.setattr(asyncio,'sleep',no_wait)
    result=asyncio.run(diagnostic.run(cases_path=cases_path,dataset_path=dataset_path,output_dir=out,
        question_ids=('Q',),model='test-model',interval_seconds=600,pace_prompt_version='pace-v22-verbatim-modality-boundary',
        seed_generation_path=seedpath,initial_delay_seconds=0))
    assert result['status']=='completed'
    assert result['reused_generation_count']==1
    assert result['external_requests']==3
    assert result['summary']['n_pairs']==1
    assert [x['kind'] for x in map(json.loads,(out/'results.jsonl').read_text().splitlines())]==['generate','judge','judge']


def test_span_pair_runner_rejects_unsafe_rate_before_io(tmp_path):
    import pytest
    with pytest.raises(ValueError,match='600 seconds'):
        asyncio.run(diagnostic.run(cases_path=tmp_path/'c',dataset_path=tmp_path/'d',output_dir=tmp_path/'o',
            question_ids=('Q',),model='m',interval_seconds=60,pace_prompt_version='pace-v22-verbatim-modality-boundary'))
    assert not (tmp_path/'o').exists()


def test_span_pair_runner_does_not_judge_empty_generation(tmp_path, monkeypatch):
    monkeypatch.setenv('RAG_API_BASE', 'https://example.invalid/v1')
    monkeypatch.setenv('RAG_API_KEY', 'test')
    cases = tmp_path / 'cases.jsonl'
    cases.write_text(json.dumps({'question_id':'Q','question':'q','systems':{'PACE':[],'ReMe':[]}})+'\n')
    dataset = tmp_path / 'dataset.json'
    dataset.write_text(json.dumps([{'question_id':'Q','gold_answer':'a','must_have_statements':[]}]))
    calls = []
    class Client:
        async def close(self): pass
    async def fake_complete(*args, **kwargs):
        calls.append(kwargs)
        return {'text':'  ', 'finish_reason':'completed'}
    monkeypatch.setattr(diagnostic, 'build_client', lambda **kwargs: Client())
    monkeypatch.setattr(diagnostic, 'complete_once', fake_complete)
    result = asyncio.run(diagnostic.run(cases_path=cases, dataset_path=dataset, output_dir=tmp_path/'out',
        question_ids=('Q',), model='test', interval_seconds=600, pace_prompt_version='pace-v2'))
    assert result['status'] == 'aborted_on_incomplete_generation'
    assert len(calls) == 1
    assert not (tmp_path/'out'/'scores.jsonl').exists()


def test_response_model_identity_requires_known_alias():
    assert diagnostic._response_model_matches('gpt-6-luna:stable', 'gpt-6-luna')
    assert diagnostic._response_model_matches('gpt-6-luna:stable', 'gpt-6-luna:stable')
    assert not diagnostic._response_model_matches('gpt-6-luna:stable', 'gpt-4.1-mini')
    assert not diagnostic._response_model_matches('gpt-6-luna:stable', None)


def test_preflight_rejects_changed_cases_and_code_before_execution(tmp_path):
    import pytest
    cases = tmp_path / 'cases.jsonl'
    case = {'question_id':'Q', 'question':'q', 'systems':{'PACE':[], 'ReMe':[]}}
    cases.write_text(json.dumps(case) + '\n')
    dataset = tmp_path / 'dataset.json'
    dataset.write_text('[]')
    source = tmp_path / 'code.py'
    source.write_text('original')
    hashes = {}
    for arm in ('PACE', 'ReMe'):
        system, user = render_generation_messages('q', [], prompt_version='pace-v2')
        hashes[arm] = hashlib.sha256((system+'\n'+user).encode()).hexdigest()
    preflight = tmp_path / 'preflight.json'
    preflight.write_text(json.dumps({'status':'passed_no_requests', 'model':'m',
        'cases_sha256':_sha(cases), 'dataset_sha256':_sha(dataset), 'question_ids':['Q'],
        'pace_prompt_version':'pace-v2', 'reme_prompt_version':'pace-v2',
        'code_sha256':{str(source):_sha(source)}, 'generation_messages_sha256':{'Q':hashes}}))
    args = dict(cases_path=cases, dataset_path=dataset, model='m', question_ids=('Q',), pace_prompt_version='pace-v2')
    diagnostic.validate_preflight(preflight, **args)
    source.write_text('modified')
    with pytest.raises(ValueError, match='code changed'):
        diagnostic.validate_preflight(preflight, **args)
    cases.write_text(json.dumps({**case, 'question':'changed'})+'\n')
    with pytest.raises(ValueError, match='inputs do not match'):
        diagnostic.validate_preflight(preflight, **args)

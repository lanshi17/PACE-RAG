import pytest
from benchmark.pace_research.judge_span_refs import make_spans, resolve_refs


def test_spans_preserve_unicode_and_original_offsets():
    text = '甲。\n乙  句！ More text.\n末尾'
    spans = make_spans(text, 'A')
    assert spans
    assert all(text[s['start']:s['end']] == s['text'] for s in spans)
    assert all(s['id'] == f'A{i}' for i,s in enumerate(spans,1))
    assert ''.join(s['text'] for s in spans) == text


def test_resolve_enforces_source_and_no_cross_span_concat():
    answer = make_spans('Answer one. Answer two.', 'A')
    context = make_spans('Evidence one. Evidence two.', 'C')
    x = resolve_refs([{'answer_ref':'A1','context_ref':'C2'}], answer, context)
    assert x[0]['answer_quote'] == answer[0]['text']
    assert x[0]['context_quote'] == context[1]['text']
    with pytest.raises(ValueError): resolve_refs([{'answer_ref':'C1','context_ref':'C2'}], answer, context)
    with pytest.raises(ValueError): resolve_refs([{'answer_ref':'A1,A2','context_ref':'C2'}], answer, context)
    with pytest.raises(ValueError): resolve_refs([{'answer_ref':'A99','context_ref':'C2'}], answer, context)


def test_resolve_rejects_duplicate_or_tampered_span_ids():
    a=make_spans('one. two.', 'A'); c=make_spans('source.', 'C')
    with pytest.raises(ValueError): resolve_refs([],a+a,c)
    with pytest.raises(ValueError): resolve_refs([],c,a)


def test_resolve_rejects_tampered_and_cross_request_spans():
    answer = 'Answer one. Answer two.'
    context = 'Evidence one. Evidence two.'
    a = make_spans(answer, 'A'); c = make_spans(context, 'C')
    from benchmark.pace_research.judge_span_refs import resolve_bound_refs
    claims = [{'answer_ref':'A1','context_ref':'C2'}]
    assert resolve_bound_refs(claims, answer, context, a, c)[0]['answer_quote'] == a[0]['text']
    tampered = [dict(x) for x in a]; tampered[0]['text'] = 'invented'
    with pytest.raises(ValueError): resolve_bound_refs(claims, answer, context, tampered, c)
    with pytest.raises(ValueError): resolve_bound_refs(claims, 'Different answer.', context, a, c)
    altered = [dict(x) for x in c]; altered[0]['start'] = 1
    with pytest.raises(ValueError): resolve_bound_refs(claims, answer, context, a, altered)


def test_context_hard_wrap_does_not_split_every_line_and_preserves_evidence_boundaries():
    from benchmark.pace_research.judge_span_refs import make_context_spans
    text='[E1] First line\ncontinues here. Next sentence.\n\n[E2] Another\nwrapped line. End.'
    spans=make_context_spans(text, target_chars=1000)
    assert ''.join(x['text'] for x in spans)==text
    assert len(spans)==2
    assert '[E1]' in spans[0]['text'] and '[E2]' not in spans[0]['text']
    assert '[E2]' in spans[1]['text']
    assert all(text[x['start']:x['end']]==x['text'] for x in spans)


def test_context_span_limit_does_not_cut_long_indivisible_sentences():
    from benchmark.pace_research.judge_span_refs import make_context_spans
    text='[E1] '+('a'*50)+'. Next sentence. Final sentence.'
    spans=make_context_spans(text,target_chars=20)
    assert ''.join(x['text'] for x in spans)==text
    assert 'a'*50 in spans[0]['text']
    with pytest.raises(ValueError): make_context_spans(text,target_chars=0)


def test_context_packed_refs_bound_to_exact_context_and_segmentation():
    from benchmark.pace_research.judge_span_refs import make_context_spans, resolve_packed_refs
    answer='Answer one. Answer two.'
    context='[E1] First line\ncontinues. Next.\n\n[E2] Other evidence.'
    a=make_spans(answer,'A'); c=make_context_spans(context,target_chars=1000)
    claim={'answer_ref':'A1','context_ref':'C2'}
    out=resolve_packed_refs([claim],answer,context,a,c,target_chars=1000)
    assert out[0]['context_quote']==c[1]['text']
    with pytest.raises(ValueError): resolve_packed_refs([claim],answer,context+' modified',a,c,target_chars=1000)
    with pytest.raises(ValueError): resolve_packed_refs([claim],answer,context,a,c,target_chars=10)


def test_contiguous_ranges_reject_gaps_reversal_and_evidence_boundaries():
    from benchmark.pace_research.judge_span_refs import make_context_spans, resolve_contiguous_refs
    answer='One. Two. Three.'
    context='[E1] First. Second.\n\n[E2] Third.'
    a=make_spans(answer,'A'); c=make_context_spans(context,target_chars=10)
    out=resolve_contiguous_refs([{'answer_refs':['A1','A2'],'context_refs':['C1','C2']}],answer,context,a,c,target_chars=10)
    assert out[0]['answer_quote']==answer[a[0]['start']:a[1]['end']]
    assert out[0]['context_quote']==context[c[0]['start']:c[1]['end']]
    for refs in (['A2','A1'], ['A1','A3'], ['A1','A1']):
        with pytest.raises(ValueError): resolve_contiguous_refs([{'answer_refs':refs,'context_refs':[]}],answer,context,a,c,target_chars=10)
    with pytest.raises(ValueError): resolve_contiguous_refs([{'answer_refs':[],'context_refs':['C2','C3']}],answer,context,a,c,target_chars=10)


def test_contiguous_context_quote_can_cross_only_same_source_evidence_chunks():
    from benchmark.pace_research.judge_span_refs import make_context_spans, resolve_contiguous_refs
    answer='The sentence completes.'
    context='[E1] (来源:ISUOG) HC plus FL may be\n[E2] (来源:ISUOG) the most accurate predictor after 14 weeks.'
    a=make_spans(answer,'A'); c=make_context_spans(context,target_chars=1000)
    assert len(c)==2
    result=resolve_contiguous_refs([{'answer_refs':['A1'],'context_refs':['C1','C2']}],answer,context,a,c)
    assert '[E2] (来源:ISUOG)' in result[0]['context_quote']

    other='[E1] (来源:ISUOG) HC plus FL may be\n[E2] (来源:Other) unrelated guidance.'
    spans=make_context_spans(other,target_chars=1000)
    with pytest.raises(ValueError,match='shared source binding'):
        resolve_contiguous_refs([{'answer_refs':['A1'],'context_refs':['C1','C2']}],answer,other,a,spans)


def test_span_judge_payload_roundtrip_and_verdict_requirements():
    from benchmark.pace_research.judge_span_refs import build_span_judge_payload, validate_span_claims
    answer='Yes. Because.'; context='[E1] Evidence supports yes.'
    payload=build_span_judge_payload('Why?',answer,context,['claim'])
    claims=[{'must_have_index':1,'verdict':'expressed_supported','reason':'supported','answer_refs':['A1'],'context_refs':['C1']}]
    result=validate_span_claims(claims, payload, answer, context, 1)
    assert result[0]['answer_quote'] in answer and result[0]['context_quote'] in context
    bad=[dict(claims[0],context_refs=[])]
    with pytest.raises(ValueError): validate_span_claims(bad,payload,answer,context,1)
    bad=[dict(claims[0],verdict='expressed_unsupported',answer_refs=[])]
    with pytest.raises(ValueError): validate_span_claims(bad,payload,answer,context,1)
    with pytest.raises(ValueError): validate_span_claims(claims,payload,answer+' changed',context,1)
    with pytest.raises(ValueError): validate_span_claims(claims+claims,payload,answer,context,1)


def test_model_view_hides_internal_offsets_without_mutating_binding():
    from benchmark.pace_research.judge_span_refs import build_span_judge_payload, span_model_view
    p=build_span_judge_payload('Why?', 'Yes.', '[E1] Evidence.', ['claim'])
    before=p['context_spans'][0].copy()
    view=span_model_view(p)
    assert set(view['context_spans'][0])=={'id','text'}
    assert p['context_spans'][0]==before
    assert view['must_have_statements']==['claim']


def test_span_judge_messages_include_gold_and_own_schema():
    import json
    from benchmark.pace_research.judge_span_refs import build_span_judge_messages
    system, user, binding=build_span_judge_messages('Why?', 'Yes.', '[E1] Evidence.', 'Gold answer', ['claim'])
    payload=json.loads(user)
    assert payload['gold_answer']=='Gold answer'
    assert payload['answer_spans']==[{'id':'A1','text':'Yes.'}]
    assert 'answer_refs' in system and 'context_refs' in system
    assert 'start' not in payload['context_spans'][0]
    assert binding['answer_spans'][0]['start']==0


def test_complete_span_judge_result_requires_finite_numeric_scores_and_bound_claims():
    from benchmark.pace_research.judge_span_refs import build_span_judge_messages, validate_span_judge_result
    _,_,binding=build_span_judge_messages('Why?','Yes.','[E1] Evidence.','gold',['claim'])
    good={'scores':{'faithfulness':1.0,'answer_relevance':0.5,'completeness':0.75,'answer_correctness':1},'rationale':'reason', 'claim_assessments':[{'must_have_index':1,'verdict':'expressed_supported','reason':'r','answer_refs':['A1'],'context_refs':['C1']}]}
    result=validate_span_judge_result(good,binding,'Yes.','[E1] Evidence.')
    assert result['scores']['faithfulness']==1.0
    for v in (True, float('nan'), float('inf'), -0.1, 1.1, '0.5'):
        bad={**good,'scores':{**good['scores'],'faithfulness':v}}
        with pytest.raises(ValueError): validate_span_judge_result(bad,binding,'Yes.','[E1] Evidence.')
    with pytest.raises(ValueError): validate_span_judge_result({**good,'rationale':''},binding,'Yes.','[E1] Evidence.')

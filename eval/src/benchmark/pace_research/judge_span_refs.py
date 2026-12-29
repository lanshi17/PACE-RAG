"""Experimental source span references; never changes frozen Judge records.

Matching a source span establishes provenance only, not entailment or clinical
correctness. Callers must bind spans to the exact answer and context presented
in the same request and validate the full Judge schema separately.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence


def make_spans(text: str, prefix: str) -> list[dict[str, Any]]:
    """Partition text losslessly into numbered, contiguous source slices."""
    if prefix not in {'A', 'C'}:
        raise ValueError('prefix must be A or C')
    if not isinstance(text, str):
        raise TypeError('text must be a string')
    if not text:
        return []
    boundaries = [m.end() for m in re.finditer(r'(?:[。！？]|(?<!\d)[.!?](?=\s|$))\s*|\n+', text)]
    if not boundaries or boundaries[-1] < len(text):
        boundaries.append(len(text))
    spans = []
    start = 0
    for end in boundaries:
        if end > start:
            spans.append({'id': f'{prefix}{len(spans)+1}', 'start': start, 'end': end, 'text': text[start:end]})
            start = end
    return spans


def resolve_refs(claims: Sequence[Mapping[str, Any]], answer_spans: Sequence[Mapping[str, Any]], context_spans: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Resolve at most one reference per source; unknown or mixed IDs fail closed."""
    def index(spans: Sequence[Mapping[str, Any]], prefix: str) -> dict[str, str]:
        result = {}
        for n, span in enumerate(spans, 1):
            key = span.get('id')
            if key != f'{prefix}{n}' or not isinstance(span.get('text'), str):
                raise ValueError('invalid or duplicate span IDs')
            result[key] = span['text']
        return result
    answers, contexts = index(answer_spans, 'A'), index(context_spans, 'C')
    resolved = []
    for claim in claims:
        record = dict(claim)
        for field, output, valid in [('answer_ref','answer_quote',answers), ('context_ref','context_quote',contexts)]:
            ref = claim.get(field)
            if not isinstance(ref, str) or (ref and ref not in valid):
                raise ValueError(f'invalid {field}')
            record[output] = valid[ref] if ref else ''
        resolved.append(record)
    return resolved


def resolve_bound_refs(
    claims: Sequence[Mapping[str, Any]],
    answer: str,
    context: str,
    answer_spans: Sequence[Mapping[str, Any]],
    context_spans: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Resolve only spans exactly regenerated from the current input sources."""
    if list(answer_spans) != make_spans(answer, 'A'):
        raise ValueError('answer spans do not match current answer')
    if list(context_spans) != make_spans(context, 'C'):
        raise ValueError('context spans do not match current context')
    return resolve_refs(claims, answer_spans, context_spans)


def make_context_spans(text: str, *, target_chars: int = 700) -> list[dict[str, Any]]:
    """Pack contiguous sentences while retaining each evidence header boundary.

    Hard-wrapped PDF lines do not independently create spans. The character
    target is soft: a single long sentence is kept intact.
    """
    if target_chars <= 0:
        raise ValueError('target_chars must be positive')
    if not isinstance(text, str):
        raise TypeError('text must be a string')
    if not text:
        return []
    headers = [m.start() for m in re.finditer(r'(?m)^\[E\d+\]', text)]
    groups = sorted(set([0, *headers, len(text)]))
    spans = []
    for group_start, group_end in zip(groups, groups[1:]):
        part = text[group_start:group_end]
        ends = [m.end() for m in re.finditer(r'(?:[。！？]|(?<!\d)[.!?](?=\s|$))\s*', part)]
        if not ends or ends[-1] < len(part):
            ends.append(len(part))
        start = 0
        last_end = 0
        for end in ends:
            if end <= last_end:
                continue
            if last_end > start and end - start > target_chars:
                spans.append({'id': f'C{len(spans)+1}', 'start': group_start+start,
                              'end': group_start+last_end, 'text': part[start:last_end]})
                start = last_end
            last_end = end
        if last_end > start:
            spans.append({'id': f'C{len(spans)+1}', 'start': group_start+start,
                          'end': group_start+last_end, 'text': part[start:last_end]})
    return spans


def resolve_packed_refs(
    claims: Sequence[Mapping[str, Any]],
    answer: str,
    context: str,
    answer_spans: Sequence[Mapping[str, Any]],
    context_spans: Sequence[Mapping[str, Any]],
    *,
    target_chars: int = 700,
) -> list[dict[str, Any]]:
    """Resolve packed context refs only against precisely regenerated sources."""
    if list(answer_spans) != make_spans(answer, 'A'):
        raise ValueError('answer spans do not match current answer')
    if list(context_spans) != make_context_spans(context, target_chars=target_chars):
        raise ValueError('context spans do not match current context or segmentation')
    return resolve_refs(claims, answer_spans, context_spans)


def resolve_contiguous_refs(
    claims: Sequence[Mapping[str, Any]], answer: str, context: str,
    answer_spans: Sequence[Mapping[str, Any]], context_spans: Sequence[Mapping[str, Any]],
    *, target_chars: int = 700, max_spans: int = 4,
) -> list[dict[str, Any]]:
    """Bind and return contiguous spans; never combine separate evidence items."""
    if max_spans <= 0:
        raise ValueError('max_spans must be positive')
    if list(answer_spans) != make_spans(answer, 'A') or list(context_spans) != make_context_spans(context, target_chars=target_chars):
        raise ValueError('spans do not match current sources')
    def extract(refs: Any, spans: Sequence[Mapping[str, Any]], source: str, prefix: str) -> str:
        if not isinstance(refs, list) or len(refs) > max_spans:
            raise ValueError('invalid span range')
        if not refs:
            return ''
        lookup = {s['id']: i for i, s in enumerate(spans)}
        if any(not isinstance(ref, str) or ref not in lookup for ref in refs):
            raise ValueError('unknown span')
        indices = [lookup[ref] for ref in refs]
        if indices != list(range(indices[0], indices[0] + len(indices))):
            raise ValueError('span range must be ordered and contiguous')
        selected = [spans[i] for i in indices]
        if any(selected[i]['end'] != selected[i+1]['start'] for i in range(len(selected)-1)):
            raise ValueError('span range must be contiguous in source')
        if prefix == 'C':
            for pair_index, (previous, current) in enumerate(zip(selected, selected[1:])):
                if not re.match(r'^\[E\d+\]', current['text']):
                    continue
                def source_label(span_text: str) -> str | None:
                    match = re.search(r'(?:来源|source)\s*[:：]\s*([^；;\)\n]+)', span_text, re.I)
                    return match.group(1).strip() if match else None
                def source_at(span_index: int) -> str | None:
                    for prior_index in range(span_index, -1, -1):
                        if re.match(r'^\[E\d+\]', spans[prior_index]['text']):
                            return source_label(spans[prior_index]['text'])
                    return None
                previous_source = source_at(indices[pair_index])
                current_source = source_at(indices[pair_index + 1])
                # A continuous quote may cross an evidence chunk boundary only
                # when both chunks are explicitly bound to the same source.
                # This preserves provenance; it does not assert semantic support.
                if not previous_source or previous_source != current_source:
                    raise ValueError('cannot cross evidence boundaries without a shared source binding')
        return source[selected[0]['start']:selected[-1]['end']]
    result = []
    for claim in claims:
        record = dict(claim)
        record['answer_quote'] = extract(claim.get('answer_refs'), answer_spans, answer, 'A')
        record['context_quote'] = extract(claim.get('context_refs'), context_spans, context, 'C')
        result.append(record)
    return result


def build_span_judge_payload(question: str, answer: str, context: str, must_have: Sequence[str], *, target_chars: int = 700) -> dict[str, Any]:
    """Build experimental model input with source-bound reference IDs."""
    return {'question': question, 'answer_spans': make_spans(answer, 'A'),
            'context_spans': make_context_spans(context, target_chars=target_chars),
            'must_have_statements': list(must_have), 'target_chars': target_chars}


def validate_span_claims(claims: Sequence[Mapping[str, Any]], payload: Mapping[str, Any], answer: str, context: str, expected_count: int) -> list[dict[str, Any]]:
    """Validate claim coverage, verdict requirements and exact bound references.

    This does not decide whether a selected span supports a verdict.
    """
    from benchmark.qa.judge import CLAIM_VERDICTS
    if type(expected_count) is not int or expected_count < 0 or len(claims) != expected_count:
        raise ValueError('claim count mismatch')
    if len(payload.get('must_have_statements', [])) != expected_count:
        raise ValueError('payload claim count mismatch')
    seen = set()
    fields = {'must_have_index', 'verdict', 'reason', 'answer_refs', 'context_refs'}
    for claim in claims:
        if not isinstance(claim, Mapping) or set(claim) != fields:
            raise ValueError('invalid claim fields')
        n = claim['must_have_index']
        if type(n) is not int or n < 1 or n > expected_count or n in seen:
            raise ValueError('invalid or duplicate claim index')
        seen.add(n)
        verdict = claim['verdict']
        if not isinstance(verdict, str) or verdict not in CLAIM_VERDICTS or not isinstance(claim['reason'], str) or not claim['reason'].strip():
            raise ValueError('invalid verdict or reason')
        if verdict in {'expressed_supported', 'expressed_unsupported'} and not claim['answer_refs']:
            raise ValueError('expressed verdict requires answer reference')
        if verdict == 'expressed_supported' and not claim['context_refs']:
            raise ValueError('supported verdict requires context reference')
    result = resolve_contiguous_refs(claims, answer, context, payload['answer_spans'], payload['context_spans'], target_chars=payload['target_chars'])
    return sorted(result, key=lambda row: row['must_have_index'])


def span_model_view(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Expose span IDs and text to the model while retaining offsets locally."""
    return {
        'question': payload['question'],
        'answer_spans': [{'id': span['id'], 'text': span['text']} for span in payload['answer_spans']],
        'context_spans': [{'id': span['id'], 'text': span['text']} for span in payload['context_spans']],
        'must_have_statements': list(payload['must_have_statements']),
    }


def build_span_judge_messages(question: str, answer: str, context: str, gold_answer: str, must_have: Sequence[str], *, target_chars: int = 700) -> tuple[str, str, dict[str, Any]]:
    """Build a separate experimental Judge protocol; do not mix with quote-v3."""
    import json
    binding = build_span_judge_payload(question, answer, context, must_have, target_chars=target_chars)
    user = span_model_view(binding)
    user['gold_answer'] = gold_answer
    system = (
        '你是产前超声循证问答评测员。只按问题、答案、证据和金标准判断，'
        '对每条 must_have_statements 判断是否完整表达且证据是否直接支持；不要只看关键词。'
        '逐项返回 verdict：expressed_supported、expressed_unsupported、not_expressed、'
        'wording_difference、evidence_insufficient 或 cannot_determine。'
        '对答案和证据各自选择连续、有序的片段编号数组 answer_refs 和 context_refs，'
        '每个数组最多四项；不得跨证据编号、跳号或拼接无关片段。没有证据时用空数组。'
        'expressed_supported 必须两组均非空，expressed_unsupported 必须 answer_refs 非空。'
        '另给 faithfulness、answer_relevance、completeness、answer_correctness 四项 0 到 1 分。'
        '片段存在不证明语义支持；不确定时选择非肯定判定。仅输出 JSON，格式：'
        '{"scores":{"faithfulness":0,"answer_relevance":0,"completeness":0,"answer_correctness":0},'
        '"rationale":"理由","claim_assessments":[{"must_have_index":1,"verdict":"expressed_supported",'
        '"reason":"理由","answer_refs":["A1"],"context_refs":["C1"]}]}'
    )
    return system, json.dumps(user, ensure_ascii=False), binding


def validate_span_judge_result(result: Mapping[str, Any], binding: Mapping[str, Any], answer: str, context: str) -> dict[str, Any]:
    """Validate a complete experimental result without endorsing its judgments."""
    import math
    from benchmark.qa.judge import claim_assessment_summary
    if not isinstance(result, Mapping) or set(result) != {'scores', 'rationale', 'claim_assessments'}:
        raise ValueError('invalid Judge result fields')
    fields = {'faithfulness', 'answer_relevance', 'completeness', 'answer_correctness'}
    scores = result['scores']
    if not isinstance(scores, Mapping) or set(scores) != fields:
        raise ValueError('invalid score fields')
    for value in scores.values():
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError('scores must be finite numbers in [0, 1]')
    if not isinstance(result['rationale'], str) or not result['rationale'].strip():
        raise ValueError('rationale must be nonempty')
    claims = result['claim_assessments']
    if not isinstance(claims, list):
        raise ValueError('claim assessments must be a list')
    validated = validate_span_claims(claims, binding, answer, context, len(binding['must_have_statements']))
    return {'scores': dict(scores), 'rationale': result['rationale'], 'claim_assessments': validated,
            'claim_assessment_summary': claim_assessment_summary(validated)}

"""Isolated span-bound alternate Judge; results never enter formal GPT-5 scores."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import time
from pathlib import Path

from benchmark.pace_research.alternate_judge_diagnostic import _summary
from benchmark.pace_research.judge_span_refs import build_span_judge_messages, validate_span_judge_result
from benchmark.pace_research.llm_client import build_client, complete_once
from benchmark.pace_research.paired_framework_run import render_context
from benchmark.pace_research.transport import ObservationSink


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


async def run(*, cases_path: Path, results_path: Path, dataset_path: Path, output_dir: Path,
              model: str, interval_seconds: float, question_ids: tuple[str, ...]) -> dict:
    if interval_seconds < 600:
        raise ValueError('span Judge requires at least 600 seconds between requests')
    cases = {str(r['question_id']): r for r in _rows(cases_path)}
    gold = {str(r['question_id']): r for r in json.loads(dataset_path.read_text(encoding='utf-8'))}
    generation_rows = [r for r in _rows(results_path) if r.get('kind') == 'generate']
    generations = {}
    for row in generation_rows:
        key = (str(row['question_id']), str(row['system']))
        if key in generations:
            raise ValueError(f'duplicate generation: {key}')
        generations[key] = row
    targets = [(qid, arm) for qid in question_ids for arm in ('PACE', 'ReMe')]
    if not question_ids or len(set(question_ids)) != len(question_ids):
        raise ValueError('question IDs must be nonempty and unique')
    for qid, arm in targets:
        row = generations.get((qid, arm))
        if qid not in cases or qid not in gold or not row or row.get('status') != 'response_received' or row.get('finish_reason') != 'completed' or not row.get('text'):
            raise ValueError(f'missing complete generation: {qid}/{arm}')
    output_dir.mkdir(parents=True, exist_ok=False)
    manifest = {'artifact': 'isolated-span-judge-diagnostic', 'status': 'running', 'model': model,
                'cases_sha256': _sha(cases_path), 'results_sha256': _sha(results_path),
                'dataset_sha256': _sha(dataset_path), 'question_ids': list(question_ids),
                'interval_seconds': interval_seconds, 'external_requests': 0,
                'cost_status': 'unknown_no_registered_official_price',
                'protocol': 'source-bound-contiguous-span-references-v1',
                'mixing_policy': 'never merge with GPT-5 formal quote scores'}
    manifest_path = output_dir / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    client = build_client(base_url=os.environ['RAG_API_BASE'], api_key=os.environ['RAG_API_KEY'],
                          timeout_seconds=180, observation=ObservationSink())
    rows = []
    last_start = None
    try:
        for qid, arm in targets:
            if last_start is not None:
                await asyncio.sleep(max(0.0, interval_seconds - (time.monotonic() - last_start)))
            case, g = cases[qid], gold[qid]
            answer = str(generations[(qid, arm)]['text'])
            context = render_context(case['systems'][arm], version='common-evidence-v1')
            system, user, binding = build_span_judge_messages(str(case['question']), answer, context,
                str(g['gold_answer']), [str(v) for v in g.get('must_have_statements', [])])
            row = {'question_id': qid, 'system': arm, 'model': model, 'kind': 'alternate_span_judge',
                   'messages_sha256': hashlib.sha256((system + '\n' + user).encode()).hexdigest(),
                   'cost_status': 'unknown'}
            last_start = time.monotonic()
            try:
                result = await complete_once(client, model=model, system_prompt=system, user_prompt=user,
                    max_output_tokens=4500, text_format={'type': 'json_object'})
                row.update({k: result.get(k) for k in ('request_id', 'request_model', 'response_model', 'usage', 'finish_reason')})
                row['text'] = str(result.get('text', ''))
                try:
                    if row['finish_reason'] != 'completed':
                        raise ValueError('incomplete response')
                    row['score'] = validate_span_judge_result(json.loads(row['text']), binding, answer, context)
                    row['status'] = 'scored'
                except (ValueError, TypeError, KeyError) as exc:
                    row.update(status='judge_contract_error', error=f'{type(exc).__name__}: {exc}')
            except Exception as exc:
                row.update(status='request_error', error=f'{type(exc).__name__}: {exc}')
            row['elapsed_seconds'] = round(time.monotonic() - last_start, 3)
            rows.append(row)
            manifest['external_requests'] += 1
            with (output_dir / 'results.jsonl').open('a', encoding='utf-8') as f:
                f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n')
                f.flush()
            if row['status'] == 'request_error':
                break
    finally:
        await client.close()
    manifest['status'] = 'completed' if len(rows) == len(targets) else 'aborted_on_request_error'
    manifest['summary'] = _summary(rows)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--cases', type=Path, required=True)
    parser.add_argument('--results', type=Path, required=True)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--model', required=True)
    parser.add_argument('--interval-seconds', type=float, default=600)
    parser.add_argument('--question-ids', nargs='+', required=True)
    a = parser.parse_args()
    result = asyncio.run(run(cases_path=a.cases, results_path=a.results, dataset_path=a.dataset,
        output_dir=a.output_dir, model=a.model, interval_seconds=a.interval_seconds, question_ids=tuple(a.question_ids)))
    print(json.dumps({'status': result['status'], 'summary': result.get('summary')}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

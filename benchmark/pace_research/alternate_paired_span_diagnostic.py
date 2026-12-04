"""Paired alternate-model diagnostic with source-bound span Judge in one pass.

This avoids spending a second Judge request on verbatim quote-v3 parsing after
an answer has already been generated. It remains exploratory and cannot be
merged into the registered GPT-5 score ledger.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import time
from pathlib import Path
from typing import Any

from benchmark.pace_research.judge_span_refs import build_span_judge_messages, validate_span_judge_result
from benchmark.pace_research.llm_client import build_client, complete_once
from benchmark.pace_research.paired_framework_run import render_context, render_generation_messages
from benchmark.pace_research.transport import ObservationSink

DEFAULT_GENERATION_MAX_OUTPUT_TOKENS = 4500


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _message_sha(system: str, user: str) -> str:
    return hashlib.sha256((system + '\n' + user).encode()).hexdigest()


def _write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    """Atomically persist request progress so long paced runs are observable."""
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('w', encoding='utf-8') as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _response_model_matches(requested: str, returned: Any) -> bool:
    """Accept the relay's observed stable alias, but reject unrecognized models."""
    return isinstance(returned, str) and (
        returned == requested or (requested == 'gpt-6-luna:stable' and returned == 'gpt-6-luna')
    )


def validate_preflight(path: Path, *, cases_path: Path, dataset_path: Path, model: str,
                       question_ids: tuple[str, ...], pace_prompt_version: str,
                       interval_seconds: float = 600.0, initial_delay_seconds: float = 0.0,
                       generation_max_output_tokens: int = DEFAULT_GENERATION_MAX_OUTPUT_TOKENS,
                       seed_generation_path: Path | None = None) -> None:
    """Bind an exploratory run to its exact preflight before any requests."""
    preflight = json.loads(path.read_text(encoding='utf-8'))
    if (preflight.get('status') != 'passed_no_requests' or preflight.get('model') != model
            or preflight.get('cases_sha256') != _sha(cases_path)
            or preflight.get('dataset_sha256') != _sha(dataset_path)
            or preflight.get('question_ids') != list(question_ids)
            or preflight.get('pace_prompt_version') != pace_prompt_version
            or preflight.get('reme_prompt_version') != 'pace-v2'
            or preflight.get('interval_seconds') != interval_seconds
            or preflight.get('initial_delay_seconds') != initial_delay_seconds
            or preflight.get('generation_max_output_tokens') != generation_max_output_tokens):
        raise ValueError('span preflight inputs do not match execution')
    expected_seed_hash = preflight.get('seed_generation_sha256')
    expected_seed_manifest_hash = preflight.get('seed_manifest_sha256')
    if expected_seed_hash is not None:
        if seed_generation_path is None or _sha(seed_generation_path) != expected_seed_hash:
            raise ValueError('span preflight seed generation does not match execution')
        seed_manifest_path = Path(seed_generation_path).parent / 'manifest.json'
        if (expected_seed_manifest_hash is None or not seed_manifest_path.is_file()
                or _sha(seed_manifest_path) != expected_seed_manifest_hash):
            raise ValueError('span preflight seed manifest does not match execution')
    elif seed_generation_path is not None:
        raise ValueError('span preflight does not bind the supplied seed generation')
    code_hashes = preflight.get('code_sha256')
    if not isinstance(code_hashes, dict) or not code_hashes:
        raise ValueError('span preflight code fingerprints are missing')
    for name, digest in code_hashes.items():
        if _sha(Path(name)) != digest:
            raise ValueError(f'span preflight code changed: {name}')
    cases = {str(row['question_id']): row for row in _jsonl(cases_path)}
    for qid in question_ids:
        for arm, version in (('PACE', pace_prompt_version), ('ReMe', 'pace-v2')):
            system, user = render_generation_messages(cases[qid]['question'], cases[qid]['systems'][arm], prompt_version=version)
            if _message_sha(system, user) != preflight.get('generation_messages_sha256', {}).get(qid, {}).get(arm):
                raise ValueError(f'span preflight generation message changed: {qid}/{arm}')


async def run(*, cases_path: Path, dataset_path: Path, output_dir: Path,
              question_ids: tuple[str, ...], model: str, interval_seconds: float,
              pace_prompt_version: str, seed_generation_path: Path | None = None,
              initial_delay_seconds: float = 0.0, preflight_path: Path | None = None,
              generation_max_output_tokens: int = DEFAULT_GENERATION_MAX_OUTPUT_TOKENS) -> dict[str, Any]:
    if interval_seconds < 600:
        raise ValueError('paired span diagnostic requires interval >= 600 seconds')
    if not math.isfinite(float(initial_delay_seconds)) or initial_delay_seconds < 0:
        raise ValueError('initial delay must be finite and non-negative')
    if type(generation_max_output_tokens) is not int or generation_max_output_tokens <= 0:
        raise ValueError('generation_max_output_tokens must be a positive integer')
    if preflight_path is not None:
        validate_preflight(preflight_path, cases_path=cases_path, dataset_path=dataset_path,
                           model=model, question_ids=question_ids, pace_prompt_version=pace_prompt_version,
                           interval_seconds=interval_seconds, initial_delay_seconds=initial_delay_seconds,
                           generation_max_output_tokens=generation_max_output_tokens,
                           seed_generation_path=seed_generation_path)
    case_rows = _jsonl(cases_path)
    cases = {str(row['question_id']): row for row in case_rows}
    gold = {str(row['question_id']): row for row in json.loads(Path(dataset_path).read_text(encoding='utf-8'))}
    if not question_ids or len(question_ids) != len(set(question_ids)):
        raise ValueError('question IDs must be nonempty and unique')
    if any(qid not in cases or qid not in gold for qid in question_ids):
        raise ValueError('question IDs are absent from cases or dataset')
    prompt_versions = {'PACE': pace_prompt_version, 'ReMe': 'pace-v2'}
    seed_rows: dict[tuple[str, str], dict[str, Any]] = {}
    incomplete_seed_rows: list[dict[str, Any]] = []
    seed_manifest = None
    seed_manifest_path = None
    if seed_generation_path is not None:
        seed_generation_path = Path(seed_generation_path)
        seed_manifest_path = seed_generation_path.parent / 'manifest.json'
        if not seed_manifest_path.is_file():
            raise ValueError('seed generation is missing its manifest')
        seed_manifest = json.loads(seed_manifest_path.read_text(encoding='utf-8'))
        if (seed_manifest.get('model') != model
                or seed_manifest.get('cases_sha256') != _sha(cases_path)
                or seed_manifest.get('dataset_sha256') != _sha(dataset_path)):
            raise ValueError('seed model, cases, or dataset fingerprint differs')
        seed_prompts = seed_manifest.get('prompt_versions', {})
        if seed_prompts != prompt_versions:
            raise ValueError('seed prompt bindings differ')
        for row in _jsonl(seed_generation_path):
            if row.get('kind') != 'generate' or row.get('status') != 'response_received':
                continue
            key = (str(row.get('question_id')), str(row.get('system')))
            if key[0] not in question_ids or key[1] not in {'PACE', 'ReMe'}:
                continue
            system, user = render_generation_messages(
                cases[key[0]]['question'], cases[key[0]]['systems'][key[1]],
                prompt_version=prompt_versions[key[1]])
            expected_hash = _message_sha(system, user)
            # A prompt/context change invalidates that arm's seed and simply
            # causes regeneration. No answer is reused without exact message binding.
            if row.get('messages_sha256') != expected_hash:
                continue
            if row.get('model') != model or not _response_model_matches(model, row.get('response_model')):
                raise ValueError(f'model-mismatched seed generation: {key}')
            if row.get('finish_reason') != 'completed' or not str(row.get('text', '')).strip():
                incomplete_seed_rows.append({
                    'question_id': key[0], 'system': key[1],
                    'finish_reason': row.get('finish_reason'), 'status': row.get('status'),
                    'messages_sha256': expected_hash, 'action': 'regenerate_not_reuse',
                })
                continue
            if key in seed_rows:
                raise ValueError(f'duplicate seed generation: {key}')
            seed_rows[key] = row
    output_dir.mkdir(parents=True, exist_ok=False)
    manifest = {
        'artifact': 'isolated-alternate-paired-span-diagnostic',
        'status': 'running',
        'model': model,
        'question_ids': list(question_ids),
        'cases_sha256': _sha(cases_path),
        'dataset_sha256': _sha(dataset_path),
        'prompt_versions': prompt_versions,
        'interval_seconds': interval_seconds,
        'generation_max_output_tokens': generation_max_output_tokens,
        'initial_delay_seconds': initial_delay_seconds,
        'protocol': 'source-bound-contiguous-span-references-v1-same-source-boundary-v2',
        'external_requests': 0,
        'in_flight': None,
        'reused_generation_count': len(seed_rows),
        'excluded_incomplete_seed_count': len(incomplete_seed_rows),
        'excluded_incomplete_seeds': incomplete_seed_rows,
        'seed_generation_path': str(seed_generation_path) if seed_generation_path else None,
        'seed_generation_sha256': _sha(seed_generation_path) if seed_generation_path else None,
        'seed_manifest_sha256': _sha(seed_manifest_path) if seed_manifest_path else None,
        'cost_status': 'unknown_no_registered_official_price',
        'mixing_policy': 'never merge with GPT-5 formal scores',
    }
    manifest_path = output_dir / 'manifest.json'
    _write_manifest(manifest_path, manifest)
    answers = {key: str(row['text']) for key, row in seed_rows.items()}
    results: list[dict[str, Any]] = []
    sink = ObservationSink()
    client = build_client(base_url=os.environ['RAG_API_BASE'], api_key=os.environ['RAG_API_KEY'],
                          timeout_seconds=180, observation=sink)
    last_start: float | None = None

    async def request(*, kind: str, qid: str, arm: str, system_prompt: str, user_prompt: str,
                      max_output_tokens: int) -> dict[str, Any]:
        nonlocal last_start
        if last_start is None:
            await asyncio.sleep(max(0.0, float(initial_delay_seconds)))
        else:
            await asyncio.sleep(max(0.0, interval_seconds - (time.monotonic() - last_start)))
        last_start = time.monotonic()
        started = time.monotonic()
        row: dict[str, Any] = {'kind': kind, 'question_id': qid, 'system': arm, 'model': model,
                               'messages_sha256': _message_sha(system_prompt, user_prompt),
                               'cost_status': 'unknown'}
        manifest['in_flight'] = {
            'kind': kind,
            'question_id': qid,
            'system': arm,
            'messages_sha256': row['messages_sha256'],
            'started_at_unix': time.time(),
        }
        _write_manifest(manifest_path, manifest)
        try:
            call = await complete_once(client, model=model, system_prompt=system_prompt,
                user_prompt=user_prompt, max_output_tokens=max_output_tokens,
                text_format={'type': 'json_object'} if kind == 'judge' else None)
            row.update({k: call.get(k) for k in ('request_id', 'request_model', 'response_model', 'usage', 'finish_reason')})
            row['text'] = str(call.get('text', ''))
            row['status'] = 'response_received'
        except Exception as exc:
            row['status'] = 'request_error'
            row['error'] = f'{type(exc).__name__}: {exc}'
        row['elapsed_seconds'] = round(time.monotonic() - started, 3)
        results.append(row)
        with (output_dir / 'results.jsonl').open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n')
            handle.flush()
        manifest['external_requests'] += 1
        manifest['in_flight'] = None
        manifest['last_request'] = {
            key: row.get(key)
            for key in ('kind', 'question_id', 'system', 'status', 'request_id', 'response_model')
        }
        _write_manifest(manifest_path, manifest)
        return row

    try:
        for qid in question_ids:
            for arm in ('PACE', 'ReMe'):
                key = (qid, arm)
                if key in seed_rows:
                    continue
                system, user = render_generation_messages(cases[qid]['question'], cases[qid]['systems'][arm],
                    prompt_version=prompt_versions[arm])
                row = await request(kind='generate', qid=qid, arm=arm, system_prompt=system,
                                    user_prompt=user, max_output_tokens=generation_max_output_tokens)
                if (row['status'] != 'response_received' or row.get('finish_reason') != 'completed'
                        or not str(row.get('text', '')).strip()
                        or not _response_model_matches(model, row.get('response_model'))):
                    manifest.update(status='aborted_on_incomplete_generation', error_row=row)
                    _write_manifest(manifest_path, manifest)
                    return manifest
                answers[key] = row['text']
        for qid in question_ids:
            for arm in ('PACE', 'ReMe'):
                context = render_context(cases[qid]['systems'][arm], version='common-evidence-v1')
                system, user, binding = build_span_judge_messages(
                    str(cases[qid]['question']), answers[(qid, arm)], context,
                    str(gold[qid]['gold_answer']), [str(x) for x in gold[qid].get('must_have_statements', [])])
                row = await request(kind='judge', qid=qid, arm=arm, system_prompt=system,
                                    user_prompt=user, max_output_tokens=4500)
                if (row['status'] != 'response_received' or row.get('finish_reason') != 'completed'
                        or not _response_model_matches(model, row.get('response_model'))):
                    manifest.update(status='aborted_on_request_error', error_row=row)
                    _write_manifest(manifest_path, manifest)
                    return manifest
                try:
                    row['score'] = validate_span_judge_result(json.loads(row['text']), binding,
                                                              answers[(qid, arm)], context)
                    row['status'] = 'scored'
                except Exception as exc:
                    row.update(status='judge_contract_error', error=f'{type(exc).__name__}: {exc}')
                with (output_dir / 'scores.jsonl').open('a', encoding='utf-8') as handle:
                    handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n')
                    handle.flush()
    finally:
        await client.close()
    scored = {(r['question_id'], r['system']): r for r in _jsonl(output_dir / 'scores.jsonl') if r.get('status') == 'scored'}
    differences: dict[str, dict[str, float]] = {}
    for qid in question_ids:
        if (qid, 'PACE') in scored and (qid, 'ReMe') in scored:
            p, b = scored[(qid, 'PACE')]['score']['scores'], scored[(qid, 'ReMe')]['score']['scores']
            delta = {name: round(float(p[name]) - float(b[name]), 4)
                     for name in ('faithfulness', 'answer_relevance', 'completeness', 'answer_correctness')}
            delta['four_axis_mean'] = round(sum(delta.values()) / 4, 4)
            differences[qid] = delta
    manifest.update(status='completed', summary={'n_scored': len(scored), 'n_pairs': len(differences),
                   'paired_differences': differences})
    _write_manifest(manifest_path, manifest)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--cases', type=Path, required=True)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--model', required=True)
    parser.add_argument('--interval-seconds', type=float, default=600)
    parser.add_argument('--initial-delay-seconds', type=float, default=0)
    parser.add_argument('--generation-max-output-tokens', type=int,
                        default=DEFAULT_GENERATION_MAX_OUTPUT_TOKENS)
    parser.add_argument('--pace-prompt-version', required=True)
    parser.add_argument('--question-ids', nargs='+', required=True)
    parser.add_argument('--seed-generation-results', type=Path)
    parser.add_argument('--preflight', type=Path, help='validate frozen model, cases, prompts and code before sending')
    args = parser.parse_args()
    result = asyncio.run(run(cases_path=args.cases, dataset_path=args.dataset, output_dir=args.output_dir,
        question_ids=tuple(args.question_ids), model=args.model, interval_seconds=args.interval_seconds,
        initial_delay_seconds=args.initial_delay_seconds, pace_prompt_version=args.pace_prompt_version,
        seed_generation_path=args.seed_generation_results, preflight_path=args.preflight,
        generation_max_output_tokens=args.generation_max_output_tokens))
    print(json.dumps({'status': result['status'], 'external_requests': result['external_requests'],
                      'reused_generation_count': result['reused_generation_count'],
                      'summary': result.get('summary')}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

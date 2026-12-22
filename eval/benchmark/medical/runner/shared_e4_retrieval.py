"""Plan, warm or score the shared E4 retrieval ablation; never generate answers."""

import argparse
from dataclasses import asdict
import fcntl
import json
from math import ceil
from pathlib import Path

import httpx
import numpy as np

from benchmark.medical.evals.e4_update import _EVENT_TYPES, apply_events, build_dynamic_corpus, build_update_questions
from benchmark.medical.evals.e7_controlled_retrieval import RATIOS, _score, _summarize
from benchmark.medical.infra import API_BASE, API_KEY, TOP_KS
from benchmark.medical.retrievers.shared_api import DIMENSIONS, MODEL, SharedAPIIndex, _BATCH, _digest
from benchmark.medical.runner.replay_shared_e5_ablation import _missing_embedding
from benchmark.medical.runner.run_bounded_e5 import _Models, _Stopped
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT, _save, _validate
from benchmark.medical.runner.warm_shared_qa_queries import _key
from benchmark.medical.systems.ours import build_ablations


def _conditions():
    corpus = build_dynamic_corpus()
    questions = {q['qid']: q for q in build_update_questions()}
    for kind in _EVENT_TYPES:
        events = [e for e in corpus['events'] if e['event_type'] == kind]
        for ratio in RATIOS:
            n = ceil(len(events) * ratio)
            selected = [{**questions[e['event_id']], 'is_conflict': kind == 'conflict'} for e in events[:n]]
            if kind == 'conflict':
                for e in events[n:2*n]:
                    q = questions[e['event_id']]
                    selected.append({**q, 'qid': q['qid'] + '-control', 'gold_after': q['gold_before'], 'is_conflict': False})
            chunks = apply_events(corpus['base_chunks'], events, n)
            yield kind, ratio, events[n - 1]['timestamp'], chunks, selected


def _plan(directory: Path, conditions: list) -> tuple[dict, dict[Path, list[str]], list[str]]:
    batches = {}
    queries = set()
    for _, _, _, chunks, questions in conditions:
        for start in range(0, len(chunks), _BATCH):
            texts = [c.text for c in chunks[start:start + _BATCH]]
            batches[_key(directory, texts)] = texts
        queries.update(q['question'] for q in questions)
    snapshot_keys = len(batches)
    for query in sorted(queries):
        batches[_key(directory, [query])] = [query]
    missing = {}
    for path, texts in batches.items():
        if path.is_file():
            _validate(np.load(path, allow_pickle=False), len(texts))
        else:
            missing[path] = texts
    unique = sorted({text for texts in missing.values() for text in texts})
    if len(unique) > _BATCH:
        raise ValueError('The scheduled E4 inputs exceed the single-request ceiling')
    schedule = _digest([(kind, ratio, timestamp, [asdict(c) for c in chunks], qs)
                        for kind, ratio, timestamp, chunks, qs in conditions])
    plan = {'schedule': schedule, 'embedding_model': MODEL, 'embedding_dimensions': DIMENSIONS,
            'conditions': len(conditions), 'question_snapshot_pairs': sum(len(c[-1]) for c in conditions),
            'snapshot_keys': snapshot_keys, 'direct_query_keys': len(queries), 'missing_keys': len(missing),
            'distinct_missing_texts': len(unique), 'generation_requests': 0,
            'embedding_requests_needed': int(bool(unique) and not _key(directory, unique).is_file()),
            'plan_fingerprint': _digest((directory.name, schedule, sorted(p.name for p in missing), unique))}
    return plan, missing, unique


def _materialize(directory: Path, missing: dict[Path, list[str]], unique: list[str], models: _Models) -> None:
    if not unique:
        return
    path = _key(directory, unique)
    cached = path.is_file()
    vectors = np.load(path, allow_pickle=False) if cached else np.asarray(models.embed(unique), dtype=np.float32)
    _validate(vectors, len(unique))
    if not cached:
        _save(path, vectors)
    positions = {text: i for i, text in enumerate(unique)}
    for target, texts in missing.items():
        if target != path:
            _save(target, vectors[[positions[text] for text in texts]])


def _score_cached(conditions: list, schedule: str) -> dict:
    rows = []
    for kind, ratio, timestamp, chunks, selected in conditions:
        index = SharedAPIIndex(chunks, cache_tag='medical-e4', embedder=_missing_embedding)
        for name, system in build_ablations(index).items():
            for k in TOP_KS:
                for q in selected:
                    hits = system.retrieve(q['question'], max(TOP_KS))[:k]
                    rows.append({'task': kind, 'ratio': ratio, 'snapshot': timestamp, 'variant': name, 'k': k,
                                 **_score(q, hits, kind)})
    cells, paired = _summarize(rows)
    return {'eval': 'e7_shared_e4_retrieval', 'schedule': schedule, 'embedding_model': MODEL,
            'embedding_dimensions': DIMENSIONS, 'generator': None, 'top_ks': TOP_KS, 'ratios': RATIOS,
            'bootstrap_unit': 'question; stratified by label for target conflict F1',
            'scope': 'Deterministic retrieval per snapshot; not generation, freshness accuracy or production latency',
            'items': rows, 'cells': cells, 'paired_full_minus_ablation': paired}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--warm-plan', help='Authorize at most one embedding request for this exact offline plan fingerprint')
    mode.add_argument('--score', action='store_true', help='Print the retrieval ablation from cached vectors only')
    args = parser.parse_args()
    conditions = list(_conditions())
    directory = SharedAPIIndex([], cache_tag='medical-e4')._batch_dir
    if not args.warm_plan:
        plan, _, _ = _plan(directory, conditions)
        if args.score and plan['missing_keys']:
            parser.exit(2, 'E4 snapshot or query cache is incomplete; no API calls were made.\n')
        print(json.dumps(_score_cached(conditions, plan['schedule']) if args.score else plan, indent=2))
        return
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / f'{_FROZEN_FINGERPRINT}.authorized-base.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan, missing, texts = _plan(directory, conditions)
        if args.warm_plan != plan['plan_fingerprint']:
            parser.exit(2, 'The E4 input plan has changed; refusing to send requests.\n')
        if not API_BASE or not API_KEY:
            parser.exit(2, 'Shared embedding API configuration is missing.\n')
        with httpx.Client(headers={'Authorization': f'Bearer {API_KEY}'}, timeout=httpx.Timeout(120, connect=30),
                          follow_redirects=False, transport=httpx.HTTPTransport(retries=0)) as client:
            models = _Models(client, limits={'embeddings': 1, 'chat/completions': 0})
            status = {'status': 'stopped_local_error'}
            try:
                _materialize(directory, missing, texts, models)
                status['status'] = 'complete'
            except _Stopped as exc:
                status.update(status='stopped', reason=exc.reason, http_status=str(exc.http_status))
            finally:
                print(json.dumps({**plan, **status, **models.accounting()}, indent=2), flush=True)
            if status['status'] != 'complete':
                raise SystemExit(2)


if __name__ == '__main__':
    main()

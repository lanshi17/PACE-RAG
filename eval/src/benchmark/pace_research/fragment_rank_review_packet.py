"""Build an offline evidence-review packet from hash-bound fragment replays."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path

from benchmark.pace_research.frontier_holdout import DATASET, STORE
from benchmark.pace_research.service_facet_replay import selected_evidence
from prenatal_rag.evidence_store import EvidenceStore

ROOT = Path('docs/archive/2026-12-02')


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_archive(path: Path, expected: str) -> dict:
    data = gzip.decompress(path.read_bytes())
    if _sha(data) != expected:
        raise ValueError(f'context hash mismatch: {path}')
    return json.loads(data)


def run(output: Path) -> dict:
    if output.exists():
        raise FileExistsError(output)
    dev = json.loads((ROOT / 'pace-fragment-rank-paired-exploration.json').read_text())
    pre = json.loads((ROOT / 'pace-fragment-rank-pre-paired-result.json').read_text())
    plan = json.loads((ROOT / 'pace-fragment-rank-pre-eval-plan.json').read_text())
    paths = {
        'baseline': ROOT / 'pace-fragment-rank-dev50-baseline-context.json.gz',
        'candidate': ROOT / 'pace-fragment-rank-dev50-candidate-context.json.gz',
        'pre': ROOT / 'pace-fragment-rank-pre-contexts.json.gz',
    }
    baseline = _read_archive(paths['baseline'], dev['baseline_replay_sha256'])
    candidate = _read_archive(paths['candidate'], dev['candidate_replay_sha256'])
    pre_context = _read_archive(paths['pre'], pre['context_sha256'])
    if _sha(DATASET.read_bytes()) != plan['inputs_sha256'][str(DATASET)]:
        raise ValueError('dataset hash mismatch')
    if _sha((STORE / 'evidence.sqlite3').read_bytes()) != pre_context['store_sha256']:
        raise ValueError('evidence store hash mismatch')
    gold = {r['question_id']: r for r in json.loads(DATASET.read_text())}
    ba = {r['question_id']: r for r in baseline['rows']}
    ca = {r['question_id']: r for r in candidate['rows']}
    if len(ba) != 50 or len(ca) != 50 or ba.keys() != ca.keys():
        raise ValueError('development contexts are not paired')
    pairs = [{'question_id': q, 'dataset': 'dev50', 'baseline': ba[q]['selected_items'],
              'candidate': ca[q]['selected_items']} for q in sorted(ba)]
    seen = set(ba)
    for row in pre_context['rows']:
        q = row['question_id']
        if q in seen:
            raise ValueError('duplicate question ID')
        seen.add(q)
        pairs.append({'question_id': q, 'dataset': 'pre12', 'baseline': row['baseline'],
                      'candidate': row['candidate']})
    if len(pairs) != 62:
        raise ValueError('unexpected question count')
    records = []
    with EvidenceStore(STORE, read_only=True) as store:
        chunks = {int(chunk.anchor_id): chunk for chunk in store.iter_chunks()}
        for pair in pairs:
            q = pair['question_id']
            if q not in gold:
                raise ValueError(f'missing question: {q}')
            g = gold[q]
            claims = [str(c) for c in g['must_have_statements'] if str(c).strip()]
            if not claims:
                raise ValueError(f'missing claims: {q}')
            for arm in ('baseline', 'candidate'):
                selected_evidence(pair[arm], chunks)
            records.append({
                'question_id': q, 'dataset': pair['dataset'], 'question': g['question'],
                'claims': [{'index': i, 'text': c, 'reviews': {
                    arm: {'status': 'pending', 'verdict': None, 'reviewer': None,
                          'evidence_basis': None} for arm in ('baseline', 'candidate')}}
                    for i, c in enumerate(claims, 1)],
                'contexts': {arm: pair[arm] for arm in ('baseline', 'candidate')},
            })
    payload = {
        'artifact': 'pace-fragment-rank-evidence-review-packet',
        'status': 'pending_review', 'selection': 'all 50 development and 12 PRE questions',
        'external_requests': 0, 'reviewed_claims': 0,
        'guidance': 'For each arm, assess whether selected evidence supports the claim in context; quote exact evidence or mark insufficient/uncertain. Do not infer support from a lexical score.',
        'limitations': ['Previously used development questions; not an independent clinical evaluation.',
                        'Evidence availability is not answer correctness or clinical safety.'],
        'bindings': {'dataset_sha256': _sha(DATASET.read_bytes()),
                     'store_sha256': pre_context['store_sha256'],
                     'archive_sha256': {k: _sha(v.read_bytes()) for k, v in paths.items()},
                     'generator_sha256': _sha(Path(__file__).read_bytes())},
        'questions': records,
    }
    raw = (json.dumps(payload, ensure_ascii=False, separators=(',', ':')) + '\n').encode()
    with output.open('xb') as stream:
        with gzip.GzipFile(filename='', fileobj=stream, mode='wb', mtime=0) as zipped:
            zipped.write(raw)
    return {'question_count': len(records), 'claim_count': sum(len(r['claims']) for r in records),
            'review_slots': 2 * sum(len(r['claims']) for r in records),
            'uncompressed_sha256': _sha(raw), 'archive_sha256': _sha(output.read_bytes())}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    print(json.dumps(run(parser.parse_args().out), ensure_ascii=False))

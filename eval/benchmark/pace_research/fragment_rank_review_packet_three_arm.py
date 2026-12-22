"""Extend the immutable two-arm packet with the frozen rank-only experiment."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path

from benchmark.pace_research.fragment_rank_review_validate import PENDING, validate
from benchmark.pace_research.frontier_holdout import STORE
from benchmark.pace_research.service_facet_replay import selected_evidence
from prenatal_rag.evidence_store import EvidenceStore

ROOT = Path('docs/archive/2026-12-02')
ORIGINAL_SHA = 'b4edd000d9281d47ba0dbebe4c1ec684fed7ccb0e60774fdc3fcf214e0535be3'


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run(out: Path) -> dict:
    if out.exists():
        raise FileExistsError(out)
    original_path = ROOT / 'pace-fragment-rank-evidence-review-packet.json.gz'
    original_bytes = original_path.read_bytes()
    if sha(original_bytes) != ORIGINAL_SHA:
        raise ValueError('original packet hash mismatch')
    packet = json.loads(gzip.decompress(original_bytes))
    dev_report_path = ROOT / 'pace-fragment-rank-only-paired-ablation.json'
    pre_report_path = ROOT / 'pace-fragment-rank-only-pre-paired-ablation.json'
    dev_report = json.loads(dev_report_path.read_text())
    pre_report = json.loads(pre_report_path.read_text())
    archives = {'dev50': ROOT / 'pace-fragment-rank-only-dev50-context.json.gz',
                'pre12': ROOT / 'pace-fragment-rank-only-pre-contexts.json.gz'}
    raw = {key: gzip.decompress(path.read_bytes()) for key, path in archives.items()}
    if sha(raw['dev50']) != dev_report['context_sha256'] or sha(raw['pre12']) != pre_report['context_sha256']:
        raise ValueError('rank-only context hash mismatch')
    dev = json.loads(raw['dev50'])
    pre = json.loads(raw['pre12'])
    if pre['store_sha256'] != sha((STORE / 'evidence.sqlite3').read_bytes()):
        raise ValueError('evidence store mismatch')
    rows = {'dev50': {r['question_id']: r for r in dev['rows']},
            'pre12': {r['question_id']: r for r in pre['rows']}}
    if len(rows['dev50']) != 50 or len(rows['pre12']) != 12:
        raise ValueError('rank-only question count mismatch')
    if len(packet['questions']) != 62 or len({q['question_id'] for q in packet['questions']}) != 62:
        raise ValueError('original packet question count mismatch')
    with EvidenceStore(STORE, read_only=True) as store:
        chunks = {int(c.anchor_id): c for c in store.iter_chunks()}
        for question in packet['questions']:
            dataset, qid = question['dataset'], question['question_id']
            row = rows[dataset].pop(qid)
            if dataset == 'pre12' and row['baseline'] != question['contexts']['baseline']:
                raise ValueError(f'PRE baseline mismatch: {qid}')
            items = row['selected_items'] if dataset == 'dev50' else row['candidate']
            selected_evidence(items, chunks)
            question['contexts']['rank_only'] = items
            for claim in question['claims']:
                claim['reviews']['rank_only'] = dict(PENDING)
    if any(rows.values()):
        raise ValueError('unpaired questions remain')
    packet['bindings']['two_arm_packet_sha256'] = ORIGINAL_SHA
    packet['bindings']['rank_only_archives_sha256'] = {k: sha(v.read_bytes()) for k, v in archives.items()}
    packet['bindings']['rank_only_reports_sha256'] = {str(p): sha(p.read_bytes()) for p in (dev_report_path, pre_report_path)}
    packet['bindings']['three_arm_generator_sha256'] = sha(Path(__file__).read_bytes())
    summary = validate(packet, packet)
    encoded = (json.dumps(packet, ensure_ascii=False, separators=(',', ':')) + '\n').encode()
    with out.open('xb') as f:
        with gzip.GzipFile(filename='', fileobj=f, mode='wb', mtime=0) as z:
            z.write(encoded)
    return {'question_count': len(packet['questions']), 'review_slots': summary['total'],
            'completed': summary['completed'], 'archive_sha256': sha(out.read_bytes())}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    print(json.dumps(run(parser.parse_args().out), ensure_ascii=False))

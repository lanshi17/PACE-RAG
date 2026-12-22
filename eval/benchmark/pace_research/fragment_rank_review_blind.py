"""Create blinded, hash-bound review exports and unblind completed CSV files."""
from __future__ import annotations

import argparse
import csv
import copy
import gzip
import hashlib
import html
import json
import random
from pathlib import Path
from typing import Any

from benchmark.pace_research.fragment_rank_review_csv import FIELDS
from benchmark.pace_research.fragment_rank_review_validate import validate

BLIND_FIELDS = ('question_id', 'claim_index', 'blind_arm', 'question', 'claim',
                'status', 'verdict', 'reviewer', 'evidence_index', 'evidence_quote')
BLIND_ARMS = ('A', 'B', 'C')


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_original(path: Path, expected: str) -> tuple[dict[str, Any], str]:
    data = path.read_bytes()
    digest = _sha(data)
    if digest != expected:
        raise ValueError('original packet hash mismatch')
    packet = json.loads(gzip.decompress(data))
    validate(packet, packet)
    if any(set(q['contexts']) != {'baseline', 'rank_only', 'candidate'} for q in packet['questions']):
        raise ValueError('expected a three-arm packet')
    return packet, digest


def _mapping(packet: dict[str, Any], seed: int) -> dict[str, dict[str, str]]:
    result = {}
    for question in packet['questions']:
        arms = list(question['contexts'])
        random.Random(f'{seed}:{question["question_id"]}').shuffle(arms)
        result[question['question_id']] = dict(zip(BLIND_ARMS, arms, strict=True))
    return result


def export_blinded(original: Path, expected_sha256: str, *, csv_out: Path, html_out: Path,
                   key_out: Path, seed: int) -> dict[str, Any]:
    packet, original_sha = _load_original(original, expected_sha256)
    mapping = _mapping(packet, seed)
    slots = []
    page = ['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1"><title>盲化证据审阅</title>',
            '<style>body{font:16px/1.55 system-ui,sans-serif;max-width:1050px;margin:2rem auto;padding:0 1rem;color:#17212a}',
            'section{border-top:2px solid #aaa;margin-top:2rem}details{margin:.7rem 0}pre{white-space:pre-wrap;background:#f4f6f8;padding:1rem;overflow-wrap:anywhere}</style>',
            '</head><body><h1>盲化证据审阅</h1><p>方案标签按题目独立映射。请勿推断算法名称；逐条评估证据是否直接支持声明。</p><nav><ul>']
    for n, q in enumerate(packet['questions'], 1):
        page.append(f'<li><a href="#q{n}">{html.escape(q["question_id"])}</a></li>')
    page.append('</ul></nav>')
    for n, q in enumerate(packet['questions'], 1):
        page += [f'<section id="q{n}"><h2>{html.escape(q["question_id"])}</h2>',
                 f'<p>{html.escape(q["question"])}</p><h3>待评估声明</h3><ol>']
        for claim in q['claims']:
            page.append(f'<li>{html.escape(claim["text"])}</li>')
        page.append('</ol><h3>盲化证据组</h3>')
        for blind_arm, real_arm in mapping[q['question_id']].items():
            items = q['contexts'][real_arm]
            page.append(f'<details><summary>方案 {blind_arm} · {len(items)} 个证据片段</summary>')
            for item in items:
                label = (f"E{item['index']} · {item['source_id']} · 锚点 {item['anchor_id']} · "
                         f"片段 {item.get('fragment_id') or '完整锚点'}")
                page.append(f'<h4>{html.escape(label)}</h4><pre>{html.escape(item["text"])}</pre>')
            page.append('</details>')
            for claim in q['claims']:
                slots.append({'question_id': q['question_id'], 'claim_index': str(claim['index']),
                              'blind_arm': blind_arm, 'question': q['question'], 'claim': claim['text'],
                              'status': 'pending', 'verdict': '', 'reviewer': '',
                              'evidence_index': '', 'evidence_quote': ''})
        page.append('</section>')
    page.append('</body></html>')
    csv_bytes = _csv_bytes(slots)
    html_bytes = ''.join(page).encode('utf-8')
    key = {'artifact': 'pace-fragment-rank-blind-key', 'original_sha256': original_sha,
           'seed': seed, 'question_arm_map': mapping}
    key_bytes = (json.dumps(key, ensure_ascii=False, separators=(',', ':')) + '\n').encode()
    # Refuse any partial overwrite before writing files.
    for destination in (csv_out, html_out, key_out):
        if destination.exists():
            raise FileExistsError(destination)
    for destination, data in ((csv_out, csv_bytes), (html_out, html_bytes), (key_out, key_bytes)):
        with destination.open('xb') as stream:
            stream.write(data)
    return {'questions': len(packet['questions']), 'review_slots': len(slots),
            'csv_sha256': _sha(csv_bytes), 'html_sha256': _sha(html_bytes),
            'key_sha256': _sha(key_bytes), 'original_sha256': original_sha}


def _csv_bytes(rows: list[dict[str, str]], fields: tuple[str, ...] = BLIND_FIELDS) -> bytes:
    import io
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode('utf-8')


def unblind_csv(original: Path, expected_sha256: str, key_path: Path, blind_csv: Path,
                output: Path) -> int:
    packet, original_sha = _load_original(original, expected_sha256)
    key = json.loads(key_path.read_text(encoding='utf-8'))
    if key.get('artifact') != 'pace-fragment-rank-blind-key' or key.get('original_sha256') != original_sha:
        raise ValueError('blind key does not bind to original packet')
    mapping = key.get('question_arm_map')
    if not isinstance(mapping, dict):
        raise ValueError('invalid blind mapping')
    expected = {(q['question_id'], str(c['index']), b): (q, c)
                for q in packet['questions'] for c in q['claims'] for b in BLIND_ARMS}
    seen = set()
    rows = []
    with blind_csv.open(encoding='utf-8', newline='') as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != list(BLIND_FIELDS):
            raise ValueError('blinded CSV headers mismatch')
        for row in reader:
            qid, claim_idx, blind_arm = row['question_id'], row['claim_index'], row['blind_arm']
            key_tuple = (qid, claim_idx, blind_arm)
            if key_tuple not in expected or key_tuple in seen:
                raise ValueError('unknown or duplicate blinded review slot')
            seen.add(key_tuple)
            q, claim = expected[key_tuple]
            if row['question'] != q['question'] or row['claim'] != claim['text']:
                raise ValueError('blinded question/claim changed')
            real_arm = mapping.get(qid, {}).get(blind_arm)
            if real_arm not in q['contexts']:
                raise ValueError('blind key has an invalid arm mapping')
            rows.append({'question_id': qid, 'claim_index': claim_idx, 'arm': real_arm,
                         'question': row['question'], 'claim': row['claim'], 'status': row['status'],
                         'verdict': row['verdict'], 'reviewer': row['reviewer'],
                         'evidence_index': row['evidence_index'], 'evidence_quote': row['evidence_quote']})
    if seen != set(expected):
        raise ValueError('blinded CSV is incomplete')
    edited = copy.deepcopy(packet)
    review_by_key = {
        (q['question_id'], str(c['index']), arm): c['reviews'][arm]
        for q in edited['questions'] for c in q['claims'] for arm in c['reviews']
    }
    for row in rows:
        key_tuple = (row['question_id'], row['claim_index'], row['arm'])
        review = review_by_key[key_tuple]
        if row['status'] == 'pending':
            review.clear()
            review.update({'status': 'pending', 'verdict': None, 'reviewer': None, 'evidence_basis': None})
            continue
        evidence_basis = None
        if row['evidence_index'] or row['evidence_quote']:
            if not row['evidence_index'].isdigit():
                raise ValueError('evidence index must be a positive integer')
            evidence_basis = {'index': int(row['evidence_index']), 'quote': row['evidence_quote']}
        review.update(status=row['status'], verdict=row['verdict'], reviewer=row['reviewer'],
                      evidence_basis=evidence_basis)
    validate(packet, edited)
    if output.exists():
        raise FileExistsError(output)
    with output.open('x', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    export = sub.add_parser('export')
    export.add_argument('--original', required=True, type=Path)
    export.add_argument('--original-sha256', required=True)
    export.add_argument('--csv-out', required=True, type=Path)
    export.add_argument('--html-out', required=True, type=Path)
    export.add_argument('--key-out', required=True, type=Path)
    export.add_argument('--seed', required=True, type=int)
    unblind = sub.add_parser('unblind')
    unblind.add_argument('--original', required=True, type=Path)
    unblind.add_argument('--original-sha256', required=True)
    unblind.add_argument('--key', required=True, type=Path)
    unblind.add_argument('--csv', required=True, type=Path)
    unblind.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    if args.action == 'export':
        result = export_blinded(args.original, args.original_sha256, csv_out=args.csv_out,
                                html_out=args.html_out, key_out=args.key_out, seed=args.seed)
    else:
        count = unblind_csv(args.original, args.original_sha256, args.key, args.csv, args.out)
        result = {'unblinded_review_slots': count}
    print(json.dumps(result, ensure_ascii=False))

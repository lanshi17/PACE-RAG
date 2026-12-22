"""Export/import review slots as CSV, bound to an immutable original packet."""
from __future__ import annotations

import argparse
import copy
import csv
import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

from benchmark.pace_research.fragment_rank_review_validate import validate

FIELDS = ('question_id', 'claim_index', 'arm', 'question', 'claim', 'status',
          'verdict', 'reviewer', 'evidence_index', 'evidence_quote')


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_original(path: Path, expected_sha256: str) -> dict[str, Any]:
    data = path.read_bytes()
    if _sha(data) != expected_sha256:
        raise ValueError('original packet hash mismatch')
    packet = json.loads(gzip.decompress(data))
    validate(packet, packet)
    return packet


def _slots(packet: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, str]]:
    slots = {}
    for question in packet['questions']:
        for claim in question['claims']:
            for arm in sorted(claim['reviews']):
                key = (question['question_id'], str(claim['index']), arm)
                if key in slots:
                    raise ValueError('duplicate original slot')
                slots[key] = {'question_id': key[0], 'claim_index': key[1], 'arm': arm,
                              'question': question['question'], 'claim': claim['text'],
                              'status': 'pending', 'verdict': '', 'reviewer': '',
                              'evidence_index': '', 'evidence_quote': ''}
    return slots


def export_csv(original: Path, expected_sha256: str, output: Path) -> int:
    slots = _slots(_read_original(original, expected_sha256))
    with output.open('x', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(slots.values())
    return len(slots)


def import_csv(original: Path, expected_sha256: str, csv_path: Path, output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(output)
    packet = _read_original(original, expected_sha256)
    edited = copy.deepcopy(packet)
    slots = _slots(packet)
    reviews = {(q['question_id'], str(c['index']), arm): c['reviews'][arm]
               for q in edited['questions'] for c in q['claims'] for arm in c['reviews']}
    seen = set()
    with csv_path.open(encoding='utf-8', newline='') as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != list(FIELDS):
            raise ValueError('CSV headers mismatch')
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError('invalid CSV row')
            key = (row['question_id'], row['claim_index'], row['arm'])
            if key in seen or key not in slots:
                raise ValueError('duplicate or unknown review slot')
            seen.add(key)
            if row['question'] != slots[key]['question'] or row['claim'] != slots[key]['claim']:
                raise ValueError('question or claim changed')
            if row['status'] == 'pending':
                if any(row[k] for k in ('verdict', 'reviewer', 'evidence_index', 'evidence_quote')):
                    raise ValueError('pending review contains values')
                continue
            basis = None
            if row['evidence_index'] or row['evidence_quote']:
                if not row['evidence_index'].isdigit():
                    raise ValueError('evidence index must be a positive integer')
                basis = {'index': int(row['evidence_index']), 'quote': row['evidence_quote']}
            reviews[key].update(status=row['status'], verdict=row['verdict'],
                                reviewer=row['reviewer'], evidence_basis=basis)
    if seen != set(slots):
        raise ValueError('CSV review slots incomplete')
    summary = validate(packet, edited)
    raw = (json.dumps(edited, ensure_ascii=False, separators=(',', ':')) + '\n').encode()
    with output.open('xb') as stream:
        with gzip.GzipFile(filename='', fileobj=stream, mode='wb', mtime=0) as z:
            z.write(raw)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('export', 'import'))
    parser.add_argument('--original', required=True, type=Path)
    parser.add_argument('--original-sha256', required=True)
    parser.add_argument('--csv', required=True, type=Path)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if args.action == 'export':
        print(json.dumps({'slots': export_csv(args.original, args.original_sha256, args.csv)}))
    else:
        if args.out is None:
            parser.error('--out is required for import')
        print(json.dumps(import_csv(args.original, args.original_sha256, args.csv, args.out)))


if __name__ == '__main__':
    main()

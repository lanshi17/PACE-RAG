import csv
import gzip
import hashlib
import json

import pytest

from benchmark.pace_research.fragment_rank_review_csv import export_csv, import_csv


def test_review_csv_roundtrip_and_rejects_wrong_evidence(tmp_path):
    pending = {'status': 'pending', 'verdict': None, 'reviewer': None, 'evidence_basis': None}
    packet = {'artifact': 'pace-fragment-rank-evidence-review-packet', 'questions': [{
        'question_id': 'q', 'question': 'question',
        'contexts': {'baseline': [{'index': 1, 'text': 'baseline evidence'}],
                     'candidate': [{'index': 1, 'text': 'candidate evidence'}]},
        'claims': [{'index': 1, 'text': 'claim', 'reviews': {'baseline': dict(pending), 'candidate': dict(pending)}}],
    }]}
    original = tmp_path / 'original.gz'
    original.write_bytes(gzip.compress(json.dumps(packet).encode()))
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    csv_path = tmp_path / 'reviews.csv'
    assert export_csv(original, digest, csv_path) == 2
    with csv_path.open(newline='') as stream:
        reader = csv.DictReader(stream)
        rows, fields = list(reader), reader.fieldnames
    rows[0].update(status='completed', verdict='supported', reviewer='reviewer',
                   evidence_index='1', evidence_quote='baseline evidence')
    with csv_path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    assert import_csv(original, digest, csv_path, tmp_path / 'out.gz')['completed'] == 1
    rows[0]['evidence_quote'] = 'candidate evidence'
    with csv_path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError, match='selected arm'):
        import_csv(original, digest, csv_path, tmp_path / 'bad.gz')
    assert not (tmp_path / 'bad.gz').exists()

import csv
import gzip
import hashlib
import json

import pytest

from benchmark.pace_research.fragment_rank_review_blind import BLIND_FIELDS, export_blinded, unblind_csv
from benchmark.pace_research.fragment_rank_review_validate import PENDING


def test_blind_export_hides_arms_and_unblind_restores_exact_arm(tmp_path):
    packet = {'artifact': 'pace-fragment-rank-evidence-review-packet', 'questions': [{
        'question_id': 'q', 'question': 'Which evidence supports the claim?',
        'contexts': {arm: [{'index': 1, 'source_id': f'source-{i}', 'anchor_id': '1', 'text': f'evidence passage {i}'}]
                     for i, arm in enumerate(('baseline', 'rank_only', 'candidate'), 1)},
        'claims': [{'index': 1, 'text': 'claim',
                    'reviews': {arm: dict(PENDING) for arm in ('baseline', 'rank_only', 'candidate')}}],
    }]}
    original = tmp_path / 'original.gz'
    original.write_bytes(gzip.compress(json.dumps(packet).encode()))
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    csv_path, html_path, key_path = (tmp_path / name for name in ('blind.csv', 'blind.html', 'key.json'))
    export_blinded(original, digest, csv_out=csv_path, html_out=html_path, key_out=key_path, seed=7)
    html_text, csv_text = html_path.read_text(), csv_path.read_text()
    assert 'baseline' not in html_text and 'rank_only' not in html_text and 'candidate' not in html_text
    assert 'baseline' not in csv_text and 'rank_only' not in csv_text and 'candidate' not in csv_text
    key = json.loads(key_path.read_text())
    mapping = key['question_arm_map']['q']
    assert set(mapping) == {'A', 'B', 'C'} and set(mapping.values()) == {'baseline', 'rank_only', 'candidate'}
    with csv_path.open(newline='') as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
    blind_arm = 'A'
    rows[0].update(status='completed', verdict='supported', reviewer='r', evidence_index='1',
                   evidence_quote=f"evidence passage {('baseline', 'rank_only', 'candidate').index(mapping[blind_arm]) + 1}")
    with csv_path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=BLIND_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    unblinded = tmp_path / 'unblinded.csv'
    assert unblind_csv(original, digest, key_path, csv_path, unblinded) == 3
    with unblinded.open(newline='') as stream:
        restored = next(row for row in csv.DictReader(stream) if row['status'] == 'completed')
    assert restored['arm'] == mapping[blind_arm]
    expected_passage = ('baseline', 'rank_only', 'candidate').index(restored['arm']) + 1
    assert restored['evidence_quote'] == f'evidence passage {expected_passage}'


def test_unblind_rejects_wrong_arm_quote_before_writing(tmp_path):
    pending = {'status': 'pending', 'verdict': None, 'reviewer': None, 'evidence_basis': None}
    packet = {'artifact': 'pace-fragment-rank-evidence-review-packet', 'questions': [{
        'question_id': 'q', 'question': 'question',
        'contexts': {arm: [{'index': 1, 'source_id': arm, 'anchor_id': '1', 'text': f'{arm} evidence'}]
                     for arm in ('baseline', 'rank_only', 'candidate')},
        'claims': [{'index': 1, 'text': 'claim', 'reviews': {arm: dict(pending)
                    for arm in ('baseline', 'rank_only', 'candidate')}}],
    }]}
    original = tmp_path / 'original.gz'
    original.write_bytes(gzip.compress(json.dumps(packet).encode()))
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    csv_path, html_path, key_path = (tmp_path / name for name in ('blind.csv', 'blind.html', 'key.json'))
    export_blinded(original, digest, csv_out=csv_path, html_out=html_path, key_out=key_path, seed=1)
    rows = list(csv.DictReader(csv_path.open()))
    rows[0].update(status='completed', verdict='supported', reviewer='r', evidence_index='1', evidence_quote='wrong evidence')
    with csv_path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=BLIND_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError, match='selected arm|invalid completed'):
        unblind_csv(original, digest, key_path, csv_path, tmp_path / 'invalid.csv')
    assert not (tmp_path / 'invalid.csv').exists()

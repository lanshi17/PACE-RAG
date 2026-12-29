from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from benchmark.pace_research.page_continuation_transform import (
    CONTINUATION_TEXT_SHA256,
    load_verified_continuation,
    transform_paired_cases,
)

ROOT = Path(__file__).resolve().parents[1]
CASE_PATH = ROOT / 'eval/src/benchmark/results/pace_research/paired_framework/20261122-v17-topic-preflight/cases.jsonl'
DB_PATH = ROOT / 'eval/src/benchmark/data/evidence_store/evidence.sqlite3'
PDF_PATH = ROOT / 'eval/src/benchmark/data/raw/ISUOG-Practice-Guidelines-routine-mid-trimester-fetal-ultrasound.pdf'


def _cases():
    return [json.loads(line) for line in CASE_PATH.read_text().splitlines() if line.strip()]


def test_verified_cross_page_continuation_is_source_bound_and_applied_symmetrically():
    bridge = load_verified_continuation(DB_PATH, PDF_PATH)
    assert bridge['continuation_text_sha256'] == CONTINUATION_TEXT_SHA256
    cases, changes = transform_paired_cases(_cases(), bridge)
    assert [row['question_id'] for row in changes] == ['PU-L1-008']
    case = next(row for row in cases if row['question_id'] == 'PU-L1-008')
    for arm in ('PACE', 'ReMe'):
        rows = case['systems'][arm]
        added = [row for row in rows
                 if str(row.get('candidate_id', row.get('anchor_id'))) == '265']
        assert len(added) == 1
        assert added[0]['text'].startswith('the most accurate predictor of gestational age after')
        prior_index = next(i for i, row in enumerate(rows)
                           if row.get('source_id') == 'ISUOG-midtrimester-2022'
                           and str(row.get('candidate_id', row.get('anchor_id'))) == '264'
                           and row['text'].endswith('may be\n  © 2022 International Society of Ultrasound in Obstetrics and Gynecology. Ultrasound Obstet Gynecol 2022; 59: 840–856.'))
        assert rows[prior_index + 1] is added[0]
    unrelated = next(row for row in cases if row['question_id'] == 'PU-L1-004')
    assert all(str(row.get('candidate_id', row.get('anchor_id'))) != '265'
               for arm in ('PACE', 'ReMe') for row in unrelated['systems'][arm])


def test_cross_page_bridge_rejects_a_missing_or_different_arm_context():
    bridge = load_verified_continuation(DB_PATH, PDF_PATH)
    cases = _cases()
    case = next(row for row in cases if row['question_id'] == 'PU-L1-008')
    case['systems']['ReMe'] = [row for row in case['systems']['ReMe'] if row.get('anchor_id') != 264]
    with pytest.raises(ValueError, match='asymmetric previous-page evidence'):
        transform_paired_cases(cases, bridge)


def test_cross_page_bridge_rejects_modified_source_pdf(tmp_path):
    bridge = load_verified_continuation(DB_PATH, PDF_PATH)
    bad_pdf = tmp_path / 'bad.pdf'
    bad_pdf.write_bytes(PDF_PATH.read_bytes() + b' altered')
    # Transform itself only consumes the immutable bridge payload; loading new
    # evidence must fail before a run can be frozen.
    with pytest.raises(ValueError, match='source PDF hash mismatch'):
        load_verified_continuation(DB_PATH, bad_pdf)


def test_page_bridge_requires_matching_14_week_dating_intent():
    bridge = load_verified_continuation(DB_PATH, PDF_PATH)
    cases = _cases()
    target = next(row for row in cases if row['question_id'] == 'PU-L1-008')
    target['question'] = 'How is gestational age established when the first trimester is incomplete?'
    transformed, changes = transform_paired_cases(cases, bridge)
    assert not changes
    case = next(row for row in transformed if row['question_id'] == 'PU-L1-008')
    assert all(str(item.get('candidate_id', item.get('anchor_id'))) != '265'
               for arm in ('PACE', 'ReMe') for item in case['systems'][arm])

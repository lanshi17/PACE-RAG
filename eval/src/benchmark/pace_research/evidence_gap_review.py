"""Build a reproducible gold-aware review queue from frozen paired results.

This is a development diagnostic: the queue must never be passed to the RAG
selector or answer generator. Citation extraction is a review aid, not an
entailment check or an expert clinical assessment.
"""
from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[4]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
DEFAULT_RUN = REPO / 'eval/src/benchmark/results/pace_research/paired_framework/20261115-pacev6-atomic-evidence-coverage-gpt41-v3-r1'
DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_OUT = REPO / 'eval/src/benchmark/results/pace_research/paired_framework/20261115-pacev6-atomic-evidence-coverage-gpt41-v3-r1/evidence-gap-review.json'


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _unique(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    out = {}
    for row in rows:
        value = str(row[key])
        if value in out:
            raise ValueError(f'duplicate {key}: {value}')
        out[value] = row
    return out


def references(reason: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    """Extract only E-number references and preserve their arm-specific meaning."""
    numbers = sorted({int(value) for value in re.findall(r'(?<![A-Za-z0-9])E\s*(\d+)', reason, flags=re.I)})
    valid = []
    invalid = []
    for n in numbers:
        if not 1 <= n <= len(items):
            invalid.append(f'E{n}')
            continue
        item = items[n - 1]
        valid.append({'evidence_id': f'E{n}', 'source_id': item['source_id'],
                      'candidate_id': item.get('candidate_id'), 'fragment_id': item.get('fragment_id'),
                      'text': item['text']})
    return {'referenced_items': valid, 'invalid_reference_ids': invalid}


def build_review(*, run_dir: Path, dataset_path: Path) -> dict[str, Any]:
    run_dir, dataset_path = Path(run_dir), Path(dataset_path)
    protocol_path, results_path, cases_path = (run_dir / n for n in ('protocol.json', 'paired-results.json', 'cases.jsonl'))
    protocol = json.loads(protocol_path.read_text(encoding='utf-8'))
    if _sha(dataset_path) != protocol['materials']['dataset']['sha256']:
        raise ValueError('dataset does not match frozen protocol')
    payload = json.loads(results_path.read_text(encoding='utf-8'))
    if payload.get('status') != 'completed' or not payload.get('all_answer_judges_scored'):
        raise ValueError('paired run must have complete answer Judge scores')
    dataset = _unique(json.loads(dataset_path.read_text(encoding='utf-8')), 'question_id')
    cases = _unique([json.loads(line) for line in cases_path.read_text(encoding='utf-8').splitlines() if line.strip()], 'question_id')
    results = _unique(payload['results'], 'question_id')
    expected = set(protocol['materials']['question_ids'])
    if set(cases) != expected or set(results) != expected or not expected <= set(dataset):
        raise ValueError('question IDs differ across protocol, results, cases, or dataset')
    queue = []
    total = 0
    paired_categories: Counter[str] = Counter()
    for qid in protocol['materials']['question_ids']:
        case, result, gold = cases[qid], results[qid], dataset[qid]
        if case['question'] != gold['question']:
            raise ValueError(f'question text differs: {qid}')
        assessments = {}
        for arm in ('PACE', 'ReMe'):
            rows = result[arm]['judge']['score']['claim_assessments']
            assessments[arm] = _unique(rows, 'must_have_index')
            if set(assessments[arm]) != {str(i) for i in range(1, len(gold['must_have_statements']) + 1)}:
                raise ValueError(f'incomplete claim assessments: {qid} {arm}')
        for i, statement in enumerate(gold['must_have_statements'], 1):
            total += 1
            pace, reme = assessments['PACE'][str(i)], assessments['ReMe'][str(i)]
            pv, rv = pace['verdict'], reme['verdict']
            category = f'{pv} | {rv}'
            paired_categories[category] += 1
            if pv == 'expressed_supported' or rv != 'expressed_supported':
                continue
            arms = {}
            for arm, assessment in (('PACE', pace), ('ReMe', reme)):
                refs = references(str(assessment.get('reason', '')), case['systems'][arm])
                arms[arm] = {'verdict': assessment['verdict'], 'judge_reason': assessment.get('reason', ''),
                             'answer': result[arm]['answer'],
                             'selected_evidence_count': len(case['systems'][arm]), **refs}
            queue.append({'question_id': qid, 'question': case['question'], 'difficulty': case['difficulty'],
                          'must_have_index': i, 'must_have_statement': statement, 'arms': arms,
                          'review_status': 'unreviewed',
                          'review_questions': ['Does PACE selected evidence directly support the complete statement?',
                                               'If so, did its answer omit or narrow it?',
                                               'Is the ReMe evidence and judgment actually sufficient?',
                                               'What retrieval or generation change could be tested without gold at inference?']})
    return {'artifact': 'pace-v6-evidence-gap-review-queue', 'status': 'review_pending',
            'scope': 'Gold-selected development diagnostic; do not use gold statements in inference.',
            'external_requests': 0, 'question_count': len(expected), 'must_have_count': total,
            'selection': 'PACE verdict is not expressed_supported and ReMe verdict is expressed_supported',
            'selected_item_count': len(queue), 'selected_question_count': len({r['question_id'] for r in queue}),
            'paired_verdict_counts': dict(sorted(paired_categories.items())),
            'pace_reason_with_resolved_reference_count': sum(bool(r['arms']['PACE']['referenced_items']) for r in queue),
            'reme_reason_with_resolved_reference_count': sum(bool(r['arms']['ReMe']['referenced_items']) for r in queue),
            'invalid_reference_count': sum(len(r['arms'][arm]['invalid_reference_ids']) for r in queue for arm in ('PACE','ReMe')),
            'source_artifacts': {name: {'path': str(path), 'sha256': _sha(path)} for name,path in
                                 (('protocol',protocol_path),('paired_results',results_path),('cases',cases_path),('dataset',dataset_path))},
            'limitations': ['Judge verdicts and cited references are unverified model outputs, not expert adjudication.',
                            'No E reference in a reason does not mean evidence is absent; all selected items remain in the frozen case manifest.',
                            'A reference is a pointer for review, not proof that the item entails the gold statement.',
                            'The queue is outcome-selected and cannot establish performance on unseen questions.'],
            'items': queue}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, default=DEFAULT_RUN)
    parser.add_argument('--dataset', type=Path, default=DEFAULT_DATASET)
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    result = build_review(run_dir=args.run_dir, dataset_path=args.dataset)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: result[k] for k in ('question_count','must_have_count','selected_item_count','selected_question_count','pace_reason_with_resolved_reference_count','invalid_reference_count')}, ensure_ascii=False))


if __name__ == '__main__':
    main()

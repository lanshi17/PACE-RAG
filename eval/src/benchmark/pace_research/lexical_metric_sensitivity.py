"""Compare lexical proxies with question-level paired bootstrap on frozen arms."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from benchmark.report.bm25_vector_rrf_ablation import _paired_bootstrap

SOURCE = Path('docs/archive/2026-12-01/pace-lexical-metric-audit.json')
OUTPUT = Path('docs/archive/2026-12-01/pace-lexical-metric-sensitivity.json')
ARMS = ('baseline', 'successor_reserve_only', 'superseded_omission_only', 'successor_reserve_plus_omission')
METRICS = ('legacy_substring_union', 'exact_token_union', 'best_single_anchor_exact')


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get('arm') not in ARMS or not isinstance(row.get('claim'), str):
            raise ValueError('invalid arm or claim')
        grouped[(str(row['question_id']), str(row['arm']))].append(row)
    qids = sorted({qid for qid, _ in grouped})
    if not qids:
        raise ValueError('no paired questions')
    for qid in qids:
        baseline_claims = Counter(r['claim'] for r in grouped[(qid, 'baseline')])
        if not baseline_claims or any(Counter(r['claim'] for r in grouped[(qid, arm)]) != baseline_claims for arm in ARMS):
            raise ValueError(f'claims or arms are not paired: {qid}')
    summary: dict[str, Any] = {}
    for metric in METRICS:
        values = {arm: [statistics.fmean(float(r[metric]) for r in grouped[(qid, arm)]) for qid in qids] for arm in ARMS}
        summary[metric] = {'baseline_mean': round(statistics.fmean(values['baseline']), 4), 'arms': {}}
        for arm in ARMS[1:]:
            summary[metric]['arms'][arm] = {
                'mean': round(statistics.fmean(values[arm]), 4),
                **_paired_bootstrap(values[arm], values['baseline']),
                'regressed_question_ids': [qid for qid, new, old in zip(qids, values[arm], values['baseline'], strict=True) if new < old - 1e-12],
            }
    return {'question_count': len(qids), 'metrics': summary}


def run(source: Path, output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(output)
    inputs = [source, Path(__file__), Path('eval/src/benchmark/report/bm25_vector_rrf_ablation.py')]
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}
    audit = json.loads(source.read_text())
    if audit.get('status') != 'completed_local_offline_audit' or audit.get('external_requests') != 0:
        raise ValueError('source must be a completed offline lexical audit')
    result = summarize(audit['rows'])
    if hashes != {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}:
        raise RuntimeError('inputs changed during audit')
    payload = {'artifact': 'pace-lexical-metric-sensitivity', 'status': 'completed_local_offline_audit',
               'external_requests': 0, 'input_sha256': hashes, **result,
               'limitations': ['All three scores are lexical proxies, not semantic support or clinical correctness.',
                               'Best single-anchor overlap can understate legitimate multi-source support.',
                               'Post-hoc development set; bootstrap intervals are descriptive, not promotion evidence.']}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n')
    return payload


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--out', type=Path, default=OUTPUT)
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.out), ensure_ascii=False))

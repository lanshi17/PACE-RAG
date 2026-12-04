"""Summarize validated paired evidence reviews without inferring promotion."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from benchmark.pace_research.fragment_rank_review_validate import validate


def summarize(original: dict[str, Any], reviewed: dict[str, Any]) -> dict[str, Any]:
    validation = validate(original, reviewed)
    pairs: dict[str, Counter[str]] = {}
    counts: dict[str, Counter[str]] = {}
    for question in reviewed['questions']:
        for claim in question['claims']:
            reviews = claim['reviews']
            for arm, review in reviews.items():
                counter = counts.setdefault(arm, Counter())
                counter[review['verdict'] if review['status'] == 'completed' else 'pending'] += 1
            for arm in sorted(reviews):
                if arm == 'baseline':
                    continue
                counter = pairs.setdefault(arm, Counter())
                baseline, candidate = reviews['baseline'], reviews[arm]
                if baseline['status'] != 'completed' or candidate['status'] != 'completed':
                    counter['incomplete'] += 1
                    continue
                if baseline['verdict'] in {'uncertain', 'insufficient'} or candidate['verdict'] in {'uncertain', 'insufficient'}:
                    counter['indeterminate'] += 1
                    continue
                b, c = baseline['verdict'], candidate['verdict']
                counter[f'{b}_to_{c}'] += 1
    verdict_keys = ('supported', 'contradicted', 'insufficient', 'uncertain', 'pending')
    pair_keys = ('incomplete', 'indeterminate', 'supported_to_supported', 'supported_to_contradicted',
                 'contradicted_to_supported', 'contradicted_to_contradicted')
    return {'validation': validation,
            'arm_counts': {arm: {key: counter[key] for key in verdict_keys} for arm, counter in counts.items()},
            'paired_vs_baseline': {arm: {key: counter[key] for key in pair_keys} for arm, counter in pairs.items()},
            'decision': 'not_assessed',
            'limitations': ['Review validation checks provenance and quote placement, not reviewer expertise or semantic correctness.',
                            'These development questions and unblinded reviews cannot establish independent clinical performance.',
                            'Incomplete and indeterminate pairs are reported separately; no automatic promotion decision.']}


def _read(path: Path) -> tuple[dict[str, Any], str]:
    data = path.read_bytes()
    return json.loads(gzip.decompress(data)), hashlib.sha256(data).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--original', required=True, type=Path)
    parser.add_argument('--original-sha256', required=True)
    parser.add_argument('--reviewed', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    original, original_sha = _read(args.original)
    if original_sha != args.original_sha256:
        raise ValueError('original packet hash mismatch')
    reviewed, reviewed_sha = _read(args.reviewed)
    result = {'artifact': 'pace-fragment-rank-review-summary', 'external_requests': 0,
              'original_sha256': original_sha, 'reviewed_sha256': reviewed_sha,
              **summarize(original, reviewed)}
    with args.out.open('x') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print(json.dumps({'completed': result['validation']['completed'], 'pending': result['validation']['pending']}))


if __name__ == '__main__':
    main()

"""Validate review edits against a hash-bound original evidence packet."""
from __future__ import annotations

import argparse
import copy
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

VALID_ARMS = (frozenset({'baseline', 'candidate'}), frozenset({'baseline', 'candidate', 'rank_only'}))
VERDICTS = frozenset({'supported', 'contradicted', 'insufficient', 'uncertain'})
PENDING = {'status': 'pending', 'verdict': None, 'reviewer': None, 'evidence_basis': None}


def validate(original: dict[str, Any], reviewed: dict[str, Any]) -> dict[str, Any]:
    """Accept review fields only; verify quoted evidence against the correct arm."""
    if original.get('artifact') != 'pace-fragment-rank-evidence-review-packet':
        raise ValueError('unexpected packet artifact')
    frozen = copy.deepcopy(reviewed)
    original_questions = original.get('questions')
    questions = frozen.get('questions')
    if not isinstance(original_questions, list) or not isinstance(questions, list) or len(questions) != len(original_questions):
        raise ValueError('question list mismatch')
    if not original_questions:
        raise ValueError('empty review packet')
    arms = frozenset(original_questions[0]['contexts'])
    if arms not in VALID_ARMS:
        raise ValueError('unsupported review arms')
    counts: Counter[str] = Counter()
    for old, new in zip(original_questions, questions, strict=True):
        if not isinstance(new, dict) or not isinstance(new.get('claims'), list) or len(old['claims']) != len(new['claims']):
            raise ValueError('claim list mismatch')
        for old_claim, claim in zip(old['claims'], new['claims'], strict=True):
            reviews = claim.get('reviews')
            if not isinstance(reviews, dict) or set(reviews) != arms or set(old['contexts']) != arms:
                raise ValueError('review arms mismatch')
            if old_claim['reviews'] != {arm: PENDING for arm in arms}:
                raise ValueError('original is not an unreviewed packet')
            for arm in sorted(arms):
                review = reviews[arm]
                if not isinstance(review, dict) or set(review) != set(PENDING):
                    raise ValueError('invalid review fields')
                if review == PENDING:
                    counts['pending'] += 1
                    continue
                verdict, reviewer, basis = review['verdict'], review['reviewer'], review['evidence_basis']
                if review['status'] != 'completed' or verdict not in VERDICTS or not isinstance(reviewer, str) or not reviewer.strip():
                    raise ValueError('invalid completed review')
                if basis is None:
                    if verdict in {'supported', 'contradicted'}:
                        raise ValueError('completed supported/contradicted verdict requires evidence')
                else:
                    if not isinstance(basis, dict) or set(basis) != {'index', 'quote'}:
                        raise ValueError('invalid evidence basis')
                    index, quote = basis['index'], basis['quote']
                    if type(index) is not int or index < 1 or not isinstance(quote, str) or not quote.strip():
                        raise ValueError('invalid evidence index or quote')
                    items = [x for x in old['contexts'][arm] if x['index'] == index]
                    if len(items) != 1 or quote not in items[0]['text']:
                        raise ValueError('evidence quote does not match selected arm')
                counts[verdict] += 1
                reviews[arm] = copy.deepcopy(PENDING)
    if frozen != original:
        raise ValueError('non-review packet content changed')
    return {'total': sum(counts.values()), 'pending': counts['pending'],
            'completed': sum(counts[x] for x in VERDICTS),
            'by_verdict': {v: counts[v] for v in sorted(VERDICTS)},
            'interpretation': 'Structural validation only; reviewer qualifications and semantic correctness are not verified.'}


def _load(path: Path) -> tuple[dict[str, Any], str]:
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    raw = gzip.decompress(data) if path.suffix == '.gz' else data
    return json.loads(raw), digest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--original', type=Path, required=True)
    parser.add_argument('--original-sha256', required=True)
    parser.add_argument('--reviewed', type=Path, required=True)
    args = parser.parse_args()
    original, digest = _load(args.original)
    if digest != args.original_sha256:
        raise ValueError('original packet hash mismatch')
    reviewed, reviewed_sha = _load(args.reviewed)
    print(json.dumps({'original_sha256': digest, 'reviewed_sha256': reviewed_sha,
                      **validate(original, reviewed)}, ensure_ascii=False))


if __name__ == '__main__':
    main()

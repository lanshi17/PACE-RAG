"""Audit concatenation and substring effects in frozen retrieval scores."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from pathlib import Path
from typing import Any

from benchmark.pace_research.gold_facet_evidence_coverage import content_terms, lexical_coverage
from benchmark.pace_research.rrf_context_candidate import DEFAULT_DATASET, DEFAULT_STORE
from prenatal_rag.evidence_store import EvidenceStore

SOURCE = Path('docs/archive/2026-12-01/pace-version-successor-selector-ablation-v1.json')
OUTPUT = Path('docs/archive/2026-12-01/pace-lexical-metric-audit.json')


def compare_claim(claim: str, evidence: list[dict[str, Any]]) -> dict[str, Any]:
    """Report lexical proxies; none establishes semantic support."""
    terms = content_terms(claim)
    texts = [str(item['text']) for item in evidence]
    exact = [terms & content_terms(text) for text in texts]
    union = set().union(*exact) if exact else set()
    best = max(exact, key=len, default=set())
    denominator = len(terms)
    def ratio(values: set[str]) -> float:
        return round(len(values) / denominator, 4) if denominator else 1.0
    legacy = lexical_coverage(claim, evidence)
    return {
        'legacy_substring_union': legacy['matched_term_ratio'],
        'exact_token_union': ratio(union),
        'best_single_anchor_exact': ratio(best),
        'substring_only_terms': sorted(set(legacy['matched_terms']) - union),
        'terms_distributed_across_anchors': sorted(union - best),
    }


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(source: Path = SOURCE, output: Path = OUTPUT) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(output)
    paths = [source, DEFAULT_DATASET, DEFAULT_STORE / 'evidence.sqlite3', Path(__file__),
             Path('eval/src/benchmark/pace_research/gold_facet_evidence_coverage.py')]
    hashes = {str(path): _sha(path) for path in paths}
    experiment = json.loads(source.read_text())
    if experiment.get('status') != 'completed_posthoc_no_requests':
        raise ValueError('expected completed frozen selector ablation')
    if experiment.get('dataset_sha256') != hashes[str(DEFAULT_DATASET)] or experiment.get('evidence_store_sha256') != hashes[str(DEFAULT_STORE / 'evidence.sqlite3')]:
        raise ValueError('frozen experiment dataset/store hash mismatch')
    gold = {str(row['question_id']): row for row in json.loads(DEFAULT_DATASET.read_text())}
    with EvidenceStore(DEFAULT_STORE, read_only=True) as store:
        chunks = {int(c.anchor_id): c for c in store.iter_chunks()}
    rows = []
    for row in experiment['rows']:
        record = gold[row['question_id']]
        if row['question'] != record['question']:
            raise ValueError(f"question mismatch: {row['question_id']}")
        for arm, result in row['arms'].items():
            ids = result['selection']['anchor_ids']
            evidence = [{'text': chunks[int(i)].text} for i in ids]
            for claim in record.get('must_have_statements', []):
                scores = compare_claim(str(claim), evidence)
                rows.append({'question_id': row['question_id'], 'arm': arm,
                             'claim': claim, 'anchor_ids': ids, **scores})
    summary = {}
    for arm in experiment['policies']:
        selected = [r for r in rows if r['arm'] == arm]
        summary[arm] = {
            'claim_count': len(selected),
            'mean_legacy_substring_union': round(statistics.fmean(r['legacy_substring_union'] for r in selected), 4),
            'mean_exact_token_union': round(statistics.fmean(r['exact_token_union'] for r in selected), 4),
            'mean_best_single_anchor_exact': round(statistics.fmean(r['best_single_anchor_exact'] for r in selected), 4),
            'claims_with_substring_only_terms': sum(bool(r['substring_only_terms']) for r in selected),
            'claims_with_terms_distributed_across_anchors': sum(bool(r['terms_distributed_across_anchors']) for r in selected),
        }
    if hashes != {str(path): _sha(path) for path in paths}:
        raise RuntimeError('audit inputs changed during analysis')
    payload = {'artifact': 'pace-lexical-metric-audit', 'status': 'completed_local_offline_audit',
               'external_requests': 0, 'input_sha256': hashes, 'summary': summary, 'rows': rows,
               'limitations': ['These are lexical proxies; exact words in one anchor do not establish entailment, eligibility, or answer quality.',
                               'The single-anchor proxy can understate claims legitimately supported by multiple sources.',
                               'Post-hoc development-set audit; no model, expert review, or production change.']}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n')
    return payload


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--out', type=Path, default=OUTPUT)
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.out)['summary'], ensure_ascii=False))

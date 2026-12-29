"""Offline synthetic coverage-routing ablation on frozen fragment contexts."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from benchmark.pace_research.gold_facet_evidence_coverage import STOP
from prenatal_rag.retrieval.bm25 import tokenize
from prenatal_rag.service.contracts import Coverage, SearchResponse, item_from_dict
from pace_runtime.gate import coverage_publication_block_reason

ROOT = Path('docs/archive/2026-12-02')
ARCHIVE = ROOT / 'pace-fragment-rank-dev50-baseline-context.json.gz'
REPORT = ROOT / 'pace-fragment-rank-paired-exploration.json'


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run(out: Path) -> dict[str, Any]:
    if out.exists():
        raise FileExistsError(out)
    raw = gzip.decompress(ARCHIVE.read_bytes())
    if _sha(raw) != json.loads(REPORT.read_text())['baseline_replay_sha256']:
        raise ValueError('frozen baseline hash mismatch')
    frozen = json.loads(raw)
    counts = {'scenarios': 0, 'stopword_only_edges': 0}
    transitions = []
    for row in frozen['rows']:
        qid = row['question_id']
        events = [t for t in row['trace'] if t.get('stage') == 'facet_evidence_attribution']
        if len(events) != 1 or events[0].get('basis') != 'per_query_fragment_bm25_candidates':
            raise ValueError(f'invalid facet event: {qid}')
        attribution = events[0]['facet_evidence_indices']
        items = {item['index']: item for item in row['selected_items']}
        if len(items) != len(row['selected_items']):
            raise ValueError(f'duplicate evidence index: {qid}')
        filtered = {}
        for facet, indices in attribution.items():
            tokens = set(tokenize(facet))
            kept = []
            for index in indices:
                matched = tokens & set(tokenize(items[index]['text']))
                if not matched:
                    raise ValueError(f'facet attribution without token match: {qid}/{index}')
                if matched - STOP:
                    kept.append(index)
                else:
                    counts['stopword_only_edges'] += 1
            filtered[facet] = kept
        cov = row['coverage']
        response = SearchResponse(
            question=qid, items=tuple(item_from_dict(item) for item in row['selected_items']),
            coverage=Coverage(facets=tuple(cov['facets']), uncovered_facets=tuple(cov['uncovered_facets']),
                              missing_roles=tuple(cov['missing_roles']), comparison_missing=tuple(cov['comparison_missing']),
                              incomplete_reasons=tuple(cov['incomplete_reasons'])),
            budget={}, trace=tuple(row['trace']), fingerprint='offline-synthetic-fixture',
        )
        candidate = replace(response, trace=tuple(
            {**event, 'facet_evidence_indices': filtered}
            if event.get('stage') == 'facet_evidence_attribution' else event
            for event in row['trace']
        ))
        for item in row['selected_items']:
            index = item['index']
            answer = '\n'.join(f'{facet} [E{index}].' for facet in cov['facets'])
            before = coverage_publication_block_reason(answer, response)
            after = coverage_publication_block_reason(answer, candidate)
            counts['scenarios'] += 1
            if before is None and after is not None:
                transitions.append({'question_id': qid, 'evidence_index': index,
                                    'anchor_id': item['anchor_id'], 'fragment_id': item['fragment_id'],
                                    'before': before, 'after': after})
    sources = [ARCHIVE, REPORT, Path(__file__), Path('src/prenatal_rag/retrieval/bm25.py'),
               Path('eval/src/benchmark/pace_research/gold_facet_evidence_coverage.py'),
               Path('src/pace_runtime/coverage_ack.py'), Path('src/pace_runtime/gate.py'),
               Path('src/prenatal_rag/service/contracts.py')]
    result = {'artifact': 'pace-fragment-facet-routing-ablation', 'status': 'completed_local_offline_simulation',
              'external_requests': 0, 'input_sha256': {str(p): _sha(p.read_bytes()) for p in sources},
              **counts, 'previously_passed_now_blocked': len(transitions),
              'questions_with_transition': len({r['question_id'] for r in transitions}), 'transitions': transitions,
              'limitations': ['Synthetic facet-echo answers do not estimate real publication rates.',
                              'Only coverage routing is tested, not semantic, citation, version, safety, or ReMe verification.',
                              'Stopword matches are not proof of irrelevance.']}
    with out.open('x') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write('\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    print(json.dumps(run(parser.parse_args().out), ensure_ascii=False))

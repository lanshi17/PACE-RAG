"""Offline development ablation: replace fragment rank, preserve relevance."""
import hashlib
import importlib
import json
from dataclasses import replace
from pathlib import Path

from benchmark.pace_research import service_facet_replay as replay

plan = json.loads(Path('docs/2026-12-02/pace-fragment-rank-only-plan.json').read_text())
for path, expected in plan['input_sha256'].items():
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != expected:
        raise ValueError(f'plan input changed: {path}')
service = importlib.import_module('prenatal_rag.service.search')
original_search = replay.search
original_select = service.select_joint


def search(request, **kwargs):
    return original_search(replace(request, candidate_limit=16, fragment_threshold_tokens=600,
                                   fragment_max_tokens=600), **kwargs)


def ranked_select(candidates, **kwargs):
    return original_select([replace(c, retrieval_rank=i + 1) for i, c in enumerate(candidates)], **kwargs)


replay.search = search
service.select_joint = ranked_select
cache = Path('benchmark/results/pace_research/facet_embeddings/20261128-v33-planned-facets-r2.json')
out = Path('/tmp/pace-fragment-rank-only-dev50-20261202.json')
result = replay.run(cache_path=cache, out_path=out)
print(json.dumps({'questions': len(result['rows']), 'summary': result['summary']}))

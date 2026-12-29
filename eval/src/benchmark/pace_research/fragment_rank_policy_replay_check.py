"""Check offline fragment policy implementations against frozen 50-case replays."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib
import json
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

from benchmark.pace_research import service_facet_replay as replay
from benchmark.pace_research.fragment_rank_policy import apply_fragment_policy

ROOT = Path('docs/archive/2026-12-02')
CACHE = Path('eval/src/benchmark/results/pace_research/facet_embeddings/20261128-v33-planned-facets-r2.json')
POLICIES = {
    'baseline': ('pace-fragment-rank-dev50-baseline-context.json.gz', 'pace-fragment-rank-paired-exploration.json', 'baseline_replay_sha256'),
    'rank_only': ('pace-fragment-rank-only-dev50-context.json.gz', 'pace-fragment-rank-only-paired-ablation.json', 'context_sha256'),
    'rank_plus_relevance': ('pace-fragment-rank-dev50-candidate-context.json.gz', 'pace-fragment-rank-paired-exploration.json', 'candidate_replay_sha256'),
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def selected_items_equivalent(
    current_items: list[dict[str, Any]],
    historical_items: list[dict[str, Any]],
) -> bool:
    """Compare selection semantics while accepting pre-line historical rows.

    The HTTP evidence contract added the rendered ``line`` field after the
    frozen fragment archives were created.  All selection/provenance fields
    remain strict; a historical row that already has ``line`` must match, and
    every current row must carry a non-empty rendered line.
    """
    if len(current_items) != len(historical_items):
        return False
    for current, historical in zip(current_items, historical_items):
        current_line = current.get("line")
        if not isinstance(current_line, str) or not current_line.strip():
            return False
        historical_line = historical.get("line")
        if historical_line is not None and current_line != historical_line:
            return False
        current_semantic = {key: value for key, value in current.items() if key != "line"}
        historical_semantic = {key: value for key, value in historical.items() if key != "line"}
        if current_semantic != historical_semantic:
            return False
    return True


def run(out: Path) -> dict[str, Any]:
    if out.exists():
        raise FileExistsError(out)
    frozen = {}
    bindings = {}
    for policy, (filename, report_name, key) in POLICIES.items():
        path, report_path = ROOT / filename, ROOT / report_name
        data = gzip.decompress(path.read_bytes())
        report = json.loads(report_path.read_text())
        if sha(data) != report[key]:
            raise ValueError(f'archive hash mismatch for {policy}')
        frozen[policy] = json.loads(data)
        bindings[str(path)] = sha(path.read_bytes())
        bindings[str(report_path)] = sha(report_path.read_bytes())
    bindings[str(CACHE)] = sha(CACHE.read_bytes())
    policy_path = Path('eval/src/benchmark/pace_research/fragment_rank_policy.py')
    bindings[str(policy_path)] = sha(policy_path.read_bytes())
    bindings[__file__] = sha(Path(__file__).read_bytes())
    service = importlib.import_module('prenatal_rag.service.search')
    original_select, original_search = service.select_joint, replay.search

    def search(request, **kwargs):
        return original_search(replace(request, candidate_limit=16, fragment_threshold_tokens=600,
                                       fragment_max_tokens=600), **kwargs)

    checks = {}
    try:
        replay.search = search
        with tempfile.TemporaryDirectory(prefix='pace-fragment-policy-check-') as tmp:
            for policy in POLICIES:
                def select(candidates, *, _policy=policy, **kwargs):
                    return original_select(apply_fragment_policy(candidates, policy=_policy), **kwargs)
                service.select_joint = select
                current = replay.run(cache_path=CACHE, out_path=Path(tmp) / f'{policy}.json')
                historical = frozen[policy]
                if current['input_binding'] != historical['input_binding']:
                    raise ValueError(f'input binding mismatch for {policy}')
                current_rows = {r['question_id']: r for r in current['rows']}
                historical_rows = {r['question_id']: r for r in historical['rows']}
                if len(current_rows) != 50 or current_rows.keys() != historical_rows.keys():
                    raise ValueError(f'question mismatch for {policy}')
                mismatches = [
                    q for q in current_rows
                    if not selected_items_equivalent(
                        current_rows[q]['selected_items'], historical_rows[q]['selected_items']
                    )
                ]
                if mismatches:
                    raise ValueError(f'selected item mismatch for {policy}: {mismatches}')
                checks[policy] = {'questions': len(current_rows), 'selected_items_exact_match': True,
                                  'input_binding': current['input_binding']}
    finally:
        service.select_joint, replay.search = original_select, original_search
    if any(sha(Path(path).read_bytes()) != digest for path, digest in bindings.items()):
        raise RuntimeError('input changed during check')
    result = {'artifact': 'pace-fragment-policy-replay-check', 'status': 'passed_local_offline',
              'external_requests': 0, 'checks': checks, 'input_sha256': bindings,
              'limitations': ['Verifies reproducibility of existing development selections, not semantic support or independent quality.',
                              'The selection override is process-local and restored after each run; no production defaults changed.']}
    with out.open('x') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    print(json.dumps(run(parser.parse_args().out), ensure_ascii=False))

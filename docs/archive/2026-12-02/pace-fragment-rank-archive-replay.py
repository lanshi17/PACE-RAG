"""Post-hoc sensitivity audit of frozen fragment-rank experiments; no network."""
import gzip
import hashlib
import json
import random
import statistics
from pathlib import Path

from benchmark.pace_research.frontier_holdout import DATASET, STORE
from benchmark.pace_research.lexical_metric_audit import compare_claim
from benchmark.pace_research.service_facet_replay import selected_evidence
from prenatal_rag.evidence_store import EvidenceStore

sha = lambda raw: hashlib.sha256(raw).hexdigest()  # noqa: E731
plan = json.loads(Path('docs/2026-12-02/pace-fragment-rank-pre-eval-plan.json').read_text())
pre_report = json.loads(Path('docs/2026-12-02/pace-fragment-rank-pre-paired-result.json').read_text())
dev_report = json.loads(Path('docs/2026-12-02/pace-fragment-rank-paired-exploration.json').read_text())
pre_bytes = gzip.decompress(Path('docs/2026-12-02/pace-fragment-rank-pre-contexts.json.gz').read_bytes())
base_bytes = gzip.decompress(Path('docs/2026-12-02/pace-fragment-rank-dev50-baseline-context.json.gz').read_bytes())
candidate_bytes = gzip.decompress(Path('docs/2026-12-02/pace-fragment-rank-dev50-candidate-context.json.gz').read_bytes())
assert sha(pre_bytes) == pre_report['context_sha256']
assert sha(base_bytes) == dev_report['baseline_replay_sha256']
assert sha(candidate_bytes) == dev_report['candidate_replay_sha256']
assert sha(DATASET.read_bytes()) == plan['inputs_sha256'][str(DATASET)]
assert sha((STORE / 'evidence.sqlite3').read_bytes()) == json.loads(pre_bytes)['store_sha256']
gold = {r['question_id']: r for r in json.loads(DATASET.read_text())}
pre = json.loads(pre_bytes)['rows']
base = json.loads(base_bytes)['rows']
candidate = json.loads(candidate_bytes)['rows']
assert len(base) == len(candidate) == 50 and len(pre) == 12
assert len({r['question_id'] for r in pre}) == 12
assert [r['question_id'] for r in base] == [r['question_id'] for r in candidate]
assert not ({r['question_id'] for r in pre} & {r['question_id'] for r in base})
sets = {'dev50': [{'question_id': a['question_id'], 'baseline': a['selected_items'], 'candidate': b['selected_items']} for a, b in zip(base, candidate, strict=True)], 'pre12': pre}
with EvidenceStore(STORE, read_only=True) as store:
    chunks = {int(c.anchor_id): c for c in store.iter_chunks()}
output = {'artifact': 'pace-fragment-rank-lexical-sensitivity', 'external_requests': 0, 'source_hashes': {'pre_context': sha(pre_bytes), 'dev_baseline': sha(base_bytes), 'dev_candidate': sha(candidate_bytes), 'dataset': sha(DATASET.read_bytes()), 'store': sha((STORE / 'evidence.sqlite3').read_bytes()), 'metric_code': sha(Path('benchmark/pace_research/lexical_metric_audit.py').read_bytes()), 'script': sha(Path(__file__).read_bytes())}, 'datasets': {}}
metrics = ('legacy_substring_union', 'exact_token_union', 'best_single_anchor_exact')
for dataset, rows in sets.items():
    qrows = []
    for row in rows:
        claims = [str(s) for s in gold[row['question_id']]['must_have_statements'] if str(s).strip()]
        if not claims:
            raise ValueError('missing claims')
        arms = {arm: selected_evidence(row[arm], chunks) for arm in ('baseline', 'candidate')}
        scores = {arm: [compare_claim(c, ev) for c in claims] for arm, ev in arms.items()}
        qrows.append({'question_id': row['question_id'], 'arms': {arm: {metric: statistics.fmean(x[metric] for x in scores[arm]) for metric in metrics} for arm in arms}, 'claims_with_substring_only': {arm: sum(bool(x['substring_only_terms']) for x in scores[arm]) for arm in arms}})
    summaries = {}
    for metric in metrics:
        deltas = [r['arms']['candidate'][metric] - r['arms']['baseline'][metric] for r in qrows]
        rng = random.Random(20261202)
        bootstrap = sorted(statistics.fmean(rng.choice(deltas) for _ in deltas) for _ in range(10000))
        summaries[metric] = {'baseline_mean': statistics.fmean(r['arms']['baseline'][metric] for r in qrows), 'candidate_mean': statistics.fmean(r['arms']['candidate'][metric] for r in qrows), 'mean_delta': statistics.fmean(deltas), 'wins_ties_losses': [sum(d > 1e-9 for d in deltas), sum(abs(d) <= 1e-9 for d in deltas), sum(d < -1e-9 for d in deltas)], 'paired_bootstrap_95_ci': [bootstrap[250], bootstrap[9749]]}
    output['datasets'][dataset] = {'n': len(qrows), 'metrics': summaries, 'rows': qrows}
output['limitations'] = ['Post-hoc sensitivity analysis on reused development questions; intervals are descriptive, not independent confirmation.', 'Every score is lexical, not entailment or clinical accuracy; best single fragment may understate legitimately distributed evidence.', 'No answer generation, ReMe SDK, or semantic expert review.']
out = Path('docs/2026-12-02/pace-fragment-rank-archive-replay.json')
with out.open('x') as f:
    json.dump(output, f, ensure_ascii=False, indent=2)
    f.write('\n')
print(json.dumps({k: v['metrics'] for k, v in output['datasets'].items()}, indent=2))

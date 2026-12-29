"""Offline, non-executable cost and comparability plan for the v7 candidate."""
from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[4]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import hashlib
import json
from pathlib import Path
from typing import Any

from benchmark.pace_research.official_pricing import price_source_payload
from benchmark.pace_research.paired_framework_run import (
    _worst_case_plan,
    build_protocol_specs,
    share_pace_context_for_prompt_diagnostic,
)

REPO = Path(__file__).resolve().parents[4]
RUN = REPO / 'eval/src/benchmark/results/pace_research/paired_framework/20261115-pacev6-atomic-evidence-coverage-gpt41-v3-r1'
DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
OUT = REPO / 'docs/archive/2026-11-15/pace-v7-diagnostic-plan.json'
PROMPT_ABLATION_OUT = REPO / 'docs/archive/2026-11-15/pace-v7-v4-prompt-ablation-plan.json'


def select_development_cases(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pick the first two IDs in each difficulty, without consulting scores or gold."""
    if len({str(case['question_id']) for case in cases}) != len(cases):
        raise ValueError('duplicate question IDs')
    selected = []
    for difficulty in ('L1', 'L2', 'L3', 'L4'):
        group = sorted((case for case in cases if case['difficulty'] == difficulty), key=lambda row: row['question_id'])
        if len(group) < 2:
            raise ValueError(f'not enough {difficulty} cases')
        selected.extend(group[:2])
    return selected


def build_plan(run_dir: Path = RUN, dataset_path: Path = DATASET) -> dict[str, Any]:
    run_dir, dataset_path = Path(run_dir), Path(dataset_path)
    protocol = json.loads((run_dir / 'protocol.json').read_text(encoding='utf-8'))
    dataset_hash = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
    if dataset_hash != protocol['materials']['dataset']['sha256']:
        raise ValueError('dataset fingerprint differs from frozen run')
    cases_path = run_dir / 'cases.jsonl'
    cases = [json.loads(line) for line in cases_path.read_text(encoding='utf-8').splitlines() if line.strip()]
    selected = select_development_cases(cases)
    dataset = {item['question_id']: item for item in json.loads(dataset_path.read_text(encoding='utf-8'))}
    enriched = []
    for case in selected:
        gold = dataset[case['question_id']]
        if case['question'] != gold['question']:
            raise ValueError(f'question mismatch: {case["question_id"]}')
        enriched.append({**case, 'evaluation': {name: gold[name] for name in ('gold_answer', 'must_have_statements', 'safety_flags')}})
    ids = [case['question_id'] for case in selected]
    spec, _ = build_protocol_specs(dataset_sha256=dataset_hash, question_ids=ids,
        generation_model='gpt-4o-mini', judge_model='gpt-5', provider='openai', route='https://linxi.chat/v1',
        pricing=price_source_payload(), generation_prompt_versions={'PACE': 'pace-v7-evidence-detail-fidelity', 'ReMe': 'pace-v2'},
        judge_max_output_tokens=3000)
    requests = _worst_case_plan(enriched, spec)
    return {'artifact': 'pace-v7-development-diagnostic-plan', 'status': 'offline_estimate_not_executable',
            'external_requests': 0, 'selection': 'lexicographically first two question IDs per difficulty, without scores or gold',
            'question_ids': ids, 'question_count': len(ids), 'dataset_sha256': dataset_hash,
            'cases_sha256': hashlib.sha256(cases_path.read_bytes()).hexdigest(),
            'generation_model_both_arms': 'gpt-4o-mini', 'judge_model_both_arms': 'gpt-5',
            'prompts': {'PACE': 'pace-v7-evidence-detail-fidelity', 'ReMe': 'pace-v2'},
            'generation_reuse': False, 'judge_reuse': False,
            'estimate': {key: value for key, value in requests.items() if key != 'requests'},
            'scope_limits': ['All eight cases come from the 50-question development set and may have influenced candidate design.',
                             'This is a small diagnostic and cannot establish generalization or superiority over ReMe.',
                             'PACE-v7 versus ReMe-v2 changes framework and prompt together; it cannot isolate the v7 prompt effect without a matched PACE-v4 arm.',
                             'The existing production runner requires 50 cases; this file does not authorize or launch requests.',
                             'Budget and prior uncertain costs must be reconciled by an executable preflight before any API call.',
                             'Both frameworks must regenerate with the same model; older gpt-4.1-mini outputs are not reusable.']}


def build_prompt_ablation_plan(run_dir: Path = RUN, dataset_path: Path = DATASET, *, excluded_question_ids: set[str] | None = None) -> dict[str, Any]:
    """Preflight a gold-blind v7-v4 prompt contrast on identical PACE evidence."""
    run_dir, dataset_path = Path(run_dir), Path(dataset_path)
    protocol = json.loads((run_dir / 'protocol.json').read_text(encoding='utf-8'))
    dataset_hash = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
    if dataset_hash != protocol['materials']['dataset']['sha256']:
        raise ValueError('dataset fingerprint differs from frozen run')
    cases_path = run_dir / 'cases.jsonl'
    cases = [json.loads(line) for line in cases_path.read_text(encoding='utf-8').splitlines() if line.strip()]
    selected = []
    excluded_question_ids = {str(value) for value in (excluded_question_ids or set())}
    for difficulty in ('L1','L2','L3','L4'):
        group = sorted((row for row in cases if row['difficulty']==difficulty and row['question_id'] not in excluded_question_ids),key=lambda row:row['question_id'])
        if not group: raise ValueError(f'no {difficulty} cases in development set')
        selected.append(group[0])
    shared = share_pace_context_for_prompt_diagnostic(selected)
    dataset={row['question_id']:row for row in json.loads(dataset_path.read_text(encoding='utf-8'))}
    enriched=[]
    for case in shared:
        gold=dataset[case['question_id']]
        if case['question']!=gold['question']: raise ValueError(f'question mismatch: {case["question_id"]}')
        enriched.append({**case,'evaluation':{key:gold[key] for key in ('gold_answer','must_have_statements','safety_flags')}})
    ids=[row['question_id'] for row in enriched]
    spec,_=build_protocol_specs(dataset_sha256=dataset_hash,question_ids=ids,generation_model='gpt-4o-mini',judge_model='gpt-5',provider='openai',route='https://linxi.chat/v1',pricing=price_source_payload(),generation_prompt_versions={'PACE':'pace-v7-evidence-detail-fidelity','ReMe':'pace-v4-evidence-linked-completeness'},judge_max_output_tokens=3000)
    requests=_worst_case_plan(enriched,spec)
    return {'artifact':'pace-v7-v4-shared-context-prompt-ablation-plan','status':'offline_estimate_not_executable','external_requests':0,
        'question_ids':ids,'question_count':len(ids),'selection':'lexicographically first ID within each difficulty; no outcome or gold selection',
        'excluded_question_ids':sorted(excluded_question_ids),
        'generation_model_both_arms':'gpt-4o-mini','judge_model_both_arms':'gpt-5','same_pace_selected_evidence_for_both_arms':True,
        'prompts':{'PACE':'pace-v7-evidence-detail-fidelity','ReMe':'pace-v4-evidence-linked-completeness'},
        'interpretation':'ReMe arm label is reused by the runner; semantically this is PACE-v7 versus PACE-v4 on identical PACE-selected evidence.',
        'generation_reuse':False,'judge_reuse':False,'estimate':{k:v for k,v in requests.items() if k!='requests'},
        'scope_limits':['Four questions are development diagnostics, not an independent test or superiority estimate.',
                        'Only prompt version changes; both arms use identical PACE-selected evidence and the same model/renderer/Judge.',
                        'Budget preflight must include the reconciled prior project exposure and unknown-cost reserves before execution.']}


def main() -> None:
    payload = build_plan()
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    ablation = build_prompt_ablation_plan(excluded_question_ids={
        'PU-L1-001','PU-L1-002','PU-L1-003',
        'PU-L2-017','PU-L2-018','PU-L2-019',
        'PU-L3-024','PU-L3-025','PU-L3-026',
        'PU-L4-001','PU-L4-003',
    })
    PROMPT_ABLATION_OUT.write_text(json.dumps(ablation,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'v7_vs_reme':{'question_ids':payload['question_ids'],'estimate':payload['estimate']},'v7_vs_v4':{'question_ids':ablation['question_ids'],'estimate':ablation['estimate']}}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()

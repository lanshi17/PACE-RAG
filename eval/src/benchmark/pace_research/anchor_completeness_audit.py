"""Offline audit for answer gaps caused by truncating selected anchor fragments."""
from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[4]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path
import argparse, hashlib, json, re
from collections import Counter
from pathlib import Path
from typing import Any
REPO=Path(__file__).resolve().parents[4]
RUN=REPO/'eval/src/benchmark/results/pace_research/paired_framework/20261115-pacev6-atomic-evidence-coverage-gpt41-v3-r1'
DATASET=dataset_path("prenatal-qa-unified62-seed42", root=REPO)
COMPARISON=REPO/'tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v3.json'
POOL=REPO/'tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pool.json'
OUT=RUN/'anchor-completeness-audit.json'
TOK=re.compile(r"[a-z]+(?:[-'][a-z]+)*|\d+(?:\.\d+)?",re.I)
STOP=set('a an and are as at be been being but by can could did do does for from had has have he her hers him his how i if in into is it its may might must no not of on or our should so than that the their them then there these they this those through to under was we were what when where which who will with would you your'.split())
def terms(s): return {x.lower() for x in TOK.findall(str(s)) if x.lower() not in STOP and len(x)>1}
def cov(claim,text):
 t=terms(claim); m=sorted(x for x in t if x in str(text).lower()); return {'ratio':round(len(m)/len(t),4) if t else 1.0,'matched':m,'missing':sorted(t-set(m))}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def run(run_dir=RUN,dataset_path=DATASET,comparison_path=COMPARISON,pool_path=POOL):
 run_dir,dataset_path,comparison_path,pool_path=map(Path,(run_dir,dataset_path,comparison_path,pool_path))
 proto=json.loads((run_dir/'protocol.json').read_text()); paired=json.loads((run_dir/'paired-results.json').read_text());
 if paired.get('status')!='completed': raise ValueError('paired run incomplete')
 cases={x['question_id']:x for x in map(json.loads,(run_dir/'cases.jsonl').read_text().splitlines())}; dataset={x['question_id']:x for x in json.loads(dataset_path.read_text())}
 comp={x['question_id']:x for x in json.loads(comparison_path.read_text())['records']}; pool=json.loads(pool_path.read_text())['anchor_text']; pool={str(k):str(v) for k,v in pool.items()}
 rows=[]; cats=Counter()
 for result in paired['results']:
  qid=result['question_id']; case=cases[qid]; gold=dataset[qid]; cr=comp[qid]; selected=cr['pace_selector']['selected_fragments']
  selected_by_anchor={}
  for item in selected:selected_by_anchor.setdefault(str(item['anchor_id']),[]).append(item)
  assessments={a:{int(x['must_have_index']):x for x in result[a]['judge']['score'].get('claim_assessments',[])} for a in ('PACE','ReMe')}
  for idx,claim in enumerate(gold['must_have_statements'],1):
   if assessments['PACE'][idx]['verdict']=='expressed_supported' or assessments['ReMe'][idx]['verdict']!='expressed_supported':continue
   selected_text='\n'.join(x['text'] for x in selected)
   full_hits=[]
   for aid,items in selected_by_anchor.items():
    full=pool.get(aid,''); sc=cov(claim,'\n'.join(x['text'] for x in items)); fc=cov(claim,full)
    if fc['ratio']>=.75 and fc['ratio']>sc['ratio']:
     full_hits.append({'anchor_id':aid,'selected_ratio':sc['ratio'],'full_anchor_ratio':fc['ratio'],'selected_missing':sc['missing'],'full_missing':fc['missing'],'source_id':items[0]['source_id'],'full_excerpt':full[:500]})
   sc=cov(claim,selected_text)
   if full_hits: category='selected_anchor_truncated_candidate'
   else: category='no_selected_anchor_completion_signal'
   cats[category]+=1
   rows.append({'question_id':qid,'must_have_index':idx,'claim':claim,'pace_verdict':assessments['PACE'][idx]['verdict'],'reme_verdict':assessments['ReMe'][idx]['verdict'],'selected_context_coverage':sc,'full_anchor_completion_candidates':full_hits,'category':category})
 return {'artifact':'pace-anchor-completeness-audit','status':'completed_offline_triage','external_requests':0,'n_gap_facets':len(rows),'category_counts':dict(cats),'source_artifacts':{'run':{'path':str((run_dir/'paired-results.json').relative_to(REPO)),'sha256':sha(run_dir/'paired-results.json')},'comparison':{'path':str(comparison_path.relative_to(REPO)),'sha256':sha(comparison_path)},'pool':{'path':str(pool_path.relative_to(REPO)),'sha256':sha(pool_path)},'dataset':{'path':str(dataset_path.relative_to(REPO)),'sha256':sha(dataset_path)}},'limitations':['Full-anchor lexical coverage is a triage signal, not entailment.','No gold fields enter generation or retrieval.','Longer anchors may exceed the evidence budget and include unrelated claims.'],'items':rows}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',type=Path,default=OUT);a=ap.parse_args();d=run();a.out.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'n_gap_facets':d['n_gap_facets'],'category_counts':d['category_counts']},ensure_ascii=False))
if __name__=='__main__':main()

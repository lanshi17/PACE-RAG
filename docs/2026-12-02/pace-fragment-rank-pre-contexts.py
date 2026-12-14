import importlib,json,hashlib
from dataclasses import replace
from pathlib import Path
from benchmark.common.embeddings import decode_vector
from benchmark.pace_research.frontier_holdout import CASES,CACHE,STORE,VDB
from prenatal_rag.retrieval import Bm25Index,OverlapBridge,VectorIndex
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.service import SearchRequest,search
from reme_pace_adapter.facets import plan_search_facets
plan=Path('docs/2026-12-02/pace-fragment-rank-pre-eval-plan.json'); p=json.loads(plan.read_text())
for f,h in p['inputs_sha256'].items():
 if hashlib.sha256(Path(f).read_bytes()).hexdigest()!=h: raise ValueError(f'plan input changed: {f}')
out=Path('/tmp/pace-fragment-rank-pre-contexts-20261202.json')
if out.exists(): raise FileExistsError(out)
cases=[json.loads(s) for s in CASES.read_text().splitlines() if s.strip()]; cache=json.loads(CACHE.read_text()); facet_ids={r['text']:r['facet_id'] for r in cache['facets']}; vectors={k:decode_vector(v) for k,v in cache['vectors'].items()}; vp=json.loads(VDB.read_text()); projections={str(r['__id__']):str(r.get('content','')) for r in vp['data']}; tp=VDB.parent/'kv_store_text_chunks.json'
if tp.exists(): projections.update({str(k):str(v.get('content','') if isinstance(v,dict) else v) for k,v in json.loads(tp.read_text()).items()})
mod=importlib.import_module('prenatal_rag.service.search'); select=mod.select_joint
with EvidenceStore(STORE,read_only=True) as store:
 common={'store':store,'bm25':Bm25Index.from_store(store),'bridge':OverlapBridge.build(projections,store),'vectors':VectorIndex.from_vdb_json(VDB),'source_roles':lambda _:frozenset({EvidenceRole.GUIDELINE})}; rows=[]
 for case in cases:
  q=case['question']; facets=plan_search_facets(q); vec={s:vectors[facet_ids[s]] for s in facets}; req=SearchRequest(question=q,queries=tuple(facets[1:]),k=16,candidate_limit=16,fragment_threshold_tokens=600,fragment_max_tokens=600)
  mod.select_joint=select
  baseline=search(req,**common,embed_query=lambda query:vec[query])
  def ranked(candidates,**kwargs):
   n=len(candidates);return select([replace(c,relevance=round((n-i)/n,9),retrieval_rank=i+1) for i,c in enumerate(candidates)],**kwargs)
  mod.select_joint=ranked
  candidate=search(req,**common,embed_query=lambda query:vec[query])
  rows.append({'question_id':case['question_id'],'baseline':[x.as_dict() for x in baseline.items],'candidate':[x.as_dict() for x in candidate.items]})
 mod.select_joint=select
payload={'plan_sha256':hashlib.sha256(plan.read_bytes()).hexdigest(),'store_sha256':hashlib.sha256((STORE/'evidence.sqlite3').read_bytes()).hexdigest(),'vdb_sha256':hashlib.sha256(VDB.read_bytes()).hexdigest(),'projection_sha256':hashlib.sha256(tp.read_bytes()).hexdigest() if tp.exists() else None,'rows':rows}
with out.open('x') as f:json.dump(payload,f,ensure_ascii=False);f.write('\n')
print('frozen',len(rows),'sha256',hashlib.sha256(out.read_bytes()).hexdigest())

import importlib,json
from dataclasses import replace
from pathlib import Path
from benchmark.pace_research import service_facet_replay as replay
service=importlib.import_module('prenatal_rag.service.search')
original_search=replay.search
original_select=service.select_joint
cache=Path('benchmark/results/pace_research/facet_embeddings/20261128-v33-planned-facets-r2.json')
def search(request,**kwargs):
 return original_search(replace(request,candidate_limit=16,fragment_threshold_tokens=600,fragment_max_tokens=600),**kwargs)
replay.search=search
base=replay.run(cache_path=cache,out_path=Path('/tmp/pace-fragment-rank-baseline-20261202.json'))
old=json.loads(Path('/tmp/pace-depth16-span-fragment-20261202.json').read_text())
assert all([i['fragment_id'] for i in a['selected_items']]==[i['fragment_id'] for i in b['selected_items']] and a['anchor_ids']==b['anchor_ids'] for a,b in zip(base['rows'],old['rows'],strict=True))
def ranked_select(candidates,**kwargs):
 n=len(candidates)
 return original_select([replace(c,relevance=round((n-i)/n,9),retrieval_rank=i+1) for i,c in enumerate(candidates)],**kwargs)
service.select_joint=ranked_select
candidate=replay.run(cache_path=cache,out_path=Path('/tmp/pace-fragment-rank-candidate-20261202.json'))
print(json.dumps({'baseline_matches_historical':True,'n':len(candidate['rows']),'baseline':base['summary'],'candidate':candidate['summary']}))

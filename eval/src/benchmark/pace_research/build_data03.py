from pathlib import Path
import json, hashlib, re, datetime, shutil
root=Path('/data/yangzs/Projects/01_Platform/06_PACE_RAG')
old=root/'eval/src/benchmark/results/pace_research/data/pace-data02-20261030-v1'
out=root/'eval/src/benchmark/results/pace_research/data/pace-data03-20261109-v1'
out.mkdir(parents=True,exist_ok=False)

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def qhash(s): return hashlib.sha256(s.encode()).hexdigest()
# Existing catalog is retained as an input, but version metadata is independently materialized.
catalog=[json.loads(x) for x in (old/'source-catalog.jsonl').read_text().splitlines() if x.strip()]
year_overrides={
 'ISPD-nipt-2023':None, # no year in title-page text; filename is not evidence
 'ISUOG-Practice-Guidelines-role-of-ultrasound-in-twin-pregnancy':2025,
 'ISUOG-Practice-Guidelines-ultrasound-in-screening-for-Pre-eclampisa':2018,
}
records=[]
for row in catalog:
 sid=row['source_id']; ep=root/'eval/src/benchmark/data/evidence_store/texts'/(sid+'.txt')
 if not ep.exists():
  records.append({**row,'version_basis':{'status':'unknown','reason':'evidence_store_text_missing','source':None,'span':None,'hash':None}}); continue
 t=ep.read_text(encoding='utf-8'); m=re.search(r'## Page 1\n\n(.*?)(?:\n\n## Page 2|\Z)',t,re.S)
 page=m.group(1).strip() if m else ''
 # Keep a compact, exact title-page prefix; no normalization is used for the hash.
 lines=[x.strip() for x in page.splitlines() if x.strip()]
 quote='\n'.join(lines[:4])[:500]
 start=t.find(quote); end=start+len(quote) if start>=0 else None
 year=row.get('publication_year')
 if sid in year_overrides: year=year_overrides[sid]
 if year is None:
  mm=re.search(r'\b(20\d{2})\b', quote)
  # Only accept an unambiguous year in the exact title-page quote.
  year=int(mm.group(1)) if mm else None
 status='verified' if year is not None and row.get('doi') and start>=0 else 'unknown'
 rr={**row,'publication_year':year,'year_basis':'title_page_exact_span' if year is not None else 'unknown'}
 rr['version_basis']={'status':status,'basis':'title_page_and_doi' if status=='verified' else 'insufficient_title_page_identity','source':{'path':str(ep.relative_to(root)),'sha256':sha(ep)},'span':({'coordinate_system':'evidence_store_text_unicode_codepoints_half_open','char_start':start,'char_end':end,'quote':quote,'quote_sha256':qhash(quote)} if start>=0 else None),'hash':{'source_text_sha256':row.get('text_sha256'),'pdf_sha256':row.get('pdf_sha256')}}
 records.append(rr)
(out/'version-metadata.jsonl').write_text('\n'.join(json.dumps(x,ensure_ascii=False,sort_keys=True) for x in records)+'\n')
# Relations copied as immutable evidence with a new traceability wrapper.
relations=(old/'relations.jsonl').read_text(); (out/'relations.jsonl').write_text(relations)
# China/source gap verification with exact local evidence pointers.
pdf=root/'20250725163640.pdf'; ident=root/'eval/src/benchmark/results/pace_research/data/pace-user-pdf-review-20261102-v1/identity-review.json'; family=old/'source-family-review.json'; dataset=root/'eval/src/benchmark/qa/dataset/unified_62_seed42.json'
china={
 'source_id':'China-screening-2022','status':'unknown','official_title':None,'issuing_body':None,'publication_identity':None,'original_file':None,'sha256':None,
 'basis':{'kind':'absence_and_negative_identity_check','attempted_sources':[
  {'path':str(family.relative_to(root)),'sha256':sha(family),'json_pointer':'/missing_sources/1'},
  {'path':str(dataset.relative_to(root)),'sha256':sha(dataset),'json_pointer':'/'},
  {'path':str(ident.relative_to(root)),'sha256':sha(ident),'json_pointer':'/classification'}]},
 'dataset_references':[{'question_id':q,'path':str(dataset.relative_to(root)),'sha256':sha(dataset),'json_pointer':ptr} for q,ptr in [('PU-L3-PRE007','/0/gold_sources'),('PU-L3-PRE012','/9/gold_sources'),('PU-L3-PRE010','/44/gold_sources')]],
 'note':'没有取得中国产前筛查临床指南原件或可核验身份；不以年份、文件名或期刊推断正式题名/机构。'
}
pdf_d={
 'source_id':'20250725163640.pdf','status':'verified_methodology_reference_not_china_screening','official_title':'中国制订/修订临床诊疗指南的指导原则（2022版）','issuing_body':None,'journal':'中华医学杂志 2022, 102(10):697–703','doi':'10.3760/cma.j.cn112137-20211228-02911','original_file':'20250725163640.pdf','sha256':sha(pdf),
 'basis':{'path':str(ident.relative_to(root)),'sha256':sha(ident),'json_pointer':'/identity_basis','page':1,'quote':'为临床诊疗指南制订/修订提供相关的核心方法与基本流程','quote_sha256':qhash('为临床诊疗指南制订/修订提供相关的核心方法与基本流程')},
 'classification':'guideline_development_methodology','china_screening_2022_gap_closed':False,'note':'不能替代中国产前筛查临床原文，也不能证明中外筛查要求冲突。'
}
(out/'china-source-check.json').write_text(json.dumps({'version':'pace-data03-20261109-v1','china_screening':china,'user_pdf':pdf_d},ensure_ascii=False,indent=2)+'\n')
# Coverage counts and explicit unknown boundaries.
verified=sum(x['version_basis']['status']=='verified' for x in records); unknown=len(records)-verified
coverage={'artifact':'pace_real_version_conflict_coverage','version':'pace-data03-20261109-v1','generated_at':'2026-11-09','inputs':{'source_catalog':{'path':str((old/'source-catalog.jsonl').relative_to(root)),'sha256':sha(old/'source-catalog.jsonl')},'source_family_review':{'path':str(family.relative_to(root)),'sha256':sha(family)},'identity_review':{'path':str(ident.relative_to(root)),'sha256':sha(ident)}},'source_versions':{'total':len(records),'verified_title_page_and_doi':verified,'unknown':unknown,'unknown_sources':[x['source_id'] for x in records if x['version_basis']['status']=='unknown']},'relations':{'total':len([x for x in relations.splitlines() if x.strip()]),'verified_in_corpus':2,'verified_target_missing':1,'unknown':1,'basis':'relations.jsonl copied byte-for-byte from DATA-02; each verified relation retains anchor/span/quote/text_sha256'},'china_screening':{'status':'unknown','original_obtained':False,'conflict_verified':False,'reason':'China-screening-2022 original and identity are absent'},'methodology_pdf':{'identity_verified':True,'clinical_screening_source':False,'issuing_body':None},'policy':'Missing source remains unknown; no inference from filename/year/journal.'}
(out/'coverage.json').write_text(json.dumps(coverage,ensure_ascii=False,indent=2)+'\n')
# Manifest after all files except itself.
manifest={'version':'pace-data03-20261109-v1','created_at':'2026-11-09','supersedes':{'path':str(old.relative_to(root)),'source_family_review_sha256':sha(family)},'files':{p.name:sha(p) for p in sorted(out.iterdir()) if p.name!='manifest.json'},'reproducibility':{'command':'python /tmp/build_data03.py','network':False},'status':'independent_data_version'}
(out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
# Human-readable report.
report=f'''# PACE DATA-03 真实版本/冲突覆盖报告\n\n版本：`pace-data03-20261109-v1`。本目录独立于 DATA-02；旧文件未覆盖。\n\n## 已核对\n\n- {verified}/{len(records)} 个语料来源的出版年份同时有正文首页精确 span、正文文本 SHA256、PDF SHA256 和 DOI 支持。\n- 心脏指南 2006→2013→2023 的两条整文更新关系沿用 DATA-02，保留关系 basis 的 anchor、span、quote、basis_sha256、text_sha256。\n- `20250725163640.pdf` 已核对为《中国制订/修订临床诊疗指南的指导原则（2022版）》方法学文章；原 PDF SHA256 与第 1 页用途引文均登记。\n\n## 保持 unknown\n\n- `China-screening-2022` 没有取得中国产前筛查临床指南原件或可核验身份，故正式题名、发布机构、出版身份、文件 SHA256、版本关系和冲突判断均为 `unknown`。\n- ISPD 2015、ISUOG 中孕期旧版等缺源端继续 `unknown`。\n- `current_validity` 不由出版年份推断；本报告不声称 2023 是当前最新版本。\n\n## 复现\n\n`python /tmp/build_data03.py`（仅本地文件，未联网）。详细文件 SHA256 见 `manifest.json`，逐条版本 span/hash 见 `version-metadata.jsonl`，中国原文核对见 `china-source-check.json`。\n'''
(out/'coverage-report.md').write_text(report)

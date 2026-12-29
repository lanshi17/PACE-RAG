"""Offline lexical audit of selected-context coverage for adjudicated gold facets.

This is a triage proxy only: term overlap does not establish entailment.
Gold is read after the frozen run and never enters generation requests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from benchmark.datasets import dataset_path  # noqa: E402
DEFAULT_RUN = REPO / 'eval/src/benchmark/results/pace_research/paired_framework/20261115-pacev6-atomic-evidence-coverage-gpt41-v3-r1'
DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_OUT = DEFAULT_RUN / 'gold-facet-evidence-coverage.json'
DEFAULT_EXPANDED_POOL_COMPARISON = REPO / 'tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/expanded-common-pool-comparison-v2.json'
DEFAULT_EXPANDED_POOL = REPO / 'tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pool.json'
DEFAULT_PACE_STORE = REPO / 'tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store'
STOP = frozenset('a an and are as at be been being but by can could did do does for from had has have he her hers him his how i if in into is it its may might must no not of on or our should so than that the their them then there these they this those through to under was we were what when where which who will with would you your'.split())
TOKEN = re.compile(r"[a-z]+(?:[-'][a-z]+)*|\d+(?:\.\d+)?", re.I)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def content_terms(text: str) -> set[str]:
    return {t.lower().strip("-'") for t in TOKEN.findall(str(text)) if t.lower().strip("-'") not in STOP and len(t.strip("-'").lower()) > 1}


def lexical_coverage(claim: str, evidence_items: list[dict[str, Any]]) -> dict[str, Any]:
    terms = content_terms(claim)
    corpus = '\n'.join(str(item.get('text', '')) for item in evidence_items).lower()
    matched = sorted(term for term in terms if term in corpus)
    missing = sorted(terms - set(matched))
    ratio = len(matched) / len(terms) if terms else 1.0
    return {
        'claim_content_term_count': len(terms),
        'matched_term_count': len(matched),
        'matched_term_ratio': round(ratio, 4),
        'matched_terms': matched,
        'unmatched_terms': missing,
        'selected_fragment_count': len(evidence_items),
        'selected_content_token_count': sum(len(TOKEN.findall(str(item.get('text', '')))) for item in evidence_items),
    }


def coverage_ratio(claim: str, text: str) -> float:
    return float(lexical_coverage(claim, [{'text': text}])['matched_term_ratio'])


def term_match_snippets(claim: str, evidence_items: list[dict[str, Any]], *, limit: int = 3) -> list[dict[str, Any]]:
    """Return source-local passages sharing multiple claim terms for manual review."""
    terms = content_terms(claim)
    candidates = []
    for index, item in enumerate(evidence_items, 1):
        passages = [p.strip() for p in re.split(r'(?<=[.!?])\s+|\n+', str(item.get('text', ''))) if p.strip()]
        for passage in passages:
            words = content_terms(passage)
            matched = sorted(terms & words)
            if not matched:
                continue
            candidates.append({
                'evidence_id': f'E{index}',
                'source_id': item.get('source_id'),
                'candidate_id': item.get('candidate_id', item.get('anchor_id')),
                'fragment_id': item.get('fragment_id'),
                'matched_claim_terms': matched,
                'n_matched_terms': len(matched),
                'passage': passage[:700],
            })
    candidates.sort(key=lambda row: (-row['n_matched_terms'], row['evidence_id'], row['passage']))
    return candidates[:limit]


def candidate_pool_matches(claim: str, candidate_rows: list[dict[str, Any]], anchor_text: dict[str, str],
                           selected_anchor_ids: dict[str, set[str]], *, limit: int = 5) -> list[dict[str, Any]]:
    terms = content_terms(claim)
    scored = []
    for row in candidate_rows:
        aid = str(row['anchor_id'])
        text = anchor_text.get(aid, '')
        matched = sorted(terms & content_terms(text))
        ratio = len(matched) / len(terms) if terms else 1.0
        scored.append({
            'anchor_id': aid,
            'source_id': row.get('source_id'),
            'retrieval_rank': row.get('retrieval_rank'),
            'matched_term_ratio': round(ratio, 4),
            'matched_terms': matched,
            'selected_by_pace': aid in selected_anchor_ids['PACE'],
            'selected_by_reme': aid in selected_anchor_ids['ReMe'],
            'text_excerpt': text[:500],
        })
    scored.sort(key=lambda row: (-row['matched_term_ratio'], row['retrieval_rank'] or 10**9, row['anchor_id']))
    return scored[:limit]


def anchor_fragment_diagnostics(claim: str, fragments: list[dict[str, Any]], full_text: dict[str, str],
                                selected_fragment_ids: set[str], *, limit: int = 5) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for fragment in fragments:
        grouped.setdefault(str(fragment['anchor_id']), []).append(fragment)
    rows = []
    for aid, items in grouped.items():
        full = full_text.get(aid, '')
        per_fragment = []
        for item in items:
            cov = lexical_coverage(claim, [{'text': item['text']}])
            per_fragment.append({
                'fragment_id': str(item['fragment_id']), 'retrieval_rank': item['retrieval_rank'],
                'matched_term_ratio': cov['matched_term_ratio'], 'matched_terms': cov['matched_terms'],
                'selected_by_pace': str(item['fragment_id']) in selected_fragment_ids,
                'text_excerpt': str(item['text'])[:500],
            })
        full_cov = lexical_coverage(claim, [{'text': full}])
        rows.append({
            'anchor_id': aid, 'source_id': items[0]['source_id'], 'retrieval_rank': items[0]['retrieval_rank'],
            'full_anchor_coverage': full_cov['matched_term_ratio'],
            'max_fragment_coverage': max((x['matched_term_ratio'] for x in per_fragment), default=0.0),
            'fragments': per_fragment,
        })
    rows.sort(key=lambda row: (-row['full_anchor_coverage'], row['retrieval_rank'], row['anchor_id']))
    return rows[:limit]


def rebuild_frozen_pace_candidates(question_ids: list[str], dataset: dict[str, dict[str, Any]], *, store_path: Path,
                                   max_fragment_tokens: int) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
    """Rebuild the exact local BM25 top-k and fragmentation used by frozen v6."""
    from benchmark.pace_research.adaptive_fragmentation import fragment_rows
    from prenatal_rag.evidence_store import EvidenceStore
    from prenatal_rag.retrieval.bm25 import Bm25Index
    fragmenter_path = REPO / 'eval/src/benchmark/pace_research/adaptive_fragmentation.py'
    if sha256(fragmenter_path) != '81862f52322937f7855333d4e4513a6f03d52e20a9a7c69ec51f095a978d5ca3':
        raise ValueError('fragmenter differs from frozen retrieval build')
    store = EvidenceStore(Path(store_path), read_only=True)
    try:
        chunks = list(store.iter_chunks())
        by_id = {int(chunk.anchor_id): chunk for chunk in chunks}
        full_text = {str(chunk.anchor_id): str(chunk.text) for chunk in chunks}
        bm25 = Bm25Index.from_store(store)
        pools = {}
        for qid in question_ids:
            question = str(dataset[qid]['question'])
            hits = bm25.search(question, k=16)
            rows = [{'anchor_id': int(hit.chunk_id), 'source_id': str(by_id[int(hit.chunk_id)].source_id),
                     'retrieval_rank': rank, 'text': str(by_id[int(hit.chunk_id)].text)}
                    for rank, hit in enumerate(hits, 1)]
            pools[qid] = fragment_rows(rows, max_tokens=max_fragment_tokens)
        return pools, full_text
    finally:
        store.close()


def bm25_fragment_order(query: str, fragments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Re-rank fragments from already retrieved anchors, retaining non-hit fragments at the tail."""
    from prenatal_rag.retrieval.bm25 import Bm25Index
    if not fragments:
        return []
    index = Bm25Index.build((i, str(row['source_id']), str(row['text'])) for i, row in enumerate(fragments))
    hits = index.search(query, k=len(fragments))
    hit_ids = [int(hit.chunk_id) for hit in hits]
    hit_set=set(hit_ids)
    hit_ids.extend(i for i in range(len(fragments)) if i not in hit_set)
    return [fragments[i] for i in hit_ids]


def select_fragments(question: dict[str, Any], fragments: list[dict[str, Any]],
                     required_roles: list[str], *, rerank_fragments: bool) -> list[dict[str, Any]]:
    """Run the frozen joint selector over original or query-reranked fragments."""
    from prenatal_rag.conditions import classify_text, parse_query_conditions
    from prenatal_rag.evidence.joint_selection import JointCandidate, JointSelectionConfig, select_joint
    from prenatal_rag.evidence.selection import parse_evidence_role
    from benchmark.pace_research.pace_offline import source_roles
    ordered = bm25_fragment_order(str(question['question']), fragments) if rerank_fragments else list(fragments)
    if not ordered:
        return []
    required = frozenset(parse_evidence_role(role) for role in required_roles)
    conditions = parse_query_conditions(str(question['question']))
    n = len(ordered)
    candidates = [JointCandidate(
        id=str(row['fragment_id']), text=str(row['text']), source_id=str(row['source_id']),
        retrieval_rank=rank, relevance=(n-rank+1)/n, roles=source_roles(str(row['source_id'])),
        verdict=classify_text(str(row['text']), conditions), anchor_valid=True,
    ) for rank,row in enumerate(ordered,1)]
    config = JointSelectionConfig(k=16, token_budget=8192, required_roles=required,
                                  comparison_intent=False, source_diversity_weight=.4,
                                  source_penalty=.5, stop_on_nonpositive=False,
                                  include_evidence_level=False)
    selected = select_joint(candidates,k=16,token_budget=8192,required_roles=required,
                            comparison_intent=False,config=config)
    return [{'fragment_id':str(item.candidate.id),'anchor_id':str(item.candidate.id).split(':',1)[0],
             'source_id':str(item.candidate.source_id),'text':str(item.candidate.text)}
            for item in selected.selected]


def classify_retrieval_gap(*, selected_ratio: float, answer_ratio: float, fragment_ratios: list[float],
                           anchor_ratios: list[float], threshold: float = .75) -> str:
    if selected_ratio >= threshold and answer_ratio < threshold:
        return 'selected_evidence_present_answer_omission_candidate'
    if any(value >= threshold for value in fragment_ratios):
        return 'retrieved_fragment_not_selected_by_pace_candidate'
    if any(value >= threshold for value in anchor_ratios):
        return 'retrieved_anchor_fragmentation_loss_candidate'
    return 'bm25_top16_retrieval_gap_candidate'


def build_audit(*, run_dir: Path = DEFAULT_RUN, dataset_path: Path = DEFAULT_DATASET,
                pace_store_path: Path = DEFAULT_PACE_STORE) -> dict[str, Any]:
    run_dir, dataset_path = Path(run_dir), Path(dataset_path)
    protocol_path, cases_path, result_path = (run_dir / n for n in ('protocol.json', 'cases.jsonl', 'paired-results.json'))
    protocol = json.loads(protocol_path.read_text(encoding='utf-8'))
    if sha256(dataset_path) != protocol['materials']['dataset']['sha256']:
        raise ValueError('dataset hash differs from frozen paired protocol')
    result = json.loads(result_path.read_text(encoding='utf-8'))
    if result.get('status') != 'completed' or not result.get('all_answer_judges_scored'):
        raise ValueError('requires a complete frozen paired run')
    comparison_rel = protocol['materials']['comparison']['path']
    comparison_path = REPO / comparison_rel
    if sha256(comparison_path) != protocol['materials']['comparison']['sha256']:
        raise ValueError('retrieval/fragmented comparison differs from the frozen v6 protocol')
    comparison_payload = json.loads(comparison_path.read_text(encoding='utf-8'))
    comparison_rows = {r['question_id']: r for r in comparison_payload.get('records', [])}
    if set(comparison_rows) != set(protocol['materials']['question_ids']):
        raise ValueError('frozen PACE retrieval comparison questions differ from paired run')
    expected_store_sha = comparison_payload.get('materials', {}).get('pace_store_sha256')
    store_db = Path(pace_store_path) / 'evidence.sqlite3'
    if not store_db.is_file() or sha256(store_db) != expected_store_sha:
        raise ValueError('PACE BM25 evidence store differs from the frozen fragmented retrieval run')
    cases = {row['question_id']: row for row in (json.loads(x) for x in cases_path.read_text(encoding='utf-8').splitlines() if x.strip())}
    paired = {row['question_id']: row for row in result['results']}
    dataset = {row['question_id']: row for row in json.loads(dataset_path.read_text(encoding='utf-8'))}
    qids = protocol['materials']['question_ids']
    if set(cases) != set(qids) or set(paired) != set(qids) or set(qids) - set(dataset):
        raise ValueError('question IDs do not match the frozen protocol, answers, and dataset')

    selector_config = comparison_payload.get('selector', {})
    max_fragment_tokens = int(selector_config.get('fragment_max_tokens', 0))
    if max_fragment_tokens <= 0:
        raise ValueError('frozen comparison has no valid fragment size')
    candidate_fragments, full_anchor_text = rebuild_frozen_pace_candidates(
        list(qids), dataset, store_path=Path(pace_store_path), max_fragment_tokens=max_fragment_tokens
    )
    # Confirm the recreated BM25/fragmenter inputs contain every selected item
    # recorded in the frozen generation cases. This guards the lineage between
    # the audit and the actual inference context.
    for qid in qids:
        rebuilt = {(str(item['fragment_id']), str(item['text'])) for item in candidate_fragments[qid]}
        recorded = {(str(item['fragment_id']), str(item['text'])) for item in cases[qid]['systems']['PACE']}
        if not recorded <= rebuilt:
            raise ValueError(f'rebuilt candidate fragments do not contain the frozen PACE context: {qid}')
    rerank_selection = {}
    for qid in qids:
        expected_ids=[str(item['fragment_id']) for item in cases[qid]['systems']['PACE']]
        baseline=select_fragments(dataset[qid],candidate_fragments[qid],comparison_rows[qid]['pace_selector']['required_roles'],rerank_fragments=False)
        if [row['fragment_id'] for row in baseline]!=expected_ids:
            raise ValueError(f'frozen selector could not be reproduced for {qid}')
        reranked=select_fragments(dataset[qid],candidate_fragments[qid],comparison_rows[qid]['pace_selector']['required_roles'],rerank_fragments=True)
        rerank_selection[qid]={'baseline':baseline,'reranked':reranked}

    rows = []
    verdict_transitions: Counter[str] = Counter()
    judge_gap_context_categories: Counter[str] = Counter()
    for qid in qids:
        case, pair, gold = cases[qid], paired[qid], dataset[qid]
        for arm in ('PACE', 'ReMe'):
            if pair[arm]['judge']['status'] != 'scored':
                raise ValueError(f'missing score for {qid}/{arm}')
        p_claims = {int(x['must_have_index']): x for x in pair['PACE']['judge']['score'].get('claim_assessments', [])}
        r_claims = {int(x['must_have_index']): x for x in pair['ReMe']['judge']['score'].get('claim_assessments', [])}
        expected_indices = set(range(1, len(gold['must_have_statements']) + 1))
        if set(p_claims) != expected_indices or set(r_claims) != expected_indices:
            raise ValueError(f'incomplete must-have assessments for {qid}')
        for idx, claim in enumerate(gold['must_have_statements'], 1):
            pc, rc = p_claims[idx], r_claims[idx]
            p_cov = lexical_coverage(claim, case['systems']['PACE'])
            r_cov = lexical_coverage(claim, case['systems']['ReMe'])
            fragments = candidate_fragments[qid]
            fragment_cov = [(item, lexical_coverage(claim, [{'text': str(item['text'])}])) for item in fragments]
            selected_fragment_ids = {str(item['fragment_id']) for item in case['systems']['PACE']}
            unselected_fragment_hits = [
                {'fragment_id': str(item['fragment_id']), 'anchor_id': str(item['anchor_id']),
                 'source_id': item['source_id'], 'retrieval_rank': item['retrieval_rank'],
                 **coverage}
                for item, coverage in fragment_cov
                if str(item['fragment_id']) not in selected_fragment_ids and coverage['matched_term_ratio'] >= .75
            ]
            selected_anchor_ids = {str(item.get('candidate_id', '')) for item in case['systems']['PACE']}
            anchors: dict[str, dict[str, Any]] = {}
            for item in fragments:
                aid = str(item['anchor_id'])
                anchor = anchors.setdefault(aid, {'anchor_id': aid, 'source_id': item['source_id'], 'retrieval_rank': item['retrieval_rank']})
                anchor['text'] = full_anchor_text.get(aid, '')
            anchor_cov = anchor_fragment_diagnostics(claim, fragments, full_anchor_text, selected_fragment_ids)
            p_answer_cov = lexical_coverage(claim, [{'text': pair['PACE']['answer']}])
            r_answer_cov = lexical_coverage(claim, [{'text': pair['ReMe']['answer']}])
            rerank_baseline_cov=lexical_coverage(claim,rerank_selection[qid]['baseline'])
            reranked_cov=lexical_coverage(claim,rerank_selection[qid]['reranked'])
            pv, rv = str(pc['verdict']), str(rc['verdict'])
            verdict_transitions[f'{pv} -> {rv}'] += 1
            p_high, r_high = p_cov['matched_term_ratio'] >= .75, r_cov['matched_term_ratio'] >= .75
            if pv != 'expressed_supported' and rv == 'expressed_supported':
                category = classify_retrieval_gap(
                    selected_ratio=float(p_cov['matched_term_ratio']),
                    answer_ratio=float(p_answer_cov['matched_term_ratio']),
                    fragment_ratios=[float(value['matched_term_ratio']) for _, value in fragment_cov],
                    anchor_ratios=[float(value['full_anchor_coverage']) for value in anchor_cov],
                )
                judge_gap_context_categories[category] += 1
                p_cov['term_match_snippets'] = term_match_snippets(claim, case['systems']['PACE'])
                r_cov['term_match_snippets'] = term_match_snippets(claim, case['systems']['ReMe'])
                p_cov['retrieved_unselected_fragment_matches'] = unselected_fragment_hits
                p_cov['top_retrieved_anchor_matches'] = anchor_cov[:5]
                p_cov['max_retrieved_fragment_coverage'] = max((v['matched_term_ratio'] for _,v in fragment_cov), default=0.0)
                p_cov['bm25_fragment_rerank_candidate']={
                    'baseline_selected_coverage':rerank_baseline_cov['matched_term_ratio'],
                    'reranked_selected_coverage':reranked_cov['matched_term_ratio'],
                    'coverage_delta':round(reranked_cov['matched_term_ratio']-rerank_baseline_cov['matched_term_ratio'],4),
                    'baseline_fragment_ids':[x['fragment_id'] for x in rerank_selection[qid]['baseline']],
                    'reranked_fragment_ids':[x['fragment_id'] for x in rerank_selection[qid]['reranked']],
                    'reranked_matching_snippets':term_match_snippets(claim,rerank_selection[qid]['reranked']),
                }
            else:
                category = None
            rows.append({
                'question_id': qid, 'difficulty': case['difficulty'], 'must_have_index': idx,
                'must_have_statement': claim,
                'judges': {
                    'PACE': {'verdict': pv, 'reason': pc.get('reason', '')},
                    'ReMe': {'verdict': rv, 'reason': rc.get('reason', '')},
                },
                'selected_context_lexical_coverage': {'PACE': p_cov, 'ReMe': r_cov},
                'retrieved_candidate_fragment_count': len(candidate_fragments[qid]),
                'answer_lexical_coverage': {'PACE': p_answer_cov, 'ReMe': r_answer_cov},
                'judge_gap_triage_category': category,
            })
    gaps = [r for r in rows if r['judge_gap_triage_category']]
    return {
        'artifact': 'pace-gold-facet-selected-context-lexical-coverage-audit',
        'status': 'completed_offline_triage_not_entailment_adjudication',
        'external_requests': 0,
        'question_count': len(qids), 'must_have_count': len(rows),
        'selection': 'all gold facets where PACE is not expressed_supported but ReMe is expressed_supported',
        'counterfactual_selector': 'BM25-rerank fragments within the frozen BM25 top-16 anchor pool, then apply the exact frozen joint selector; no new anchors and no model calls',
        'frozen_selector_reproduced_for_all_questions': True,
        'n_selected_judge_gap_facets': len(gaps),
        'judge_gap_context_triage_counts': dict(sorted(judge_gap_context_categories.items())),
        'verdict_transition_counts': dict(sorted(verdict_transitions.items())),
        'threshold': {'high_lexical_coverage': 0.75, 'definition': 'fraction of unique non-stopword claim tokens present as substrings in any selected evidence text'},
        'source_artifacts': {
            'protocol': {'path': str(protocol_path.relative_to(REPO)), 'sha256': sha256(protocol_path)},
            'cases': {'path': str(cases_path.relative_to(REPO)), 'sha256': sha256(cases_path)},
            'paired_results': {'path': str(result_path.relative_to(REPO)), 'sha256': sha256(result_path)},
            'dataset': {'path': str(dataset_path.relative_to(REPO)), 'sha256': sha256(dataset_path)},
            'pace_fragmented_comparison': {'path': str(comparison_path.relative_to(REPO)), 'sha256': sha256(comparison_path)},
            'pace_bm25_store': {'path': str(store_db.relative_to(REPO)), 'sha256': sha256(store_db)},
        },
        'limitations': [
            'Token overlap is not evidence entailment, completeness, or clinical correctness.',
            'Substring matching may overcount inflections and cannot recognize synonyms/paraphrases.',
            'PACE and ReMe may select different context lengths; token coverage is not length-normalized for exposure.',
            'Judge verdicts are model outputs, not expert adjudication.',
            'Gold is used only in this offline audit and must not enter generation or retrieval at inference.',
        ],
        'items': rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, default=DEFAULT_RUN)
    parser.add_argument('--dataset', type=Path, default=DEFAULT_DATASET)
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    payload = build_audit(run_dir=args.run_dir, dataset_path=args.dataset)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: payload[k] for k in ('question_count', 'must_have_count', 'n_selected_judge_gap_facets', 'judge_gap_context_triage_counts')}, ensure_ascii=False))


if __name__ == '__main__':
    main()

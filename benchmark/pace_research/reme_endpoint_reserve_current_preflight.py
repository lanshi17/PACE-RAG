"""Current-source, gold-blind factorial preflight for ReMe endpoint reserves.

The PACE BM25/vector RRF candidate pool and order are fixed.  Only the
facet-reserve protection flags change before every arm passes through the
mandatory local ReMe context optimizer.  Gold is not read by this preflight.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from benchmark.pace_research.frontier_head_reserve_preflight import (
    BASELINE_ARM,
    CASES,
    CACHE,
    EVIDENCE_STORE,
    PROMPT_VERSION,
    TOKEN_BUDGET,
    _arm_row,
    _channel_rankings,
    _input_hashes,
    _load_bound_cache,
    _load_search_resources,
    _run_selection,
    _variant_response,
)
from benchmark.pace_research.incomplete_view_retrieval_experiment import (
    REPO,
    SearchResources,
    _cached_vectors_for_question,
)
from benchmark.pace_research.selector_reserve_ablation import (
    _reserve_candidate_ids,
)
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.service import DEFAULT_CANDIDATE_LIMIT, DEFAULT_REQUIRED_ROLES, SearchRequest, SearchResponse, search
from pace_runtime.facets import plan_search_facets

OUTPUT = REPO / "docs/archive/2026-12-02/pace-reme-endpoint-reserve-current-preflight-v1.json"
ARMS = {
    "baseline": (False, False),
    "head_only": (True, False),
    "tail_only": (False, True),
    "head_and_tail": (True, True),
}


def _endpoint_reserves(
    rankings: list[list[int]], candidate_ids: list[int], existing: set[int], *, heads: bool, tails: bool
) -> set[int]:
    if len(rankings) <= 1:
        return set(existing)
    selected: set[int] = set()
    for ranking in rankings:
        if heads and ranking:
            selected.add(int(ranking[0]))
        if tails and ranking:
            selected.add(int(ranking[-1]))
    missing = selected - set(candidate_ids)
    if missing:
        raise ValueError(f"endpoint candidate missing from frozen pool: {sorted(missing)}")
    return existing | selected


def _freeze_case(case: dict[str, Any], cache: dict[str, Any], resources: SearchResources) -> list[dict[str, Any]]:
    question_id = str(case["question_id"])
    question = str(case["question"])
    queries = plan_search_facets(question)
    vectors = _cached_vectors_for_question(question, queries, cache)
    request = SearchRequest(
        question=question,
        queries=queries[1:],
        k=16,
        candidate_limit=DEFAULT_CANDIDATE_LIMIT,
        token_budget=TOKEN_BUDGET,
        required_roles=DEFAULT_REQUIRED_ROLES,
    )
    common = {
        "store": resources.store,
        "bm25": resources.bm25,
        "bridge": resources.bridge,
        "vectors": resources.vectors,
        "source_roles": lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    }
    baseline_response = search(
        request, **common, embed_query=lambda query: vectors[query]
    )
    rankings = _channel_rankings([dict(step) for step in baseline_response.trace])
    if len(rankings) == 1:
        candidate_ids, baseline_reserves = list(rankings[0]), set()
    else:
        candidate_list, reserve_list = _reserve_candidate_ids(rankings, DEFAULT_CANDIDATE_LIMIT)
        candidate_ids, baseline_reserves = candidate_list, set(reserve_list)
    observed_pool = next(step["candidate_ids"] for step in baseline_response.trace if step.get("stage") == "query_rrf")
    if candidate_ids != [int(value) for value in observed_pool]:
        raise ValueError(f"candidate pool mismatch: {question_id}")
    baseline_selection = _run_selection(question=question, request=request, ranking=candidate_ids, reserve_ids=baseline_reserves, resources=resources)
    baseline_ids = [int(item.candidate.metadata["anchor_id"]) for item in baseline_selection.selected]
    observed_ids = [int(item.anchor_id) for item in baseline_response.items]
    if baseline_ids != observed_ids:
        raise ValueError(f"baseline selector mismatch: {question_id}")
    retrieval_trace = tuple(dict(step) for step in baseline_response.trace if step.get("stage") in {"query_recall", "query_rrf", "channel_skipped"})
    arms: list[dict[str, Any]] = []
    for name, (heads, tails) in ARMS.items():
        protected = _endpoint_reserves(rankings, candidate_ids, baseline_reserves, heads=heads, tails=tails)
        response: SearchResponse
        if name == BASELINE_ARM:
            response = baseline_response
        else:
            response = _variant_response(
                question=question,
                queries=request.all_queries(),
                request=request,
                retrieval_trace=retrieval_trace,
                ranking=candidate_ids,
                reserve_ids=protected,
                resources=resources,
            )
        arms.append(_arm_row(
            question_id=question_id,
            question=question,
            arm=name,
            response=response,
            pre_reme_anchor_ids=[int(item.anchor_id) for item in response.items],
            candidate_ids=candidate_ids,
            reserve_ids=protected,
            baseline_reserve_ids=baseline_reserves,
        ))
    return arms


def run(*, output_path: Path = OUTPUT) -> dict[str, Any]:
    if output_path.exists():
        raise FileExistsError(f"refusing to overwrite {output_path}")
    hashes = _input_hashes()
    cases = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    cache = _load_bound_cache(CACHE, hashes["cases_sha256"])
    if cache.get("gold_read") is not False:
        raise ValueError("facet cache must be gold-blind")
    with EvidenceStore(EVIDENCE_STORE, read_only=True) as store:
        resources = _load_search_resources(store)
        rows = [arm for case in cases for arm in _freeze_case(case, cache, resources)]
    hashes_after = _input_hashes()
    if hashes != hashes_after:
        raise ValueError("input hashes changed during preflight")
    expected = len(cases) * len(ARMS)
    if len(rows) != expected:
        raise ValueError(f"expected {expected} paired rows, got {len(rows)}")
    payload = {
        "artifact": "pace-reme-endpoint-reserve-current-preflight",
        "status": "ready_no_requests",
        "external_requests": 0,
        **hashes,
        "case_path": str(CASES),
        "cache_path": str(CACHE),
        "question_count": len(cases),
        "arm_count": len(rows),
        "route": "PACE BM25+vector RRF -> joint selector -> mandatory ReMeContextOptimizer -> generator",
        "prompt_version": PROMPT_VERSION,
        "design": {
            "arms": {name: {"protect_heads": heads, "protect_tails": tails} for name, (heads, tails) in ARMS.items()},
            "candidate_pool_and_order_fixed": True,
            "only_factor_changed": "facet endpoint reserve protection",
            "gold_isolation": "All four context arms were frozen before any gold labels were read.",
        },
        "rows": rows,
        "limitations": [
            "Context-stage result only; no answer generation, Judge, semantic review, or safety verdict.",
            "This preflight makes no external request and does not authorize production promotion.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))


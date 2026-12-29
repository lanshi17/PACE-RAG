"""Freeze a paired PRE answer preflight with local context selection.

The comparison uses the current PACE facet reserve policy versus additionally
protecting query-head candidates already in the fused pool. Candidate IDs and
retrieval rank stay fixed; the local ReMe+-inspired selector and prompt
rendering run for both arms before any answer model or gold labels are read.
This historical preflight does not invoke the ReMe SDK.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from benchmark.pace_research.incomplete_view_retrieval_experiment import (
    REPO,
    SearchResources,
    _cached_vectors_for_question,
    _load_bound_cache,
    _load_search_resources,
    _require_identical_hashes,
)
from benchmark.pace_research.paired_framework_run import (
    render_context,
    render_generation_messages,
)
from benchmark.pace_research.selector_reserve_ablation import (
    K,
    _channel_rankings,
    _reserve_candidate_ids,
)
from prenatal_rag.evidence.joint_selection import (
    JointSelectionConfig,
    count_text_tokens,
    select_joint,
)
from prenatal_rag.evidence.pace_package import build_package_from_selection
from prenatal_rag.evidence.coverage_balance import term_jaccard_similarity
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import (
    DEFAULT_CANDIDATE_LIMIT,
    DEFAULT_REQUIRED_ROLES,
    SearchRequest,
    SearchResponse,
    search,
)
from prenatal_rag.service.candidates import build_joint_candidates
from prenatal_rag.service.search import _coverage
from pace_runtime.context import ReMeContextOptimizer
from pace_runtime.facets import plan_search_facets

CASES = REPO / "eval/src/benchmark/results/pace_research/holdout/pre_cases.jsonl"
CACHE = REPO / "eval/src/benchmark/results/pace_research/holdout/pre_facet_embeddings.json"
EVIDENCE_STORE = (
    REPO
    / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store"
)
OUTPUT = REPO / "docs/archive/2026-11-30/pace-head-reserve-reme-answer-preflight-v1.json"
PROMPT_VERSION = "pace-v34-hypothetical-procedure-response"
TOKEN_BUDGET = 8192
BASELINE_ARM = "baseline"
VARIANT_ARM = "head_only"


def _sha256(value: bytes | Path) -> str:
    data = value.read_bytes() if isinstance(value, Path) else value
    return hashlib.sha256(data).hexdigest()


def _canonical_sha(value: Any) -> str:
    data = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _validate_rendered_bindings(
    contexts: list[Mapping[str, Any]],
    bindings: list[Mapping[str, Any]],
    user_prompt: str,
) -> None:
    """Reject frozen evidence that cannot map each rendered label to its anchor."""
    if len(contexts) != len(bindings):
        raise ValueError("rendered evidence and binding counts differ")
    rendered = render_context(contexts, version="common-evidence-v1")
    if f"证据片段：\n{rendered}" not in user_prompt:
        raise ValueError("frozen prompt does not contain the expected rendered evidence")
    for index, (context, binding) in enumerate(zip(contexts, bindings, strict=True), 1):
        digest = hashlib.sha256(str(context["text"]).encode("utf-8")).hexdigest()
        if (
            context.get("label") != f"E{index}"
            or binding.get("label") != f"E{index}"
            or context.get("pace_index") != binding.get("pace_index")
            or context.get("anchor_id") != binding.get("anchor_id")
            or context.get("source_id") != binding.get("source_id")
            or context.get("text_sha256") != digest
            or binding.get("text_sha256") != digest
        ):
            raise ValueError(f"rendered evidence binding mismatch: E{index}")


def _input_hashes() -> dict[str, str]:
    return {
        "preflight_code_sha256": _sha256(Path(__file__)),
        "cases_sha256": _sha256(CASES),
        "facet_cache_sha256": _sha256(CACHE),
        "retrieval_experiment_code_sha256": _sha256(
            REPO / "eval/src/benchmark/pace_research/incomplete_view_retrieval_experiment.py"
        ),
        "selector_reconstruction_code_sha256": _sha256(
            REPO / "eval/src/benchmark/pace_research/selector_reserve_ablation.py"
        ),
        "service_search_sha256": _sha256(REPO / "src/prenatal_rag/service/search.py"),
        "candidate_builder_sha256": _sha256(
            REPO / "src/prenatal_rag/service/candidates.py"
        ),
        "selector_sha256": _sha256(REPO / "src/prenatal_rag/evidence/joint_selection.py"),
        "evidence_package_sha256": _sha256(
            REPO / "src/prenatal_rag/evidence/pace_package.py"
        ),
        "reme_context_sha256": _sha256(REPO / "src/pace_runtime/context.py"),
        "reme_facets_sha256": _sha256(REPO / "src/pace_runtime/facets.py"),
        "reme_prompt_sha256": _sha256(REPO / "src/pace_runtime/prompt.py"),
        "answer_prompt_renderer_sha256": _sha256(
            REPO / "eval/src/benchmark/pace_research/paired_framework_run.py"
        ),
        "answer_runner_sha256": _sha256(
            REPO / "eval/src/benchmark/pace_research/frontier_answer_runner.py"
        ),
        "answer_judge_sha256": _sha256(
            REPO / "eval/src/benchmark/pace_research/frontier_answer_judge.py"
        ),
        "evidence_store_sha256": _sha256(EVIDENCE_STORE / "evidence.sqlite3"),
        "vector_projection_sha256": _sha256(
            REPO
            / "eval/src/benchmark/data/light_rag_pace_b0_20260914/rag_storage/light_rag_pace_b0_20260914/vdb_chunks.json"
        ),
    }


def _head_reserve_ids(
    rankings: list[list[int]], candidate_ids: list[int], existing_reserves: set[int]
) -> set[int]:
    """Add surviving query-head candidates while preserving one-query behavior."""
    if len(rankings) <= 1:
        return set(existing_reserves)
    heads = {ranking[0] for ranking in rankings if ranking}
    missing = heads - set(candidate_ids)
    if missing:
        raise ValueError(f"query-head candidates missing from frozen pool: {sorted(missing)}")
    return existing_reserves | heads


def _run_selection(
    *,
    question: str,
    request: SearchRequest,
    ranking: list[int],
    reserve_ids: set[int],
    resources: SearchResources,
) -> Any:
    store = resources.store
    chunks = tuple(store.iter_chunks())
    conditions = {anchor_id: store.conditions_for(anchor_id) for anchor_id in ranking}
    candidates = build_joint_candidates(
        chunks=chunks,
        ranking=ranking,
        conditions=request.conditions,
        conditions_by_anchor=conditions,
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
        facet_reserve_ids=frozenset(reserve_ids),
    )
    config = JointSelectionConfig(
        k=request.k,
        token_budget=request.token_budget,
        required_roles=request.required_roles,
        comparison_intent=request.comparison_intent,
        include_evidence_level=False,
    )
    return select_joint(
        candidates,
        k=request.k,
        token_budget=request.token_budget,
        required_roles=request.required_roles,
        comparison_intent=request.comparison_intent,
        comparison=request.comparison,
        count_tokens=count_text_tokens,
        config=config,
        similarity=(
            term_jaccard_similarity if config.similarity_penalty > 0 else None
        ),
    )


def _variant_response(
    *,
    question: str,
    queries: tuple[str, ...],
    request: SearchRequest,
    retrieval_trace: tuple[dict[str, Any], ...],
    ranking: list[int],
    reserve_ids: set[int],
    resources: SearchResources,
) -> SearchResponse:
    selection = _run_selection(
        question=question,
        request=request,
        ranking=ranking,
        reserve_ids=reserve_ids,
        resources=resources,
    )
    package = build_package_from_selection(
        question=question,
        selection=selection,
        token_budget=request.token_budget,
        count_tokens=count_text_tokens,
    )
    rankings_by_query = {
        step["query"]: {str(anchor_id) for anchor_id in step["fused_candidate_ids"]}
        for step in retrieval_trace
        if step.get("stage") == "query_recall"
    }
    if set(rankings_by_query) != set(queries):
        raise ValueError("query recall attribution missing from frozen retrieval trace")
    facet_evidence_indices = {
        query: [item.index for item in package.items if str(item.anchor_id) in rankings_by_query[query]]
        for query in queries
    }
    coverage = _coverage(
        queries=queries,
        facet_evidence_indices=facet_evidence_indices,
        missing_roles=tuple(sorted(role.value for role in selection.missing_roles)),
        incomplete_reasons=selection.incomplete_reasons,
        comparison_missing=tuple(
            f"{group}/{side}" for group, side in selection.comparison.missing
        ),
    )
    return SearchResponse(
        question=question,
        items=package.items,
        coverage=coverage,
        budget={**package.budget, "required_roles": sorted(role.value for role in request.required_roles)},
        trace=tuple([
            *retrieval_trace,
            {
                "stage": "facet_evidence_attribution",
                "basis": "per_query_bm25_vector_rrf_candidates",
                "definition": "selected evidence item was ranked for this query facet",
                "facet_evidence_indices": facet_evidence_indices,
            },
            *package.trace,
        ]),
        fingerprint=package.evidence_block_sha256,
        evidence_block=package.evidence_block,
    )


def _arm_row(
    *,
    question_id: str,
    question: str,
    arm: str,
    response: SearchResponse,
    pre_reme_anchor_ids: list[int],
    candidate_ids: list[int],
    reserve_ids: set[int],
    baseline_reserve_ids: set[int],
) -> dict[str, Any]:
    optimized = ReMeContextOptimizer().optimize_response(response)
    contexts: list[Mapping[str, Any]] = [
        {
            "index": rendered_index,
            "label": f"E{rendered_index}",
            "pace_index": item.index,
            "anchor_id": int(item.anchor_id),
            "source_id": item.source_id,
            "line": item.line,
            "text": item.text,
            "text_sha256": item.text_sha256,
        }
        for rendered_index, item in enumerate(optimized.items, 1)
    ]
    system, user = render_generation_messages(
        question, contexts, prompt_version=PROMPT_VERSION
    )
    bindings = [
        {
            "label": f"E{rendered_index}",
            "pace_index": item.index,
            "anchor_id": int(item.anchor_id),
            "source_id": item.source_id,
            "bucket": item.bucket,
            "applicability": item.applicability,
            "roles": list(item.roles),
            "text_sha256": item.text_sha256,
        }
        for rendered_index, item in enumerate(optimized.items, 1)
    ]
    _validate_rendered_bindings(contexts, bindings, user)
    reme_tokens = count_text_tokens(
        render_context(contexts, version="common-evidence-v1")
    )
    if reme_tokens > TOKEN_BUDGET:
        raise ValueError(f"ReMe context exceeded token budget for {question_id}/{arm}")
    request_id = f"{question_id}::{arm}"
    return {
        "question_id": request_id,
        "case_id": question_id,
        "arm": arm,
        "question": question,
        "candidate_ids": candidate_ids,
        "baseline_reserve_ids": sorted(baseline_reserve_ids),
        "protected_reserve_ids": sorted(reserve_ids),
        "newly_protected_ids": sorted(reserve_ids - baseline_reserve_ids),
        "pace_selected_anchor_ids": pre_reme_anchor_ids,
        "reme_context_anchor_ids": [int(item.anchor_id) for item in optimized.items],
        "context_optimizer": "ReMeContextOptimizer",
        "prompt_version": PROMPT_VERSION,
        "reme_context_tokens": reme_tokens,
        "evidence_bindings": bindings,
        "selection_budget": dict(response.budget),
        "reme_trace": {
            "input_anchor_ids": pre_reme_anchor_ids,
            "output_anchor_ids": [int(item.anchor_id) for item in optimized.items],
        },
        "contexts": contexts,
        "context_sha256": _canonical_sha(contexts),
        "system_prompt_sha256": _canonical_sha(system),
        "user_prompt_sha256": _canonical_sha(user),
        "messages_sha256": _canonical_sha({"system": system, "user": user}),
        "system_prompt": system,
        "user_prompt": user,
    }


def _freeze_case(
    case: dict[str, Any], cache: dict[str, Any], resources: SearchResources
) -> list[dict[str, Any]]:
    question_id = str(case["question_id"])
    question = str(case["question"])
    queries = plan_search_facets(question)
    vectors = _cached_vectors_for_question(question, queries, cache)
    if any(len(vector) != resources.vectors.dimensions for vector in vectors.values()):
        raise ValueError(f"cached vector dimension mismatch for {question_id}")
    request = SearchRequest(
        question=question,
        queries=queries[1:],
        k=K,
        candidate_limit=DEFAULT_CANDIDATE_LIMIT,
        token_budget=TOKEN_BUDGET,
        required_roles=DEFAULT_REQUIRED_ROLES,
    )
    baseline_response = search(
        request,
        store=resources.store,
        bm25=resources.bm25,
        bridge=resources.bridge,
        vectors=resources.vectors,
        embed_query=lambda query: vectors[query],
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
        include_evidence_level=False,
    )
    rankings = _channel_rankings([dict(step) for step in baseline_response.trace])
    if len(rankings) == 1:
        candidate_ids, baseline_reserves = list(rankings[0]), set()
    else:
        candidate_ids_list, reserve_list = _reserve_candidate_ids(
            rankings, DEFAULT_CANDIDATE_LIMIT
        )
        candidate_ids, baseline_reserves = candidate_ids_list, set(reserve_list)
    observed_pool = next(
        step["candidate_ids"]
        for step in baseline_response.trace
        if step.get("stage") == "query_rrf"
    )
    if candidate_ids != [int(anchor_id) for anchor_id in observed_pool]:
        raise ValueError(f"reconstructed PACE candidate pool mismatch: {question_id}")

    baseline_selection = _run_selection(
        question=question,
        request=request,
        ranking=candidate_ids,
        reserve_ids=baseline_reserves,
        resources=resources,
    )
    baseline_ids = [
        int(item.candidate.metadata["anchor_id"])
        for item in baseline_selection.selected
    ]
    observed_baseline_ids = [int(item.anchor_id) for item in baseline_response.items]
    if baseline_ids != observed_baseline_ids:
        raise ValueError(f"baseline selector replay mismatch: {question_id}")

    protected_ids = _head_reserve_ids(rankings, candidate_ids, baseline_reserves)
    variant_response = _variant_response(
        question=question,
        queries=request.all_queries(),
        request=request,
        retrieval_trace=tuple(
            dict(step)
            for step in baseline_response.trace
            if step.get("stage") in {"query_recall", "query_rrf", "channel_skipped"}
        ),
        ranking=candidate_ids,
        reserve_ids=protected_ids,
        resources=resources,
    )
    arms = [
        _arm_row(
            question_id=question_id,
            question=question,
            arm=BASELINE_ARM,
            response=baseline_response,
            pre_reme_anchor_ids=observed_baseline_ids,
            candidate_ids=candidate_ids,
            reserve_ids=baseline_reserves,
            baseline_reserve_ids=baseline_reserves,
        ),
        _arm_row(
            question_id=question_id,
            question=question,
            arm=VARIANT_ARM,
            response=variant_response,
            pre_reme_anchor_ids=[
                int(item.anchor_id) for item in variant_response.items
            ],
            candidate_ids=candidate_ids,
            reserve_ids=protected_ids,
            baseline_reserve_ids=baseline_reserves,
        ),
    ]
    return arms


def run(*, output_path: Path = OUTPUT) -> dict[str, Any]:
    if output_path.exists():
        raise FileExistsError(f"refusing to overwrite {output_path}")
    input_hashes = _input_hashes()
    case_rows = [
        json.loads(line)
        for line in CASES.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    cache = _load_bound_cache(CACHE, input_hashes["cases_sha256"])
    if cache.get("gold_read") is not False:
        raise ValueError("facet embedding cache must be gold-blind")
    resources: SearchResources
    with EvidenceStore(EVIDENCE_STORE, read_only=True) as store:
        resources = _load_search_resources(store)
        rows = [
            arm
            for case in case_rows
            for arm in _freeze_case(case, cache, resources)
        ]
    _require_identical_hashes(input_hashes, _input_hashes())
    if len(rows) != 2 * len(case_rows):
        raise ValueError("paired preflight must produce exactly two arms per case")
    payload = {
        "artifact": "pace-head-reserve-reme-answer-preflight",
        "status": "ready_no_requests",
        "external_requests": 0,
        **input_hashes,
        "case_path": str(CASES),
        "cache_path": str(CACHE),
        "question_count": len(rows),
        "case_count": len(case_rows),
        "arm_count": len(rows),
        "route": "PACE BM25+vector RRF -> joint selector -> mandatory ReMeContextOptimizer -> generator",
        "prompt_version": PROMPT_VERSION,
        "comparison": {
            "baseline": "current PACE query-head/query-tail reserves",
            "head_only": "current reserves plus query-head candidates already in the fused pool",
            "candidate_pool_and_rank_fixed": True,
            "generation_prompt_source": "benchmark.pace_research.paired_framework_run.render_generation_messages",
        },
        "gold_isolation": "This preflight reads only the frozen question cases, gold-blind cached vectors, evidence store and retrieval code. It does not read evaluation labels or call a model/judge.",
        "prior_holdout_use": "The PRE questions were previously evaluated under other retrieval/prompt policies; this paired head-reserve result is exploratory, not an untouched holdout confirmation.",
        "rows": rows,
        "limitations": [
            "Context-stage result only; answer generation and independent answer/safety judging are not included.",
            "The PRE question set has prior answer-level and selector use under different policies.",
            "ReMeContextOptimizer is deterministic and model-free in this runtime; this preflight makes no external requests.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))

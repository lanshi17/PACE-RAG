"""Compare question-only and planned-facet retrieval on frozen development cases."""

from __future__ import annotations

import argparse
import binascii
import hashlib
import json
import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from benchmark.common.embeddings import decode_vector
from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from benchmark.pace_research.rrf_context_candidate import (
    DEFAULT_DATASET,
    DEFAULT_STORE,
    DEFAULT_VDB,
)
from benchmark.report.bm25_vector_rrf_ablation import _paired_bootstrap
from prenatal_rag.evidence.metadata import MetadataError, MetadataIndex, load_metadata
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import Bm25Index, OverlapBridge, VectorIndex
from prenatal_rag.retrieval.rrf import RANKING_K
from prenatal_rag.service import SearchRequest, search
from pace_runtime.facets import plan_search_facets

REPO = Path(__file__).resolve().parents[4]
DEFAULT_CASES = (
    REPO
    / "eval/src/benchmark/results/pace_research/paired_framework/20261127-v32-obligation-rrf8-preflight-r2/cases.jsonl"
)
DEFAULT_CACHE = (
    REPO
    / "eval/src/benchmark/results/pace_research/facet_embeddings/20261127-v33-planned-facets.json"
)
DEFAULT_METADATA = (
    REPO
    / "eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata"
)
DEFAULT_OUT = REPO / "docs/archive/2026-11-30/pace-incomplete-view-retrieval-replay-v1.json"
CHANNEL_K = 8
RESULT_K = 16
RRF_K = RANKING_K
LIMITATIONS = [
    "The 50 cases are public development questions; metrics are retrieval proxies, not semantic answer quality or safety.",
    "The specific fetal-position cardiac-view case exists only in the unreviewed PRE holdout and was not used to tune this replay.",
    "No answer generation, Judge, or expert review was performed.",
]


@dataclass(frozen=True)
class SearchResources:
    store: EvidenceStore
    bm25: Bm25Index
    bridge: OverlapBridge
    vectors: VectorIndex


@dataclass(frozen=True)
class ReplayOutput:
    rows: list[dict[str, Any]]
    cases_sha256: str
    cache_sha256: str
    dataset_sha256: str
    planner_sha256: str
    experiment_sha256: str
    metadata_sha256: dict[str, str]
    metadata_version: str | None
    evidence_store_sha256: str
    vector_projection_sha256: str
    embedding_model: str
    embedding_dimensions: int


def _parse_cases(payload: str) -> list[dict[str, str]]:
    case_records = [json.loads(line) for line in payload.splitlines() if line.strip()]
    if not case_records or any(not isinstance(case, dict) for case in case_records):
        raise ValueError("frozen cases must contain JSON objects")
    if any(not case.get("question_id") or not case.get("question") for case in case_records):
        raise ValueError("frozen cases must contain question_id and question")
    question_ids = [str(case["question_id"]) for case in case_records]
    if len(question_ids) != len(set(question_ids)):
        raise ValueError("frozen case question_id values must be unique")
    return [
        {"question_id": str(case["question_id"]), "question": str(case["question"])}
        for case in case_records
    ]


def _read_cases(path: Path) -> list[dict[str, str]]:
    return _parse_cases(path.read_text(encoding="utf-8"))


def _decode_cached_query(
    question: str, query: str, cache: dict[str, Any]
) -> list[float]:
    facet_ids = {
        str(facet["text"]): str(facet["facet_id"]) for facet in cache["facets"]
    }
    facet_id = facet_ids.get(query)
    encoded = cache["vectors"].get(facet_id) if facet_id else None
    if encoded is None:
        raise ValueError(f"missing cached vector for {question[:80]}: {query[:120]}")
    decoded = decode_vector(encoded)
    if len(decoded) != int(cache["dimensions"]):
        raise ValueError(f"cached query vector has an invalid dimension: {query[:120]}")
    return decoded


def _cached_vectors_for_question(
    question: str, queries: tuple[str, ...], cache: dict[str, Any]
) -> dict[str, list[float]]:
    return {query: _decode_cached_query(question, query, cache) for query in queries}


def _require_matching_question(
    question_id: str, retrieval_question: str, gold_question: str
) -> None:
    if retrieval_question != gold_question:
        raise ValueError(
            f"question mismatch for {question_id}; retrieval and gold are not paired"
        )


def _load_projection_texts() -> dict[str, str]:
    projection = json.loads(DEFAULT_VDB.read_text(encoding="utf-8"))["data"]
    texts = {
        str(chunk_record["__id__"]): str(chunk_record.get("content", ""))
        for chunk_record in projection
    }
    text_path = DEFAULT_VDB.parent / "kv_store_text_chunks.json"
    if text_path.exists():
        cached_texts = json.loads(text_path.read_text(encoding="utf-8"))
        texts.update(
            {
                str(key): str(
                    cached_chunk.get("content", "")
                    if isinstance(cached_chunk, dict)
                    else cached_chunk
                )
                for key, cached_chunk in cached_texts.items()
            }
        )
    return texts


def _load_search_resources(store: EvidenceStore) -> SearchResources:
    vectors = VectorIndex.from_vdb_json(DEFAULT_VDB)
    bm25 = Bm25Index.from_store(store)
    bridge = OverlapBridge.build(_load_projection_texts(), store)
    return SearchResources(store=store, bm25=bm25, bridge=bridge, vectors=vectors)


def _serialize_search_response(response: Any) -> dict[str, Any]:
    return {
        "anchor_ids": [int(candidate.anchor_id) for candidate in response.items],
        "trace": [dict(step) for step in response.trace],
    }


def _search_arm(
    question: str,
    queries: tuple[str, ...],
    vectors_by_query: dict[str, list[float]],
    resources: SearchResources,
    *,
    metadata: MetadataIndex | None = None,
) -> dict[str, Any]:
    request = SearchRequest(
        question=question, queries=queries, k=RESULT_K, candidate_limit=CHANNEL_K
    )
    response = search(
        request,
        store=resources.store,
        bm25=resources.bm25,
        bridge=resources.bridge,
        vectors=resources.vectors,
        embed_query=lambda query: vectors_by_query[query],
        metadata=metadata,
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    )
    return _serialize_search_response(response)


def _freeze_case(
    case: dict[str, str],
    vectors_by_question: dict[str, dict[str, list[float]]],
    resources: SearchResources,
    *,
    metadata: MetadataIndex | None = None,
) -> dict[str, Any]:
    question = case["question"]
    queries = plan_search_facets(question)
    query_vectors = vectors_by_question[case["question_id"]]
    question_only = _search_arm(
        question, (), {question: query_vectors[question]}, resources,
        metadata=metadata,
    )
    planned_facets = _search_arm(
        question, queries[1:], query_vectors, resources, metadata=metadata
    )
    return {
        **case,
        "planned_queries": list(queries),
        "question_only": question_only,
        "planned_facets": planned_facets,
    }


def _freeze_arms(
    cases: list[dict[str, str]],
    vectors_by_question: dict[str, dict[str, list[float]]],
    store: EvidenceStore,
    *,
    metadata: MetadataIndex | None = None,
) -> list[dict[str, Any]]:
    resources = _load_search_resources(store)
    if any(
        len(vector) != resources.vectors.dimensions
        for query_vectors in vectors_by_question.values()
        for vector in query_vectors.values()
    ):
        raise ValueError("cached query vectors do not match the vector index dimension")
    return [
        _freeze_case(case, vectors_by_question, resources, metadata=metadata)
        for case in cases
    ]


def _claim_overlap(claims: list[str], evidence: list[dict[str, str]]) -> float | None:
    scores = [
        float(lexical_coverage(claim, evidence)["matched_term_ratio"])
        for claim in claims
    ]
    return round(statistics.fmean(scores), 4) if scores else None


def _source_recall(
    gold_sources: set[str], evidence: list[dict[str, str]]
) -> float | None:
    if not gold_sources:
        return None
    selected = {evidence_item["source_id"] for evidence_item in evidence}
    return round(len(gold_sources & selected) / len(gold_sources), 4)


def _gold_claims(gold_record: dict[str, Any]) -> list[str]:
    return [
        str(claim)
        for claim in gold_record.get("must_have_statements", [])
        if str(claim).strip()
    ]


def _gold_sources(gold_record: dict[str, Any]) -> set[str]:
    return {
        str(source_record.get("guide") or source_record.get("source_id") or "")
        for source_record in gold_record.get("gold_sources", [])
        if isinstance(source_record, dict)
    } - {""}


def _selected_tokens(trace: list[dict[str, Any]]) -> int:
    return max(
        (int(step["used_tokens"]) for step in trace if "used_tokens" in step), default=0
    )


def _score_arm(
    frozen_arm: dict[str, Any],
    *,
    gold_record: dict[str, Any],
    chunks_by_anchor: dict[int, dict[str, str]],
) -> dict[str, Any]:
    anchor_ids = [int(anchor_id) for anchor_id in frozen_arm["anchor_ids"]]
    evidence = [chunks_by_anchor[anchor_id] for anchor_id in anchor_ids]
    trace = frozen_arm["trace"]
    return {
        "anchor_ids": anchor_ids,
        "macro_claim_overlap": _claim_overlap(_gold_claims(gold_record), evidence),
        "gold_source_recall": _source_recall(_gold_sources(gold_record), evidence),
        "selected_anchor_count": len(anchor_ids),
        "selected_tokens": _selected_tokens(trace),
        "trace": trace,
    }


def _load_gold(dataset_path: Path) -> dict[str, dict[str, Any]]:
    return {
        str(question_record["question_id"]): question_record
        for question_record in json.loads(dataset_path.read_text(encoding="utf-8"))
    }


def _load_chunks(store: EvidenceStore) -> dict[int, dict[str, str]]:
    return {
        int(evidence_chunk.anchor_id): {
            "source_id": str(evidence_chunk.source_id),
            "text": str(evidence_chunk.text),
        }
        for evidence_chunk in store.iter_chunks()
    }


def _score_case(
    case: dict[str, Any],
    gold_by_id: dict[str, dict[str, Any]],
    chunks_by_anchor: dict[int, dict[str, str]],
) -> dict[str, Any]:
    gold_record = gold_by_id[case["question_id"]]
    _require_matching_question(
        case["question_id"], case["question"], str(gold_record["question"])
    )
    question_only, planned_facets = _score_case_arms(
        case, gold_record, chunks_by_anchor
    )
    return {
        "question_id": case["question_id"],
        "question": case["question"],
        "planned_queries": case["planned_queries"],
        "question_only": question_only,
        "planned_facets": planned_facets,
    }


def _score_case_arms(
    case: dict[str, Any],
    gold_record: dict[str, Any],
    chunks_by_anchor: dict[int, dict[str, str]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    question_only = _score_arm(
        case["question_only"],
        gold_record=gold_record,
        chunks_by_anchor=chunks_by_anchor,
    )
    planned_facets = _score_arm(
        case["planned_facets"],
        gold_record=gold_record,
        chunks_by_anchor=chunks_by_anchor,
    )
    return question_only, planned_facets


def _score_frozen_cases(
    frozen: list[dict[str, Any]], dataset_path: Path, store: EvidenceStore
) -> list[dict[str, Any]]:
    gold_by_id = _load_gold(dataset_path)
    chunks_by_anchor = _load_chunks(store)
    return [_score_case(case, gold_by_id, chunks_by_anchor) for case in frozen]


def _metric_values(
    case_results: list[dict[str, Any]], arm: str, metric: str
) -> list[float]:
    return [
        float(case_result[arm][metric])
        for case_result in case_results
        if case_result[arm][metric] is not None
    ]


def _metric_summary(rows: list[dict[str, Any]], metric: str) -> dict[str, Any]:
    baseline = _metric_values(rows, "question_only", metric)
    planned = _metric_values(rows, "planned_facets", metric)
    deltas = [right - left for left, right in zip(baseline, planned, strict=True)]
    return {
        "question_only_mean": round(statistics.fmean(baseline), 4)
        if baseline
        else None,
        "planned_facets_mean": round(statistics.fmean(planned), 4) if planned else None,
        "mean_paired_delta": round(statistics.fmean(deltas), 4) if deltas else None,
        "improved": sum(delta > 1e-12 for delta in deltas),
        "unchanged": sum(abs(delta) <= 1e-12 for delta in deltas),
        "regressed": sum(delta < -1e-12 for delta in deltas),
        "paired_bootstrap": _paired_bootstrap(planned, baseline),
    }


def _mean_selection(case_results: list[dict[str, Any]], arm: str, metric: str) -> float:
    return round(
        statistics.fmean(case_result[arm][metric] for case_result in case_results), 3
    )


def _build_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "questions": len(rows),
        "macro_claim_overlap": _metric_summary(rows, "macro_claim_overlap"),
        "gold_source_recall": _metric_summary(rows, "gold_source_recall"),
        "mean_selected_anchor_count": {
            arm: _mean_selection(rows, arm, "selected_anchor_count")
            for arm in ("question_only", "planned_facets")
        },
        "mean_selected_tokens": {
            arm: _mean_selection(rows, arm, "selected_tokens")
            for arm in ("question_only", "planned_facets")
        },
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


_METADATA_FILES = (
    "schema.json",
    "anchor-metadata.jsonl",
    "relations.jsonl",
    "comparison-config.json",
)


def _metadata_hashes(metadata_path: Path | None) -> dict[str, str]:
    if metadata_path is None:
        return {}
    hashes: dict[str, str] = {}
    for name in _METADATA_FILES:
        path = metadata_path / name
        if not path.is_file():
            raise FileNotFoundError(f"metadata sidecar is missing {name}: {metadata_path}")
        hashes[f"metadata_{name.replace('.', '_')}_sha256"] = _sha256(path)
    return hashes


def _capture_input_hashes(
    cases_path: Path,
    cache_path: Path,
    dataset_path: Path,
    metadata_path: Path | None = None,
) -> dict[str, str]:
    return {
        "cases_sha256": _sha256(cases_path),
        "facet_cache_sha256": _sha256(cache_path),
        "dataset_sha256": _sha256(dataset_path),
        "planner_code_sha256": _sha256(REPO / "src/pace_runtime/facets.py"),
        "experiment_code_sha256": _sha256(REPO / "eval/src/benchmark/pace_research/incomplete_view_retrieval_experiment.py"),
        "evidence_store_sha256": _sha256(DEFAULT_STORE / "evidence.sqlite3"),
        "vector_projection_sha256": _sha256(DEFAULT_VDB),
        **_metadata_hashes(metadata_path),
    }


def _capture_preflight_hashes(
    cases_path: Path,
    cache_path: Path,
    metadata_path: Path | None = None,
) -> dict[str, str]:
    """Fingerprint retrieval inputs without opening the Gold dataset."""
    return {
        "cases_sha256": _sha256(cases_path),
        "facet_cache_sha256": _sha256(cache_path),
        "planner_code_sha256": _sha256(REPO / "src/pace_runtime/facets.py"),
        "experiment_code_sha256": _sha256(REPO / "eval/src/benchmark/pace_research/incomplete_view_retrieval_experiment.py"),
        "evidence_store_sha256": _sha256(DEFAULT_STORE / "evidence.sqlite3"),
        "vector_projection_sha256": _sha256(DEFAULT_VDB),
        **_metadata_hashes(metadata_path),
    }


def _require_identical_hashes(
    frozen_hashes: dict[str, str], current_hashes: dict[str, str]
) -> None:
    if frozen_hashes != current_hashes:
        raise RuntimeError("experiment inputs changed during replay")


def _query_case_index(
    cases: list[dict[str, str]],
) -> dict[str, set[str]]:
    query_cases: dict[str, set[str]] = {}
    for case in cases:
        for query in plan_search_facets(case["question"]):
            query_cases.setdefault(query, set()).add(case["question_id"])
    return query_cases


def _validate_cache_for_queries(
    cache: dict[str, Any], cases: list[dict[str, str]]
) -> tuple[list[dict[str, Any]], list[dict[str, str]], list[str]]:
    """Validate every current planned query against a frozen, gold-blind cache."""
    errors: list[str] = []
    if cache.get("status") != "completed":
        errors.append("cache status must be completed")
    if cache.get("gold_read") is not False:
        errors.append("cache must remain gold-blind (gold_read=false)")
    if not isinstance(cache.get("model"), str) or not cache["model"].strip():
        errors.append("cache model must be a non-empty string")
    if not isinstance(cache.get("cases_sha256"), str) or not cache["cases_sha256"]:
        errors.append("cache is missing cases_sha256")
    dimensions = cache.get("dimensions")
    if type(dimensions) is not int or dimensions <= 0:
        errors.append("cache dimensions must be a positive integer")

    facets = cache.get("facets")
    vectors = cache.get("vectors")
    if not isinstance(facets, list):
        errors.append("cache facets must be a list")
        facets = []
    if not isinstance(vectors, dict):
        errors.append("cache vectors must be an object")
        vectors = {}

    query_to_id: dict[str, str] = {}
    seen_ids: set[str] = set()
    for ordinal, facet in enumerate(facets):
        if not isinstance(facet, dict):
            errors.append(f"cache facet at position {ordinal} must be an object")
            continue
        text_value = facet.get("text")
        facet_id = facet.get("facet_id")
        if not isinstance(text_value, str) or not text_value:
            errors.append(f"cache facet at position {ordinal} has invalid text")
            continue
        if not isinstance(facet_id, str) or not facet_id:
            errors.append(f"cache facet {text_value[:80]!r} has invalid facet_id")
            continue
        if text_value in query_to_id:
            errors.append(f"cache contains duplicate query text: {text_value[:120]}")
            continue
        if facet_id in seen_ids:
            errors.append(f"cache contains duplicate facet_id: {facet_id}")
            continue
        query_to_id[text_value] = facet_id
        seen_ids.add(facet_id)

    query_cases = _query_case_index(cases)
    missing: list[dict[str, Any]] = []
    invalid_vectors: list[dict[str, str]] = []
    for query, question_ids in sorted(query_cases.items()):
        facet_id = query_to_id.get(query)
        if facet_id is None:
            missing.append(
                {
                    "text": query,
                    "question_ids": sorted(question_ids),
                    "reason": "missing_facet_record",
                }
            )
            continue
        encoded = vectors.get(facet_id)
        if encoded is None:
            missing.append(
                {
                    "text": query,
                    "question_ids": sorted(question_ids),
                    "reason": "missing_vector",
                }
            )
            continue
        try:
            decoded = decode_vector(encoded)
        except (TypeError, ValueError, KeyError, binascii.Error) as exc:
            invalid_vectors.append(
                {"text": query, "error": f"invalid encoded vector: {exc}"}
            )
            continue
        if type(dimensions) is int and len(decoded) != dimensions:
            invalid_vectors.append(
                {
                    "text": query,
                    "error": f"dimension mismatch: expected {dimensions}, got {len(decoded)}",
                }
            )
        elif not all(math.isfinite(value) for value in decoded):
            invalid_vectors.append(
                {"text": query, "error": "vector contains a non-finite value"}
            )

    return missing, invalid_vectors, errors


def preflight(
    *,
    cases_path: Path = DEFAULT_CASES,
    cache_path: Path = DEFAULT_CACHE,
    dataset_path: Path = DEFAULT_DATASET,
    metadata_path: Path | None = None,
) -> dict[str, Any]:
    """Check replay inputs and cache coverage without opening Gold or searching."""
    report: dict[str, Any] = {
        "artifact": "pace-incomplete-view-replay-preflight",
        "status": "blocked_invalid_inputs",
        "external_requests": 0,
        "replay_started": False,
        "missing_queries": [],
        "invalid_vectors": [],
        "errors": [],
    }
    try:
        cases_bytes = cases_path.read_bytes()
        cases = _parse_cases(cases_bytes.decode("utf-8"))
        hashes = _capture_preflight_hashes(cases_path, cache_path, metadata_path)
        report["input_sha256"] = hashes
        report["dataset_available"] = dataset_path.is_file()
        if not report["dataset_available"]:
            report["errors"].append("Gold dataset file is unavailable")
        if hashlib.sha256(cases_bytes).hexdigest() != hashes["cases_sha256"]:
            raise RuntimeError("experiment cases changed while preflight was loading")
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        report["errors"] = [f"cannot read/fingerprint replay input: {exc}"]
        return report

    try:
        cache_bytes = cache_path.read_bytes()
        cache = json.loads(cache_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        report["errors"] = [f"cannot read cache JSON: {exc}"]
        return report
    if hashlib.sha256(cache_bytes).hexdigest() != hashes["facet_cache_sha256"]:
        report["errors"].append("facet cache changed while preflight was loading")
    if not isinstance(cache, dict):
        report["errors"] = ["facet cache root must be an object"]
        return report

    if cache.get("cases_sha256") != hashes["cases_sha256"]:
        report["errors"].append("cache is not bound to the current frozen cases")
    missing, invalid, cache_errors = _validate_cache_for_queries(cache, cases)
    report["missing_queries"] = missing
    report["invalid_vectors"] = invalid
    report["errors"].extend(cache_errors)
    if metadata_path is not None:
        try:
            with EvidenceStore(DEFAULT_STORE, read_only=True) as store:
                metadata = load_metadata(metadata_path, store=store)
            report["selection_metadata"] = {
                "enabled": True,
                "version": metadata.version,
                "file_sha256": _metadata_hashes(metadata_path),
            }
        except (MetadataError, OSError, ValueError) as exc:
            report["errors"].append(f"metadata sidecar validation failed: {exc}")
    else:
        report["selection_metadata"] = {"enabled": False}
    report["summary"] = {
        "case_count": len(cases),
        "unique_query_count": len(_query_case_index(cases)),
        "cache_query_count": len(
            {
                facet.get("text")
                for facet in cache.get("facets", [])
                if isinstance(facet, dict) and isinstance(facet.get("text"), str)
            }
        ),
        "missing_query_count": len(missing),
        "invalid_vector_count": len(report["invalid_vectors"]),
    }
    try:
        current_hashes = _capture_preflight_hashes(
            cases_path, cache_path, metadata_path
        )
        if current_hashes != hashes:
            report["errors"].append("experiment inputs changed during preflight")
    except OSError as exc:
        report["errors"].append(str(exc))
    if report["errors"] or report["invalid_vectors"]:
        report["status"] = "blocked_invalid_cache"
    elif missing:
        report["status"] = "blocked_missing_cached_query_vector"
    else:
        report["status"] = "ready_for_local_replay"
    return report


def _load_bound_cache(path: Path, cases_sha: str) -> dict[str, Any]:
    cache = json.loads(path.read_text(encoding="utf-8"))
    if (
        cache.get("status") != "completed"
        or cache.get("cases_sha256") != cases_sha
        or cache.get("gold_read") is not False
    ):
        raise ValueError(
            "facet cache must be completed, gold-blind, and bound to the frozen cases"
        )
    return cache


def _vectors_by_question(
    cases: list[dict[str, str]], cache: dict[str, Any]
) -> dict[str, dict[str, list[float]]]:
    return {
        case["question_id"]: _cached_vectors_for_question(
            case["question"], plan_search_facets(case["question"]), cache
        )
        for case in cases
    }


def _input_hashes(replay: ReplayOutput) -> dict[str, str]:
    return {
        "cases_sha256": replay.cases_sha256,
        "facet_cache_sha256": replay.cache_sha256,
        "dataset_sha256": replay.dataset_sha256,
        "planner_code_sha256": replay.planner_sha256,
        "experiment_code_sha256": replay.experiment_sha256,
        "evidence_store_sha256": replay.evidence_store_sha256,
        "vector_projection_sha256": replay.vector_projection_sha256,
        **replay.metadata_sha256,
    }


def _retrieval_metadata() -> dict[str, Any]:
    return {
        "channels": ["bm25", "vector"],
        "fusion_policy": "bm25_vector_rrf+query_level_rrf",
        "rrf_k": RRF_K,
        "candidate_k_per_channel": CHANNEL_K,
        "result_k": RESULT_K,
    }


def _build_payload(replay: ReplayOutput) -> dict[str, Any]:
    return {
        "artifact": "pace-incomplete-view-retrieval-replay",
        "status": "completed_no_requests",
        "external_requests": 0,
        **_input_hashes(replay),
        "query_embedding": {
            "model": replay.embedding_model,
            "dimensions": replay.embedding_dimensions,
        },
        "retrieval": _retrieval_metadata(),
        "selection_metadata": {
            "enabled": replay.metadata_version is not None,
            "version": replay.metadata_version,
        },
        "gold_isolation": "Both retrieval arms for all cases were frozen before gold metrics were read.",
        "summary": _build_summary(replay.rows),
        "rows": replay.rows,
        "limitations": LIMITATIONS,
    }


def _make_replay_output(
    rows: list[dict[str, Any]],
    cache: dict[str, Any],
    input_hashes: dict[str, str],
    metadata_version: str | None,
) -> ReplayOutput:
    return ReplayOutput(
        rows=rows,
        cases_sha256=input_hashes["cases_sha256"],
        cache_sha256=input_hashes["facet_cache_sha256"],
        dataset_sha256=input_hashes["dataset_sha256"],
        planner_sha256=input_hashes["planner_code_sha256"],
        experiment_sha256=input_hashes["experiment_code_sha256"],
        metadata_sha256={
            key: value for key, value in input_hashes.items()
            if key.startswith("metadata_") and key.endswith("_sha256")
        },
        metadata_version=metadata_version,
        evidence_store_sha256=input_hashes["evidence_store_sha256"],
        vector_projection_sha256=input_hashes["vector_projection_sha256"],
        embedding_model=str(cache["model"]),
        embedding_dimensions=int(cache["dimensions"]),
    )


def _replay_and_score(
    cases: list[dict[str, str]],
    vectors_by_id: dict[str, dict[str, list[float]]],
    dataset_path: Path,
    metadata_path: Path | None = None,
) -> tuple[list[dict[str, Any]], str | None]:
    with EvidenceStore(DEFAULT_STORE, read_only=True) as store:
        metadata = (
            load_metadata(metadata_path, store=store)
            if metadata_path is not None
            else None
        )
        frozen = _freeze_arms(
            cases, vectors_by_id, store, metadata=metadata
        )
        scored = _score_frozen_cases(frozen, dataset_path, store)
        return scored, metadata.version if metadata is not None else None


def _write_payload(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def run(
    *,
    cases_path: Path = DEFAULT_CASES,
    cache_path: Path = DEFAULT_CACHE,
    out_path: Path = DEFAULT_OUT,
    dataset_path: Path = DEFAULT_DATASET,
    metadata_path: Path | None = None,
) -> dict[str, Any]:
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    cases = _read_cases(cases_path)
    input_hashes = _capture_input_hashes(
        cases_path, cache_path, dataset_path, metadata_path
    )
    cache = _load_bound_cache(cache_path, input_hashes["cases_sha256"])
    vectors_by_id = _vectors_by_question(cases, cache)
    scored, metadata_version = _replay_and_score(
        cases, vectors_by_id, dataset_path, metadata_path
    )
    _require_identical_hashes(
        input_hashes,
        _capture_input_hashes(cases_path, cache_path, dataset_path, metadata_path),
    )
    payload = _build_payload(
        _make_replay_output(scored, cache, input_hashes, metadata_version)
    )
    _write_payload(out_path, payload)
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--metadata", type=Path, default=DEFAULT_METADATA)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--preflight",
        action="store_true",
        help="validate current planned-query cache coverage without retrieval or Gold reads",
    )
    parser.add_argument(
        "--preflight-out",
        type=Path,
        help="write the preflight JSON report to this path",
    )
    args = parser.parse_args(argv)
    if args.preflight:
        payload = preflight(
            cases_path=args.cases,
            cache_path=args.cache,
            dataset_path=args.dataset,
            metadata_path=args.metadata,
        )
        if args.preflight_out is not None:
            if args.preflight_out.exists():
                raise FileExistsError(f"refusing to overwrite {args.preflight_out}")
            _write_payload(args.preflight_out, payload)
        print(json.dumps(payload, ensure_ascii=False))
        return 0 if payload["status"] == "ready_for_local_replay" else 2
    payload = run(
        cases_path=args.cases,
        cache_path=args.cache,
        dataset_path=args.dataset,
        metadata_path=args.metadata,
        out_path=args.out,
    )
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

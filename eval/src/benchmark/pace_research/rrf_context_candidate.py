"""Build an offline PACE context candidate from fixed BM25 + vector RRF.

Retrieval and selection are gold-blind. Gold fields are read only after every
PACE context has been frozen, for post-hoc source and lexical-coverage metrics.
The builder uses the pinned local query-vector cache and makes no network calls.
"""

# The script adds the repository root to sys.path when executed by file path.
# ruff: noqa: E402

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import statistics
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Hashable, TypeVar, cast

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from benchmark.datasets import dataset_path  # noqa: E402

from benchmark.common import load_query_vectors
from benchmark.pace_research.adaptive_fragmentation import fragment_rows
from benchmark.pace_research.evidence_budget import EVIDENCE_TOKEN_BUDGET, evidence_cost
from benchmark.pace_research.gold_facet_evidence_coverage import (
    content_terms,
    lexical_coverage,
    select_fragments,
)
from benchmark.report.bm25_vector_rrf_ablation import _paired_bootstrap
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import (
    Bm25Index,
    EmbeddingChannel,
    OverlapBridge,
    VectorIndex,
    bm25_vector_rrf,
)

DEFAULT_COMPARISON = REPO / "docs/archive/2026-11-25/v28-formal-specialized-comparison2.json"
DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_RESULTS = REPO / "eval/src/benchmark/results/light_rag/pace-b0-evaluation-20260914.json"
DEFAULT_STORE = (
    REPO
    / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store"
)
DEFAULT_VDB = (
    REPO
    / "eval/src/benchmark/data/light_rag_pace_b0_20260914/rag_storage/light_rag_pace_b0_20260914/vdb_chunks.json"
)
DEFAULT_QUERY_VECTORS = (
    REPO / "eval/src/benchmark/results/corpus-condition-20260915/query_embeddings.json"
)
DEFAULT_OUT = (
    REPO
    / "eval/src/benchmark/results/pace_research/context_candidates/20261125-bm25-vector-rrf-context-v1.json"
)
RETRIEVAL_K = 32
RRF_K = 60
FRAGMENT_MAX_TOKENS = 900
BOOTSTRAP_SEED = 20_261_125
_RankedItem = TypeVar("_RankedItem", bound=Hashable)


def fuse_anchor_rankings(
    bm25_ranking: Sequence[_RankedItem] | None,
    vector_ranking: Sequence[_RankedItem] | None,
    *,
    k: int = 32,
    rrf_k: int = 60,
) -> list[_RankedItem]:
    """Fuse required BM25 and vector rankings, refusing unavailable channels."""
    if bm25_ranking is None or vector_ranking is None:
        raise ValueError("both BM25 and vector rankings are required")
    if not isinstance(k, int) or k <= 0:
        raise ValueError(f"retrieval limit must be positive, got {k}")
    if not isinstance(rrf_k, int) or rrf_k <= 0:
        raise ValueError(f"RRF constant must be positive, got {rrf_k}")
    return cast(
        list[_RankedItem],
        bm25_vector_rrf(
            bm25_ranking,
            vector_ranking,
            k=k,
            rrf_k=rrf_k,
        ),
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _mean(rows: Sequence[dict[str, float]], key: str) -> float:
    return round(statistics.fmean(float(row[key]) for row in rows), 4) if rows else 0.0


def _retrieval_metrics(
    ranking: Sequence[int],
    *,
    anchor_source: dict[int, str],
    anchor_text: dict[int, str],
    gold_sources: set[str],
    facets: Sequence[str],
) -> dict[str, float]:
    sources = {anchor_source[anchor] for anchor in ranking if anchor in anchor_source}
    evidence_terms = content_terms(
        "\n".join(anchor_text[anchor] for anchor in ranking if anchor in anchor_text)
    )
    facet_scores = []
    for facet in facets:
        terms = content_terms(facet)
        if terms:
            facet_scores.append(len(terms & evidence_terms) / len(terms))
    return {
        "recall_at_k": len(sources & gold_sources) / len(gold_sources)
        if gold_sources
        else 0.0,
        "source_precision_at_k": len(sources & gold_sources) / len(sources)
        if sources
        else 0.0,
        "gold_facet_term_recall": statistics.fmean(facet_scores)
        if facet_scores
        else 0.0,
        "retrieved_count": float(len(ranking)),
    }


def _gold_metrics(
    record: dict,
    gold_row: dict,
) -> dict:
    selected = list(record["pace_selector"]["selected_fragments"])
    selected_sources = {str(item["source_id"]) for item in selected}
    gold_sources = {
        str(source.get("guide") or source.get("source_id") or "")
        for source in gold_row.get("gold_sources", [])
        if isinstance(source, dict)
    }
    gold_sources.discard("")
    overlaps = [
        float(lexical_coverage(str(claim), selected)["matched_term_ratio"])
        for claim in gold_row.get("must_have_statements", [])
        if str(claim).strip()
    ]
    used_tokens = sum(
        evidence_cost(item["text"], item["source_id"]) for item in selected
    )
    return {
        "gold_source_ids": sorted(gold_sources),
        "gold_matched_source_ids": sorted(gold_sources & selected_sources),
        "gold_any": bool(gold_sources & selected_sources),
        "gold_recall": len(gold_sources & selected_sources) / len(gold_sources)
        if gold_sources
        else None,
        "claim_lexical_overlap": overlaps,
        "claims_overlap_ge_0_4": sum(value >= 0.4 for value in overlaps),
        "n_claims": len(overlaps),
        "n_selected": len(selected),
        "used_tokens": used_tokens,
        "within_budget": used_tokens <= EVIDENCE_TOKEN_BUDGET,
        "selected_anchor_ids": [int(item["anchor_id"]) for item in selected],
    }


def build_candidate(
    *,
    comparison_path: Path = DEFAULT_COMPARISON,
    dataset_path: Path = DEFAULT_DATASET,
    results_path: Path = DEFAULT_RESULTS,
    store_path: Path = DEFAULT_STORE,
    vdb_path: Path = DEFAULT_VDB,
    query_vectors_path: Path = DEFAULT_QUERY_VECTORS,
    retrieval_k: int = RETRIEVAL_K,
    out_path: Path | None = DEFAULT_OUT,
) -> dict:
    """Build a new RRF context snapshot without external requests."""
    comparison_path, dataset_path, results_path = map(
        Path, (comparison_path, dataset_path, results_path)
    )
    store_path, vdb_path, query_vectors_path = map(
        Path, (store_path, vdb_path, query_vectors_path)
    )
    if not isinstance(retrieval_k, int) or retrieval_k <= 0:
        raise ValueError(f"retrieval_k must be positive, got {retrieval_k}")
    if out_path is not None:
        out_path = Path(out_path)
        if out_path.exists():
            raise FileExistsError(
                f"refusing to overwrite context candidate: {out_path}"
            )

    comparison = json.loads(comparison_path.read_text(encoding="utf-8"))
    dataset_payload = json.loads(dataset_path.read_text(encoding="utf-8"))
    result_rows = json.loads(results_path.read_text(encoding="utf-8"))["results"]
    base_records = {
        str(row["question_id"]): row for row in comparison.get("records", [])
    }
    gold_rows = {str(row["question_id"]): row for row in dataset_payload}
    query_rows = {str(row["question_id"]): row for row in result_rows}
    ordered_ids = [str(row["question_id"]) for row in comparison.get("records", [])]
    if (
        not ordered_ids
        or set(ordered_ids) != set(query_rows)
        or not set(ordered_ids).issubset(gold_rows)
    ):
        raise ValueError(
            "comparison, query results, and gold dataset must share the frozen question IDs"
        )
    for question_id in ordered_ids:
        question = str(query_rows[question_id]["question"])
        if question != str(gold_rows[question_id]["question"]):
            raise ValueError(
                f"question text differs across frozen inputs: {question_id}"
            )
        if not base_records[question_id].get("pace_selector", {}).get("required_roles"):
            raise ValueError(f"frozen role rules are missing for {question_id}")

    queries = [(qid, str(query_rows[qid]["question"])) for qid in ordered_ids]
    vectors_payload = json.loads(query_vectors_path.read_text(encoding="utf-8"))
    dimensions = int(vectors_payload["dimensions"])
    query_vectors = load_query_vectors(
        query_vectors_path, queries, dimensions, refresh=False
    )
    if set(query_vectors) != set(ordered_ids):
        raise ValueError("query embedding cache does not contain every frozen question")

    output = copy.deepcopy(comparison)
    output_records = {str(row["question_id"]): row for row in output["records"]}
    reme_before = {
        qid: copy.deepcopy(base_records[qid]["systems"]["ReMe_expanded_ordered_pack"])
        for qid in ordered_ids
    }
    selection_audit: dict[str, dict] = {}
    retrieval_by_question: dict[str, dict[str, dict[str, float]]] = {}
    baseline_context_overlap: list[float] = []
    candidate_context_overlap: list[float] = []

    store = EvidenceStore(store_path, read_only=True)
    try:
        chunks = tuple(store.iter_chunks())
        chunks_by_id = {int(chunk.anchor_id): chunk for chunk in chunks}
        anchor_source = {int(chunk.anchor_id): str(chunk.source_id) for chunk in chunks}
        anchor_text = {int(chunk.anchor_id): str(chunk.text) for chunk in chunks}
        bm25 = Bm25Index.from_store(store)
        vector_index = VectorIndex.from_vdb_json(vdb_path)
        projection_texts = {
            str(record["__id__"]): str(record.get("content", ""))
            for record in json.loads(vdb_path.read_text(encoding="utf-8")).get(
                "data", []
            )
        }
        projection_text_path = vdb_path.parent / "kv_store_text_chunks.json"
        if projection_text_path.exists():
            projection_payload = json.loads(
                projection_text_path.read_text(encoding="utf-8")
            )
            projection_texts.update(
                {
                    str(key): str(
                        value.get("content", "") if isinstance(value, dict) else value
                    )
                    for key, value in projection_payload.items()
                }
            )
        bridge = OverlapBridge.build(projection_texts, store)
        vector_channel = EmbeddingChannel(vector_index, bridge)
        mapped_anchor_count = sum(
            bool(bridge.anchor_to_chunks(anchor_id)) for anchor_id in anchor_source
        )

        # This loop is gold-blind: it only reads question text, frozen role
        # rules, channel rankings, and evidence-store text.
        for question_id in ordered_ids:
            question = str(query_rows[question_id]["question"])
            bm25_ranking = [
                int(hit.chunk_id) for hit in bm25.search(question, k=retrieval_k)
            ]
            vector_ranking = [
                int(anchor_id)
                for anchor_id in vector_channel.rank(
                    query_vectors[question_id], k=retrieval_k
                )
            ]
            fused_ranking = [
                int(anchor_id)
                for anchor_id in fuse_anchor_rankings(
                    bm25_ranking,
                    vector_ranking,
                    k=retrieval_k,
                    rrf_k=RRF_K,
                )
            ]
            missing_anchors = [
                anchor for anchor in fused_ranking if anchor not in chunks_by_id
            ]
            if missing_anchors:
                raise ValueError(
                    f"RRF returned anchors absent from the evidence store: {question_id}/{missing_anchors}"
                )

            anchor_rows = [
                {
                    "anchor_id": anchor_id,
                    "source_id": anchor_source[anchor_id],
                    "retrieval_rank": rank,
                    "text": anchor_text[anchor_id],
                }
                for rank, anchor_id in enumerate(fused_ranking, 1)
            ]
            fragments = fragment_rows(anchor_rows, max_tokens=FRAGMENT_MAX_TOKENS)
            roles = list(base_records[question_id]["pace_selector"]["required_roles"])
            selected = select_fragments(
                {"question": question},
                fragments,
                roles,
                rerank_fragments=False,
            )
            used_tokens = sum(
                evidence_cost(item["text"], item["source_id"]) for item in selected
            )
            if used_tokens > EVIDENCE_TOKEN_BUDGET:
                raise ValueError(
                    f"selected RRF context exceeds budget for {question_id}: {used_tokens}"
                )

            record = output_records[question_id]
            selector = record["pace_selector"]
            selector["selected_fragments"] = selected
            selector["n_selected"] = len(selected)
            selector["selector_tokens"] = used_tokens
            selector["retrieval"] = {
                "channels": ["bm25", "vector"],
                "fusion_policy": "bm25_vector_rrf",
                "rrf_k": RRF_K,
                "candidate_k_per_channel": retrieval_k,
                "bm25_anchor_ids": bm25_ranking,
                "vector_anchor_ids": vector_ranking,
                "rrf_anchor_ids": fused_ranking,
                "vector_mapped_anchor_count": mapped_anchor_count,
            }
            selection_audit[question_id] = {
                "bm25_count": len(bm25_ranking),
                "vector_count": len(vector_ranking),
                "rrf_count": len(fused_ranking),
                "fragment_count": len(fragments),
                "selected_fragment_ids": [
                    str(item["fragment_id"]) for item in selected
                ],
                "selected_anchor_ids": [int(item["anchor_id"]) for item in selected],
                "selector_tokens": used_tokens,
                "within_budget": True,
            }

            retrieval_by_question[question_id] = {"bm25": {}, "vector": {}, "rrf": {}}

    finally:
        store.close()

    # Gold is first consumed here, after every RRF context has been frozen.
    per_question_gold: dict[str, dict] = {}
    retrieval_metrics: dict[str, list[dict[str, float]]] = {
        "bm25": [],
        "vector": [],
        "rrf": [],
    }
    for question_id in ordered_ids:
        record = output_records[question_id]
        gold_row = gold_rows[question_id]
        facets = [
            str(value)
            for value in gold_row.get("must_have_statements", [])
            if str(value).strip()
        ]
        gold_sources = {
            str(source.get("guide") or source.get("source_id") or "")
            for source in gold_row.get("gold_sources", [])
            if isinstance(source, dict)
        }
        gold_sources.discard("")
        retrieval = record["pace_selector"]["retrieval"]
        for arm, key in (
            ("bm25", "bm25_anchor_ids"),
            ("vector", "vector_anchor_ids"),
            ("rrf", "rrf_anchor_ids"),
        ):
            retrieval_metrics[arm].append(
                _retrieval_metrics(
                    retrieval[key],
                    anchor_source=anchor_source,
                    anchor_text=anchor_text,
                    gold_sources=gold_sources,
                    facets=facets,
                )
            )
        metrics = _gold_metrics(record, gold_row)
        record["systems"]["PACE_fragmented_expanded_BM25_Vector_RRF"] = metrics
        per_question_gold[question_id] = metrics
        previous_metrics = base_records[question_id]["systems"][
            "PACE_fragmented_expanded_BM25"
        ]
        baseline_values = previous_metrics.get("claim_lexical_overlap", [])
        baseline_context_overlap.append(
            statistics.fmean(float(value) for value in baseline_values)
            if baseline_values
            else 0.0
        )
        candidate_values = metrics["claim_lexical_overlap"]
        candidate_context_overlap.append(
            statistics.fmean(float(value) for value in candidate_values)
            if candidate_values
            else 0.0
        )
        if record["systems"]["ReMe_expanded_ordered_pack"] != reme_before[question_id]:
            raise ValueError(
                f"RRF context builder modified the ReMe comparison context: {question_id}"
            )

    if any(
        not bool(metrics["within_budget"]) for metrics in per_question_gold.values()
    ):
        raise ValueError(
            "at least one selected context exceeded the evidence token budget"
        )

    retrieval_summary: dict[str, Any] = {
        arm: {
            metric: _mean(rows, metric)
            for metric in (
                "recall_at_k",
                "source_precision_at_k",
                "gold_facet_term_recall",
            )
        }
        for arm, rows in retrieval_metrics.items()
    }
    retrieval_summary["paired_vs_best_single"] = {}
    for metric in ("recall_at_k", "source_precision_at_k", "gold_facet_term_recall"):
        best_single = [
            max(bm25[metric], vector[metric])
            for bm25, vector in zip(
                retrieval_metrics["bm25"], retrieval_metrics["vector"], strict=True
            )
        ]
        fused = [row[metric] for row in retrieval_metrics["rrf"]]
        retrieval_summary["paired_vs_best_single"][metric] = _paired_bootstrap(
            fused, best_single
        )

    candidate_rows = [per_question_gold[qid] for qid in ordered_ids]
    claim_values = [
        value for row in candidate_rows for value in row["claim_lexical_overlap"]
    ]
    baseline_summary = comparison.get("summary", {}).get(
        "PACE_fragmented_expanded_BM25", {}
    )
    output["experiment"] = (
        "pace-expanded-corpus-bm25-vector-rrf-context-v1"
        if retrieval_k == RETRIEVAL_K
        else f"pace-expanded-corpus-bm25-vector-rrf-context-k{retrieval_k}-v1"
    )
    output["scope"] = (
        "PACE BM25 + vector RRF retrieval over the expanded evidence store; "
        f"top-{retrieval_k} anchor fusion followed by frozen fragmentation and joint selection"
    )
    output["retrieval"] = {
        "channels": ["bm25", "vector"],
        "fusion_policy": "bm25_vector_rrf",
        "candidate_k_per_channel": retrieval_k,
        "rrf_k": RRF_K,
        "vector_index_dimensions": dimensions,
        "vector_projection_mapped_anchors": mapped_anchor_count,
        "evidence_store_anchor_count": len(anchor_source),
    }
    output.setdefault("selector", {})["fragment_max_tokens"] = FRAGMENT_MAX_TOKENS
    output["selector"]["evidence_token_budget"] = EVIDENCE_TOKEN_BUDGET
    output["summary"]["PACE_fragmented_expanded_BM25_control"] = baseline_summary
    output["summary"]["PACE_fragmented_expanded_BM25_Vector_RRF"] = {
        "n_questions": len(candidate_rows),
        "gold_any": sum(bool(row["gold_any"]) for row in candidate_rows),
        "mean_gold_recall": round(
            statistics.fmean(
                float(row["gold_recall"] or 0.0) for row in candidate_rows
            ),
            4,
        ),
        "mean_tokens": round(
            statistics.fmean(int(row["used_tokens"]) for row in candidate_rows), 2
        ),
        "mean_selected": round(
            statistics.fmean(int(row["n_selected"]) for row in candidate_rows), 2
        ),
        "all_within_budget": all(bool(row["within_budget"]) for row in candidate_rows),
        "claims_overlap_ge_0_4": sum(
            int(row["claims_overlap_ge_0_4"]) for row in candidate_rows
        ),
        "n_claims": sum(int(row["n_claims"]) for row in candidate_rows),
        "mean_claim_lexical_overlap": round(statistics.fmean(claim_values), 4)
        if claim_values
        else None,
        "summary_basis": "gold read post-hoc only after all candidate selections completed",
    }
    output["retrieval_diagnostics"] = {
        "per_arm_summary": retrieval_summary,
        "per_question_metrics": {
            qid: {arm: metrics[index] for arm, metrics in retrieval_metrics.items()}
            for index, qid in enumerate(ordered_ids)
        },
        "selected_context_vs_bm25_control": {
            "mean_paired_delta": round(
                statistics.fmean(
                    candidate - baseline
                    for candidate, baseline in zip(
                        candidate_context_overlap, baseline_context_overlap, strict=True
                    )
                ),
                4,
            ),
            "paired_bootstrap_95_ci": _paired_bootstrap(
                candidate_context_overlap, baseline_context_overlap
            )["paired_bootstrap_95_ci"],
            "wins_ties_losses": _paired_bootstrap(
                candidate_context_overlap, baseline_context_overlap
            )["wins_ties_losses"],
            "baseline_mean_claim_overlap": round(
                statistics.fmean(baseline_context_overlap), 4
            ),
            "rrf_mean_claim_overlap": round(
                statistics.fmean(candidate_context_overlap), 4
            ),
        },
    }
    output["selection_audit"] = selection_audit
    output["external_requests"] = 0
    output["selection_gold_isolation"] = (
        "All 50 BM25/vector rankings and PACE selections were frozen before reading "
        "gold_sources or must_have_statements; gold was used only for post-hoc metrics."
    )
    output["derived_from"] = {
        "comparison_path": str(comparison_path.resolve()),
        "comparison_sha256": _sha256(comparison_path),
        "dataset_path": str(dataset_path.resolve()),
        "dataset_sha256": _sha256(dataset_path),
        "retrieval_results_path": str(results_path.resolve()),
        "retrieval_results_sha256": _sha256(results_path),
        "query_vectors_path": str(query_vectors_path.resolve()),
        "query_vectors_sha256": _sha256(query_vectors_path),
        "vector_index_path": str(vdb_path.resolve()),
        "vector_index_sha256": _sha256(vdb_path),
        "evidence_store_path": str(store_path.resolve()),
        "evidence_store_sha256": _sha256(store_path / "evidence.sqlite3"),
    }

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", type=Path, default=DEFAULT_COMPARISON)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE)
    parser.add_argument("--vdb-chunks", type=Path, default=DEFAULT_VDB)
    parser.add_argument("--query-vectors", type=Path, default=DEFAULT_QUERY_VECTORS)
    parser.add_argument("--retrieval-k", type=int, default=RETRIEVAL_K)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    output = build_candidate(
        comparison_path=args.comparison,
        dataset_path=args.dataset,
        results_path=args.results,
        store_path=args.store,
        vdb_path=args.vdb_chunks,
        query_vectors_path=args.query_vectors,
        retrieval_k=args.retrieval_k,
        out_path=args.out,
    )
    print(
        json.dumps(
            {
                "path": str(args.out),
                "experiment": output["experiment"],
                "retrieval": output["retrieval"],
                "summary": output["summary"][
                    "PACE_fragmented_expanded_BM25_Vector_RRF"
                ],
                "retrieval_diagnostics": output["retrieval_diagnostics"][
                    "per_arm_summary"
                ],
                "selected_context_vs_bm25_control": output["retrieval_diagnostics"][
                    "selected_context_vs_bm25_control"
                ],
                "external_requests": output["external_requests"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Gold-aware offline sweep of BM25/vector RRF candidate depths.

This development diagnostic keeps the RRF algorithm and smoothing constant
fixed, rebuilds each context with the frozen fragmenter/selector, and reads gold
only after each depth's contexts have been built. It sends no external requests.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

# ruff: noqa: E402
from benchmark.pace_research.rrf_context_candidate import (
    DEFAULT_COMPARISON,
    DEFAULT_DATASET,
    DEFAULT_QUERY_VECTORS,
    DEFAULT_RESULTS,
    DEFAULT_STORE,
    DEFAULT_VDB,
    RRF_K,
    build_candidate,
)
from benchmark.report.bm25_vector_rrf_ablation import _paired_bootstrap

DEFAULT_DEPTHS = (4, 6, 8, 10, 12, 16, 32, 48)
DEFAULT_OUT = (
    REPO
    / "eval/src/benchmark/results/pace_research/context_candidates/20261125-rrf-retrieval-depth-sweep-v2.json"
)
CODE_INPUTS = {
    "depth_sweep": Path(__file__).resolve(),
    "context_builder": Path(__file__).with_name("rrf_context_candidate.py"),
    "fragmenter": REPO / "eval/src/benchmark/pace_research/adaptive_fragmentation.py",
    "evidence_budget": REPO / "eval/src/benchmark/pace_research/evidence_budget.py",
    "gold_coverage": REPO / "eval/src/benchmark/pace_research/gold_facet_evidence_coverage.py",
    "rrf_ablation_metrics": REPO / "eval/src/benchmark/report/bm25_vector_rrf_ablation.py",
    "retrieval_pipeline": REPO / "src/prenatal_rag/retrieval/pipeline.py",
    "rrf_implementation": REPO / "src/prenatal_rag/retrieval/rrf.py",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _mean(values: list[float]) -> float:
    return round(statistics.fmean(values), 4) if values else 0.0


def run_sweep(
    *,
    depths: tuple[int, ...] = DEFAULT_DEPTHS,
    comparison_path: Path = DEFAULT_COMPARISON,
    dataset_path: Path = DEFAULT_DATASET,
    results_path: Path = DEFAULT_RESULTS,
    store_path: Path = DEFAULT_STORE,
    vdb_path: Path = DEFAULT_VDB,
    query_vectors_path: Path = DEFAULT_QUERY_VECTORS,
    out_path: Path | None = DEFAULT_OUT,
) -> dict:
    depths = tuple(dict.fromkeys(int(value) for value in depths))
    if not depths or any(depth <= 0 for depth in depths):
        raise ValueError("depths must be a non-empty sequence of positive integers")
    if out_path is not None and Path(out_path).exists():
        raise FileExistsError(f"refusing to overwrite depth-sweep artifact: {out_path}")

    comparison = json.loads(Path(comparison_path).read_text(encoding="utf-8"))
    base_records = {
        str(row["question_id"]): row for row in comparison.get("records", [])
    }
    ordered_ids = [str(row["question_id"]) for row in comparison.get("records", [])]
    control_by_question = {}
    for qid in ordered_ids:
        rows = base_records[qid]["systems"]["PACE_fragmented_expanded_BM25"].get(
            "claim_lexical_overlap", []
        )
        control_by_question[qid] = (
            statistics.fmean(float(value) for value in rows) if rows else 0.0
        )

    per_depth: dict[str, dict] = {}
    for depth in depths:
        candidate = build_candidate(
            comparison_path=comparison_path,
            dataset_path=dataset_path,
            results_path=results_path,
            store_path=store_path,
            vdb_path=vdb_path,
            query_vectors_path=query_vectors_path,
            retrieval_k=depth,
            out_path=None,
        )
        records = {str(row["question_id"]): row for row in candidate["records"]}
        candidate_metric = candidate["summary"][
            "PACE_fragmented_expanded_BM25_Vector_RRF"
        ]
        selected_rows = [
            records[qid]["systems"]["PACE_fragmented_expanded_BM25_Vector_RRF"]
            for qid in ordered_ids
        ]
        macro_overlap = [
            statistics.fmean(float(value) for value in row["claim_lexical_overlap"])
            if row["claim_lexical_overlap"]
            else 0.0
            for row in selected_rows
        ]
        control_overlap = [control_by_question[qid] for qid in ordered_ids]
        context_delta = _paired_bootstrap(macro_overlap, control_overlap)
        retrieval = candidate["retrieval_diagnostics"]["per_arm_summary"]
        per_depth[str(depth)] = {
            "retrieval_means": {
                arm: retrieval[arm] for arm in ("bm25", "vector", "rrf")
            },
            "rrf_vs_per_question_best_single": retrieval["paired_vs_best_single"],
            "selected_context": {
                "questions_with_any_gold_source": sum(
                    bool(row["gold_any"]) for row in selected_rows
                ),
                "mean_selected_gold_source_recall": round(
                    statistics.fmean(
                        float(row["gold_recall"] or 0.0) for row in selected_rows
                    ),
                    4,
                ),
                "macro_claim_overlap": _mean(macro_overlap),
                "pooled_claim_overlap": candidate_metric["mean_claim_lexical_overlap"],
                "claims_ge_0_4": candidate_metric["claims_overlap_ge_0_4"],
                "n_claims": candidate_metric["n_claims"],
                "macro_delta_vs_bm25_top16_control": context_delta["mean_delta"],
                "paired_ci_95_vs_bm25_top16_control": context_delta[
                    "paired_bootstrap_95_ci"
                ],
                "wins_ties_losses_vs_bm25_top16_control": context_delta[
                    "wins_ties_losses"
                ],
                "mean_tokens": candidate_metric["mean_tokens"],
                "max_tokens": max(int(row["used_tokens"]) for row in selected_rows),
                "all_within_budget": candidate_metric["all_within_budget"],
            },
        }

    payload = {
        "artifact": "pace-fixed-rrf-retrieval-depth-sweep",
        "scope": "offline gold-aware retrieval/context diagnostic; not an answer-quality or safety evaluation",
        "rrf_policy": "bm25_vector_rrf",
        "rrf_k": RRF_K,
        "depths_per_channel": list(depths),
        "question_count": len(ordered_ids),
        "external_requests": 0,
        "gold_isolation": "Each depth's candidate contexts are built from query text, channel rankings, source text and frozen selection rules; gold is read only for that depth's post-hoc metrics.",
        "inputs": {
            "comparison_sha256": _sha256(Path(comparison_path)),
            "dataset_sha256": _sha256(Path(dataset_path)),
            "results_sha256": _sha256(Path(results_path)),
            "evidence_store_sha256": _sha256(Path(store_path) / "evidence.sqlite3"),
            "vector_index_sha256": _sha256(Path(vdb_path)),
            "query_vectors_sha256": _sha256(Path(query_vectors_path)),
        },
        "code_sha256": {name: _sha256(path) for name, path in CODE_INPUTS.items()},
        "per_depth": per_depth,
    }
    if out_path is not None:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depths", type=int, nargs="+", default=DEFAULT_DEPTHS)
    parser.add_argument("--comparison", type=Path, default=DEFAULT_COMPARISON)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE)
    parser.add_argument("--vdb-chunks", type=Path, default=DEFAULT_VDB)
    parser.add_argument("--query-vectors", type=Path, default=DEFAULT_QUERY_VECTORS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    payload = run_sweep(
        depths=tuple(args.depths),
        comparison_path=args.comparison,
        dataset_path=args.dataset,
        results_path=args.results,
        store_path=args.store,
        vdb_path=args.vdb_chunks,
        query_vectors_path=args.query_vectors,
        out_path=args.out,
    )
    print(
        json.dumps(
            {
                "path": str(args.out),
                "rrf_k": payload["rrf_k"],
                "per_depth": payload["per_depth"],
                "external_requests": 0,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

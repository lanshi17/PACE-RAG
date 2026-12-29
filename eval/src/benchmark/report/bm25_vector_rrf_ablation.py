"""Offline ablation for the fixed BM25 + vector RRF policy.

The retrieval paths are run blind to answers.  Gold fields are read only by
the reporting step to calculate source-level recall and must-have facet
coverage.  The output records all three arms (BM25-only, vector-only and
BM25+vector RRF) so a promotion claim can be audited rather than inferred
from the fusion formula.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import statistics
from pathlib import Path
from typing import Any

from benchmark.datasets import dataset_path  # noqa: E402
from benchmark.common import load_query_vectors
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import (
    Bm25Index,
    EmbeddingChannel,
    OverlapBridge,
    VectorIndex,
    bm25_vector_rrf,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_RESULTS = REPO_ROOT / "eval/src/benchmark/results/light_rag/pace-b0-evaluation-20260914.json"
DEFAULT_DATASET = dataset_path("prenatal-qa-dev50", root=REPO_ROOT)
DEFAULT_OUT = REPO_ROOT / "eval/src/benchmark/results/corpus-condition-20260915/bm25_vector_rrf_ablation.json"
EVIDENCE_STORE_DIR = REPO_ROOT / "eval/src/benchmark/data/evidence_store"
INDEX_NS = REPO_ROOT / "eval/src/benchmark/data/light_rag_pace_b0_20260914/rag_storage/light_rag_pace_b0_20260914"
VDB_CHUNKS = INDEX_NS / "vdb_chunks.json"
EMBEDDING_CACHE = REPO_ROOT / "eval/src/benchmark/results/corpus-condition-20260915/query_embeddings.json"
CHANNEL_K = 32
RRF_K = 60
BOOTSTRAP_SAMPLES = 20_000
BOOTSTRAP_SEED = 20_261_125
MAX_RETRIEVAL_K = CHANNEL_K
_CONTENT_TOKEN = re.compile(r"[a-z]+(?:[-'][a-z]+)*|\d+(?:\.\d+)?", re.IGNORECASE)
_STOP = frozenset(
    "a an and are as at be been being but by can could did do does for from had has have "
    "he her hers him his how i if in into is it its may might must no not of on or our "
    "should so than that the their them then there these they this those through to under "
    "was we were what when where which who will with would you your".split()
)


def _content_terms(text: str) -> set[str]:
    return {
        token.casefold()
        for token in _CONTENT_TOKEN.findall(str(text))
        if token.casefold() not in _STOP and len(token) > 1
    }


def _facet_term_coverage(facets: list[str], texts: list[str]) -> float:
    """Mean gold-facet content-term recall; a lexical proxy, not entailment."""
    evidence_terms = _content_terms("\n".join(texts))
    scores = []
    for facet in facets:
        terms = _content_terms(facet)
        if terms:
            scores.append(len(terms & evidence_terms) / len(terms))
    return round(statistics.fmean(scores), 4) if scores else 0.0


def _mean(rows: list[dict[str, Any]], key: str) -> float:
    return round(statistics.fmean(float(row[key]) for row in rows), 4) if rows else 0.0


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _paired_bootstrap(candidate: list[float], best_single: list[float]) -> dict[str, Any]:
    deltas = [left - right for left, right in zip(candidate, best_single, strict=True)]
    wins = sum(delta > 1e-12 for delta in deltas)
    ties = sum(abs(delta) <= 1e-12 for delta in deltas)
    losses = len(deltas) - wins - ties
    rng = random.Random(BOOTSTRAP_SEED)
    samples = sorted(
        statistics.fmean(deltas[rng.randrange(len(deltas))] for _ in deltas)
        for _ in range(BOOTSTRAP_SAMPLES)
    ) if deltas else []
    lower = samples[int(0.025 * len(samples))] if samples else 0.0
    upper = samples[min(int(0.975 * len(samples)), len(samples) - 1)] if samples else 0.0
    return {
        "mean_delta": round(statistics.fmean(deltas), 4) if deltas else 0.0,
        "wins_ties_losses": [wins, ties, losses],
        "paired_bootstrap_95_ci": [round(lower, 4), round(upper, 4)],
        "superiority_supported": lower > 0.0,
    }


def main(
    *,
    results_path: Path = DEFAULT_RESULTS,
    dataset_path: Path = DEFAULT_DATASET,
    out_path: Path = DEFAULT_OUT,
) -> dict[str, Any]:
    store = EvidenceStore(EVIDENCE_STORE_DIR)
    bm25 = Bm25Index.from_store(store)
    vector_index = VectorIndex.from_vdb_json(VDB_CHUNKS)
    projection_texts = {
        record["__id__"]: record.get("content", "")
        for record in json.loads(VDB_CHUNKS.read_text(encoding="utf-8")).get("data", [])
    }
    # vdb records do not always carry content; the bridge still works from
    # the persisted LightRAG chunk text map when available.
    texts_path = INDEX_NS / "kv_store_text_chunks.json"
    if texts_path.exists():
        payload = json.loads(texts_path.read_text(encoding="utf-8"))
        projection_texts.update(
            {
                str(k): str(v.get("content", "") if isinstance(v, dict) else v)
                for k, v in payload.items()
            }
        )
    bridge = OverlapBridge.build(projection_texts, store)
    vector_channel = EmbeddingChannel(vector_index, bridge)
    anchor_source = {chunk.anchor_id: chunk.source_id for chunk in store.iter_chunks()}
    anchor_text = {chunk.anchor_id: chunk.text for chunk in store.iter_chunks()}

    results = json.loads(results_path.read_text(encoding="utf-8"))["results"]
    gold_rows = {
        row["question_id"]: row for row in json.loads(dataset_path.read_text(encoding="utf-8"))
    }
    queries = [(row["question_id"], row["question"]) for row in results]
    missing_gold = sorted(set(qid for qid, _ in queries) - set(gold_rows))
    if missing_gold:
        raise ValueError(f"gold dataset missing evaluation questions: {missing_gold}")
    query_vectors = load_query_vectors(
        EMBEDDING_CACHE, queries, vector_index.dimensions, refresh=False
    )
    per_question: list[dict[str, Any]] = []
    for row in results:
        qid = row["question_id"]
        gold = gold_rows.get(qid, {})
        gold_sources = {
            str(source.get("guide") or source.get("source_id") or "")
            for source in gold.get("gold_sources", [])
            if isinstance(source, dict)
        }
        gold_sources.discard("")
        facets = [str(facet) for facet in gold.get("must_have_statements", []) if str(facet).strip()]
        bm25_rank = [hit.chunk_id for hit in bm25.search(row["question"], k=CHANNEL_K)]
        # EmbeddingChannel already maps projection keys back to truth-layer
        # anchor ids; do not apply the bridge a second time.
        vector_anchors = vector_channel.rank(query_vectors[qid], k=CHANNEL_K)
        fused_rank = bm25_vector_rrf(bm25_rank, vector_anchors, k=CHANNEL_K, rrf_k=RRF_K)
        arms = {
            "bm25_only": bm25_rank,
            "vector_only": vector_anchors,
            "bm25_vector_rrf": fused_rank,
        }
        metrics: dict[str, dict[str, float]] = {}
        for name, anchors in arms.items():
            sources = {anchor_source[a] for a in anchors if a in anchor_source}
            texts = [anchor_text[a] for a in anchors if a in anchor_text]
            metrics[name] = {
                "recall_at_k": round(len(sources & gold_sources) / len(gold_sources), 4)
                if gold_sources else 0.0,
                "source_precision_at_k": round(len(sources & gold_sources) / len(sources), 4)
                if sources else 0.0,
                "gold_facet_term_recall": _facet_term_coverage(facets, texts),
                "retrieved_count": float(len(anchors)),
            }
        per_question.append(
            {
                "question_id": qid,
                "gold_source_count": len(gold_sources),
                "gold_facet_count": len(facets),
                "metrics": metrics,
            }
        )

    summary: dict[str, Any] = {"n": len(per_question), "k": CHANNEL_K, "rrf_k": RRF_K}
    for arm in ("bm25_only", "vector_only", "bm25_vector_rrf"):
        summary[arm] = {
            metric: _mean(
                [{metric: row["metrics"][arm][metric]} for row in per_question], metric
            )
            for metric in ("recall_at_k", "source_precision_at_k", "gold_facet_term_recall")
        }
    summary["paired_vs_best_single"] = {}
    for metric in ("recall_at_k", "source_precision_at_k", "gold_facet_term_recall"):
        best_single = [
            max(row["metrics"]["bm25_only"][metric], row["metrics"]["vector_only"][metric])
            for row in per_question
        ]
        fused = [row["metrics"]["bm25_vector_rrf"][metric] for row in per_question]
        summary["paired_vs_best_single"][metric] = _paired_bootstrap(fused, best_single)
    payload = {
        "status": "offline_gold_aware_retrieval_ablation",
        "policy": "bm25_vector_rrf",
        "inputs": {
            "results_path": str(results_path.resolve()),
            "results_sha256": _sha256(results_path),
            "dataset_path": str(dataset_path.resolve()),
            "dataset_sha256": _sha256(dataset_path),
            "query_embedding_cache_path": str(EMBEDDING_CACHE.resolve()),
            "query_embedding_cache_sha256": _sha256(EMBEDDING_CACHE),
            "vector_index_sha256": _sha256(VDB_CHUNKS),
            "evidence_store_sha256": _sha256(EVIDENCE_STORE_DIR / "evidence.sqlite3"),
            "embedding_dimensions": vector_index.dimensions,
        },
        "metric_definition": {
            "recall_at_k": f"gold source recall among the top {MAX_RETRIEVAL_K} anchors",
            "source_precision_at_k": "fraction of unique retrieved sources that are gold sources",
            "gold_facet_term_recall": "mean per-facet content-term recall over retrieved candidate text; lexical proxy, not entailment",
        },
        "comparison": "paired by question; best single is the per-question maximum of BM25-only and vector-only",
        "summary": summary,
        "per_question": per_question,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("wrote:", out_path)
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    main(results_path=args.results, dataset_path=args.dataset, out_path=args.out)

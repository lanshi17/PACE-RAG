"""Read-only comparison of relay and MedCPT dense rankings."""

from __future__ import annotations

import argparse
import json

import numpy as np

from benchmark.medical.data_ops.datasets import load_bioasq, load_mirage
from benchmark.medical.infra import EMBEDDING_MODEL, embed_texts
from benchmark.medical.retrievers.base import INDEX_DIR, _medcpt_query_encoder

DATASETS = {
    "medqa": (load_mirage()["medqa"], 24),
    "bioasq": (load_bioasq(), 24),
}


def cosine_rank(chunks: np.ndarray, query: np.ndarray, n: int) -> list[int]:
    rows = chunks / (np.linalg.norm(chunks, axis=1, keepdims=True) + 1e-9)
    vector = query / (np.linalg.norm(query) + 1e-9)
    return np.argsort(rows @ vector)[::-1][:n].tolist()


def compare_datasets(questions, *, max_k: int = 20) -> dict:
    cells = {}
    for name, (records, size) in DATASETS.items():
        if records is questions:
            selected = [records[i] for i in range(0, len(records), max(1, len(records) // size))][:size]
            relay_q = np.asarray(embed_texts([record.question for record in selected]), dtype=np.float32)
            encode_query = _medcpt_query_encoder()
            if encode_query is None:
                raise RuntimeError("MedCPT query encoder is unavailable")
            medcpt_q = np.stack([encode_query(record.question) for record in selected])
            backends = {
                "relay": np.load(INDEX_DIR / "emb-base.npy", mmap_mode="r"),
                "medcpt": np.load(INDEX_DIR / "medcpt-corpus-emb.npy", mmap_mode="r"),
            }
            comparisons = []
            for index, (relay_vec, medcpt_vec) in enumerate(zip(relay_q, medcpt_q, strict=True)):
                rankings = {backend: cosine_rank(backends[backend], vector, max_k)
                            for backend, vector in (("relay", relay_vec), ("medcpt", medcpt_vec))}
                comparisons.append({"qid": selected[index].qid, "rankings": rankings,
                                    **{f"rank_diff@{k}": int(rankings["relay"][:k] != rankings["medcpt"][:k]) for k in (5, 10, 20)},
                                    **{f"overlap@{k}": len(set(rankings["relay"][:k]) & set(rankings["medcpt"][:k])) for k in (5, 10, 20)}})
            cells[name] = {"qids": [record.qid for record in selected], "comparisons": comparisons,
                           **{f"rank_diff_rate@{k}": float(np.mean([row[f"rank_diff@{k}"] for row in comparisons])) for k in (5, 10, 20)},
                           **{f"mean_overlap@{k}": float(np.mean([row[f"overlap@{k}"] for row in comparisons])) for k in (5, 10, 20)}}
    return {"embedding_model": EMBEDDING_MODEL, "encoding_sources": {"corpus": "cached rows", "query": "live encoders"},
            "bootstrap_relevance": None, "top_k": (5, 10, 20), "comparison_only": "ranking backend behavior, not gold relevance", "datasets": cells}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datasets", nargs="*", choices=DATASETS, default=list(DATASETS))
    args = parser.parse_args()
    results = {"datasets": {}}
    for dataset in args.datasets:
        results["datasets"].update(compare_datasets(DATASETS[dataset][0])["datasets"])
        print(f"[backend-compare] {dataset} complete", flush=True)
    path = INDEX_DIR / "backend_rank_comparison.json"
    path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

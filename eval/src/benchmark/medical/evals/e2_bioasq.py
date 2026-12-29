"""E2 — BioASQ evidence retrieval benchmark.

Uses the BioASQ gold abstracts fetched from PubMed (by the per-question PMID
references in MIRAGE benchmark.json) as the retrieval corpus, and the
question→PMID mapping as gold relevance. Measures Recall@K, MRR@K, nDCG@K for
each retrieval system — a genuine evidence-retrieval benchmark with real gold
documents, independent of the relay quota (MedCPT local embedding).

Corpus: eval/src/benchmark/data/medical/bioasq/abstracts.jsonl (pmid, text).
Gold:   eval/src/benchmark/data/medical/bioasq/question_pmids.json (qid -> [pmid]).
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from benchmark.medical.data_ops.corpus import Chunk
from benchmark.medical.data_ops.datasets import load_bioasq
from benchmark.medical.evals.metrics import mrr_at_k, ndcg_at_k, recall_at_k
from benchmark.medical.retrievers.base import CorpusIndex
from benchmark.medical.runner.harness import RESULTS, save_results
from benchmark.medical.stats import mean_ci, paired_bootstrap

DATA = Path(__file__).resolve().parents[2] / "data" / "medical" / "bioasq"
OUT = RESULTS / "e2"
SHARED_ARMS = ("bm25", "dense", "medcpt", "hybrid_reranked", "ours")
LOCAL_ARMS = ("bm25", "dense_medcpt", "hybrid_reranked", "ours")

# Chunk the abstracts coarsely; BioASQ gold is document-level (PMID), so we
# evaluate document-level retrieval: a hit counts if ANY chunk of a gold PMID
# is retrieved. Chunking improves retrieval granularity without changing gold.
CHUNK_WORDS = 180


def _chunk_abstract(pmid: str, text: str) -> list[Chunk]:
    words = text.split()
    if len(words) <= CHUNK_WORDS:
        return [Chunk(chunk_id=f"ba-{pmid}-0", doc_id=pmid, text=text, source="bioasq")]
    chunks = []
    step = CHUNK_WORDS - 40
    idx = 0
    ci = 0
    while idx < len(words):
        body = " ".join(words[idx: idx + CHUNK_WORDS])
        chunks.append(Chunk(chunk_id=f"ba-{pmid}-{ci}", doc_id=pmid, text=body, source="bioasq"))
        idx += step
        ci += 1
    return chunks


def build_bioasq_corpus() -> tuple[list[Chunk], dict[str, str]]:
    """Return (chunks, chunk_id -> pmid)."""
    path = DATA / "abstracts.jsonl"
    chunks: list[Chunk] = []
    chunk_pmid: dict[str, str] = {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        for c in _chunk_abstract(d["pmid"], d["text"]):
            chunks.append(c)
            chunk_pmid[c.chunk_id] = d["pmid"]
    return chunks, chunk_pmid


def load_gold() -> dict[str, set[str]]:
    """qid -> set of gold PMIDs."""
    mapping = json.loads((DATA / "question_pmids.json").read_text())
    return {qid: set(ps) for qid, ps in mapping.items()}


def _score_chunks(chunk_ids: list[str], chunk_pmid: dict[str, str], relevant: set[str], k: int) -> dict:
    """Apply the chunk budget before deduplicating document IDs."""
    pmids = list(dict.fromkeys(chunk_pmid[cid] for cid in chunk_ids[:k]))
    return {"pmids": pmids, "recall": recall_at_k(pmids, relevant, k), "mrr": mrr_at_k(pmids, relevant, k),
            "ndcg": ndcg_at_k(pmids, dict.fromkeys(relevant, 1), k)}


def eval_bioasq_retrieval(
    systems: dict, ks: tuple[int, ...] = (5, 10, 20), *, concurrency: int = 1,
    shared_api: bool = False,
) -> dict:
    """Retrieve once at max K, then score document relevance within each chunk budget.

    Keeps cutoff prefixes of the same ranking. Duplicate PMIDs count once but
    consume their chunk positions. Retrieval errors invalidate the run instead
    of silently changing the evaluated question set for one system.
    """
    if not systems or not ks or len(set(ks)) != len(ks) or any(k < 1 for k in ks) or concurrency < 1:
        raise ValueError("BioASQ requires systems, distinct positive cutoffs and positive concurrency")
    chunks, chunk_pmid = build_bioasq_corpus()
    gold = load_gold()
    questions = sorted(load_bioasq(), key=lambda record: record.qid)
    if not questions or any(not gold.get(rec.qid) for rec in questions):
        raise ValueError("BioASQ requires questions with PMID labels")
    from benchmark.medical.retrievers.shared_api import DIMENSIONS, MODEL, SharedAPIIndex

    index: CorpusIndex
    if shared_api:
        shared = SharedAPIIndex(chunks, cache_tag="bioasq")
        needs_api = bool(systems.keys() - {"bm25", "medcpt"})
        if needs_api:
            print(f"[e2-bioasq] preparing {len(chunks)} corpus chunks with {MODEL}", flush=True)
            shared.embeddings()
            shared.prepare_queries(rec.question for rec in questions)
        index = shared
        embedding = {"model": MODEL if needs_api else None, "dimensions": DIMENSIONS if needs_api else None,
                     "corpus_fingerprint": shared.corpus_fingerprint}
        if "medcpt" in systems:
            embedding["medcpt_comparator"] = "local article/query encoders, mean pooling, L2 normalization"
    else:
        index = CorpusIndex(chunks, cache_tag="bioasq")
        index.embed_query = lru_cache(maxsize=len(questions))(index.embed_query)
        embedding = {"model": "local MedCPT"}
    maxk = max(ks)
    by_system = {}
    output = OUT / ("bioasq_shared_api" if shared_api else "bioasq_controlled")
    expected = SHARED_ARMS if shared_api else LOCAL_ARMS
    if systems.keys() != set(expected):
        output = output / "subsets" / "_".join(sorted(systems))
    raw_rows = []
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for name, system in systems.items():
            bound = system.with_index(index)

            def score(record):
                ids = [hit.chunk_id for hit in bound.retrieve(record.question, maxk)]
                return [{"system": name, "qid": record.qid, "k": k,
                         **_score_chunks(ids, chunk_pmid, gold[record.qid], k)} for k in ks]

            # Warm lazy retrieval state before fan-out and keep case order stable.
            blocks = [score(questions[0])]
            blocks.extend(pool.map(score, questions[1:]))
            observations = {(row["qid"], row["k"]): row for block in blocks for row in block}
            by_system[name] = observations
            raw_rows.extend(observations.values())
            tmp = output / "items.tmp"
            save_results(raw_rows, tmp)
            tmp.replace(output / "items.jsonl")
            print(f"[e2-bioasq] {name}: {len(questions)} questions at K={ks}", flush=True)

    systems_summary = {}
    paired = {}
    metrics = ("recall", "mrr", "ndcg")
    for name, observations in by_system.items():
        cells: dict[str, int | dict[str, float | int]] = {"n_evaluated": len(questions)}
        systems_summary[name] = cells
        if name != "ours" and "ours" in by_system:
            compared = paired[name] = {}
        else:
            compared = None
        for k in ks:
            keys = [(rec.qid, k) for rec in questions]
            for metric in metrics:
                values = [observations[key][metric] for key in keys]
                ci = mean_ci(values)
                cells[f"{metric}@{k}"] = {"mean": ci.mean, "ci_lo": ci.lo, "ci_hi": ci.hi, "n": ci.n}
                if compared is not None:
                    compared[f"{metric}@{k}"] = paired_bootstrap([by_system["ours"][key][metric] for key in keys], values)
    pmids = set(chunk_pmid.values())
    gold_refs = [pmid for rec in questions for pmid in gold[rec.qid]]
    summary = {"eval": "e2_bioasq", "n_questions": len(questions), "top_ks": list(ks),
               "corpus_chunks": len(chunks), "corpus_pmids": len(pmids),
               "gold_reference_coverage": sum(pmid in pmids for pmid in gold_refs) / len(gold_refs),
               "cutoff_unit": "retrieved chunks before PMID deduplication",
               "ranking_protocol": "prefixes of the max-K ranking", "embedding": embedding,
               "ndcg_discount": "1 / log2(rank + 1), rank starts at 1",
               "bootstrap_unit": "question", "expected_systems": expected,
               "systems": systems_summary, "paired_ours_minus_baseline": paired}
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    import argparse
    import os
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    from benchmark.medical.retrievers.base import _medcpt_query_encoder, get_reranker
    from benchmark.medical.systems.baselines import BM25RAG, DenseRAG, HybridRAG, MedCPTRAG
    from benchmark.medical.systems.ours import build_ours

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shared-api", action="store_true", help="Use the pinned relay embedding model and a separate MedCPT arm")
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--systems", nargs="+", help="Run a subset of arms without replacing the full table")
    args = parser.parse_args()
    expected = SHARED_ARMS if args.shared_api else LOCAL_ARMS
    selected = args.systems or expected
    if len(selected) != len(set(selected)) or set(selected) - set(expected):
        parser.error(f"select distinct systems from {', '.join(expected)}")

    from benchmark.medical.systems.base import RAGSystem

    idx0 = CorpusIndex([], cache_tag="bioasq-prototype")
    factories = {"bm25": BM25RAG, "dense": DenseRAG, "dense_medcpt": DenseRAG, "ours": build_ours}
    systems: dict[str, RAGSystem] = {}
    for name in expected:
        if name not in selected:
            continue
        if name == "hybrid_reranked":
            if get_reranker() is None:
                raise RuntimeError("BioASQ needs the fixed cross-encoder")
            hybrid = HybridRAG(idx0)
            hybrid.REQUIRE_RERANKER = True
            systems[name] = hybrid
        elif name == "medcpt":
            medcpt = MedCPTRAG(idx0)
            if not medcpt.available:
                raise RuntimeError("The separate MedCPT comparator is unavailable")
            systems[name] = medcpt
        else:
            systems[name] = factories[name](idx0)
    if not args.shared_api and systems.keys() - {"bm25"} and _medcpt_query_encoder() is None:
        raise RuntimeError("BioASQ needs local MedCPT")
    eval_bioasq_retrieval(systems, concurrency=args.concurrency, shared_api=args.shared_api)

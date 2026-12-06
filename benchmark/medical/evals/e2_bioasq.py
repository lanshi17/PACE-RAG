"""E2 — BioASQ evidence retrieval benchmark.

Uses the BioASQ gold abstracts fetched from PubMed (by the per-question PMID
references in MIRAGE benchmark.json) as the retrieval corpus, and the
question→PMID mapping as gold relevance. Measures Recall@K, MRR@K, nDCG@K for
each retrieval system — a genuine evidence-retrieval benchmark with real gold
documents, independent of the relay quota (MedCPT local embedding).

Corpus: benchmark/data/medical/bioasq/abstracts.jsonl (pmid, text).
Gold:   benchmark/data/medical/bioasq/question_pmids.json (qid -> [pmid]).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from benchmark.medical.data_ops.corpus import Chunk
from benchmark.medical.data_ops.datasets import load_bioasq
from benchmark.medical.evals.metrics import dcg_at_k, mrr_at_k, recall_at_k
from benchmark.medical.retrievers.base import CorpusIndex
from benchmark.medical.runner.harness import RESULTS

DATA = Path(__file__).resolve().parents[2] / "data" / "medical" / "bioasq"
OUT = RESULTS / "e2"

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


def eval_bioasq_retrieval(systems: dict, ks: tuple[int, ...] = (5, 10, 20)) -> dict:
    """Evaluate document-level evidence retrieval on BioASQ for each system.

    Each system's index is re-pointed at the BioASQ corpus via with_index.
    A retrieved chunk counts as relevant if its PMID is in the question's gold set.
    """
    chunks, chunk_pmid = build_bioasq_corpus()
    gold = load_gold()
    questions = load_bioasq()
    index = CorpusIndex(chunks, cache_tag="bioasq")

    results = {}
    for name, system in systems.items():
        bound = system.with_index(index) if hasattr(system, "with_index") else system
        per_metric = {f"recall@{k}": [] for k in ks}
        per_metric.update({f"mrr@{k}": [] for k in ks})
        per_metric.update({f"ndcg@{k}": [] for k in ks})
        evaluated = 0
        maxk = max(ks)
        for rec in questions:
            goldset = gold.get(rec.qid, set())
            if not goldset:
                continue
            try:
                hits = bound.retrieve(rec.question, maxk)
            except Exception:
                continue
            # document-level: map retrieved chunk_ids to PMIDs, preserve rank order
            retrieved_pmids = []
            seen = set()
            for h in hits:
                pm = chunk_pmid.get(h.chunk_id)
                if pm and pm not in seen:
                    seen.add(pm)
                    retrieved_pmids.append(pm)
            evaluated += 1
            for k in ks:
                per_metric[f"recall@{k}"].append(recall_at_k(retrieved_pmids, goldset, k))
                per_metric[f"mrr@{k}"].append(mrr_at_k(retrieved_pmids, goldset, k))
                rels = [1.0 if p in goldset else 0.0 for p in retrieved_pmids[:k]]
                ideal = sorted([1.0] * len(goldset), reverse=True)[:k]
                actual = dcg_at_k(rels, k)
                best = dcg_at_k(ideal, k)
                per_metric[f"ndcg@{k}"].append(actual / best if best else 0.0)
        sys_res = {}
        for mk, vals in per_metric.items():
            arr = [v for v in vals]
            sys_res[mk] = {"mean": float(np.mean(arr)) if arr else 0.0, "n": len(arr)}
        sys_res["n_evaluated"] = evaluated
        results[name] = sys_res
        print(f"{name:10s} " + " ".join(
            f"R@{k} {sys_res[f'recall@{k}']['mean']:.3f}" for k in ks) +
            f" MRR@{ks[0]} {sys_res[f'mrr@{ks[0]}']['mean']:.3f} nDCG@{ks[0]} {sys_res[f'ndcg@{ks[0]}']['mean']:.3f}",
            flush=True)

    OUT.mkdir(parents=True, exist_ok=True)
    summary = {"eval": "e2_bioasq", "n_questions": len(questions),
               "corpus_chunks": len(chunks), "corpus_pmids": len(set(chunk_pmid.values())),
               "systems": results}
    (OUT / "e2_bioasq_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    import os
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    from benchmark.medical.systems.baselines import BM25RAG, DenseRAG, MedCPTRAG
    idx0 = CorpusIndex()  # base index just for system construction
    systems = {"bm25": BM25RAG(idx0), "dense": DenseRAG(idx0), "medcpt": MedCPTRAG(idx0)}
    eval_bioasq_retrieval(systems)

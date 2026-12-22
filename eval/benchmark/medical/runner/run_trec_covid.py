"""Run TREC-COVID Complete on an extracted July 16, 2020 CORD-19 metadata.csv."""

from __future__ import annotations

import argparse
import csv
from hashlib import file_digest
import os
from pathlib import Path

from benchmark.medical.data_ops.corpus import Chunk, _chunk_text
from benchmark.medical.data_ops.datasets import load_trec_covid_docids
from benchmark.medical.evals.e2_retrieval import OUT, eval_trec_covid
from benchmark.medical.retrievers.base import get_reranker
from benchmark.medical.retrievers.shared_api import DIMENSIONS, MODEL, SharedAPIIndex
from benchmark.medical.systems.baselines import BM25RAG, DenseRAG, HybridRAG, MedCPTRAG
from benchmark.medical.systems.base import RAGSystem
from benchmark.medical.systems.ours import build_ours

ARMS = ("bm25", "dense", "medcpt", "hybrid_reranked", "ours")


def _load_chunks(metadata: Path, expected: set[str]) -> tuple[list[Chunk], frozenset[str]]:
    documents: dict[str, str] = {}
    with metadata.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not {"cord_uid", "title", "abstract"}.issubset(reader.fieldnames or ()):
            raise ValueError("CORD-19 metadata must have cord_uid, title, and abstract columns")
        for row in reader:
            docid = (row["cord_uid"] or "").strip()
            title = (row["title"] or "").strip()
            abstract = (row["abstract"] or "").strip()
            text = "\n\n".join(part for part in (title, abstract) if part)
            prior = documents.get(docid)
            if prior is None or (len(text), text) > (len(prior), prior):
                documents[docid] = text
    present = documents.keys()
    if present != expected:
        raise ValueError(f"July 16 CORD-19 ID mismatch: {len(expected - present)} missing, "
                         f"{len(present - expected)} unexpected document IDs")
    chunks = []
    textless = set()
    for docid, text in sorted(documents.items()):
        if text:
            chunks.extend(_chunk_text(text, docid, "cord19", timestamp="2020-07-16"))
        else:
            textless.add(docid)
    return chunks, frozenset(textless)


def run(metadata: Path, *, arms: tuple[str, ...] = ARMS) -> dict:
    if not arms or len(arms) != len(set(arms)) or set(arms) - set(ARMS):
        raise ValueError("Select distinct TREC-COVID systems")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    chunks, textless_docs = _load_chunks(metadata, load_trec_covid_docids())
    index = SharedAPIIndex(chunks, cache_tag="trec-covid-complete")
    factories = {"bm25": BM25RAG, "dense": DenseRAG, "ours": build_ours}
    systems: dict[str, RAGSystem] = {}
    for name in ARMS:
        if name not in arms:
            continue
        if name == "medcpt":
            medcpt = MedCPTRAG(index)
            if not medcpt.available:
                raise RuntimeError("TREC-COVID needs the separate local MedCPT article/query encoders")
            systems[name] = medcpt
        elif name == "hybrid_reranked":
            if get_reranker() is None:
                raise RuntimeError("TREC-COVID needs BAAI/bge-reranker-v2-m3; RRF fallback is not allowed")
            hybrid = HybridRAG(index)
            hybrid.REQUIRE_RERANKER = True
            systems[name] = hybrid
        else:
            systems[name] = factories[name](index)
    output = None if len(arms) == len(ARMS) else OUT / "trec_covid_subsets" / "_".join(systems)
    with metadata.open("rb") as handle:
        metadata_sha256 = file_digest(handle, "sha256").hexdigest()
    shared_api = bool({"dense", "hybrid_reranked", "ours"} & systems.keys())
    return eval_trec_covid(systems, index, textless_docs=textless_docs, output_dir=output, protocol={
        "text": "title and abstract; longest text per CORD-UID, ties resolved lexicographically",
        "metadata_sha256": metadata_sha256,
        "corpus_fingerprint": index.corpus_fingerprint,
        "expected_systems": ARMS,
        "evaluated_systems": list(systems),
        "shared_api_embedding_model": MODEL if shared_api else None,
        "shared_api_embedding_dimensions": DIMENSIONS if shared_api else None,
        "medcpt_comparator": "local article/query encoders, mean pooling, L2 normalization" if "medcpt" in systems else None,
        "reranker": "BAAI/bge-reranker-v2-m3" if "hybrid_reranked" in systems else None,
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", type=Path, required=True, help="Extracted CORD-19 round-5 metadata.csv")
    parser.add_argument("--systems", nargs="+", choices=ARMS, default=ARMS)
    args = parser.parse_args()
    try:
        summary = run(args.metadata, arms=tuple(args.systems))
        print(f"[trec-covid] {summary['n_topics']} topics; indexed {summary['n_indexed_docs']} documents; "
              f"systems: {', '.join(summary['systems'])}", flush=True)
    except FileNotFoundError as exc:
        parser.exit(2, f"TREC-COVID inputs not found: {exc.filename}\n")

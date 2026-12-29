"""Retrieval backends and indices over the chunked biomedical corpus.

Implements the retriever primitives shared by all systems:
  - BM25 (rank_bm25)
  - Dense embedding retrieval (shared embedding API)
  - MedCPT dense retrieval (professional baseline)
  - Hybrid (BM25 + dense, reciprocal-rank fusion, optional cross-encoder rerank)
  - PACE-style version/authority-aware hybrid retrieval (used by Ours)

Every retriever exposes the same interface so E1-E7 can swap them uniformly:
    retrieve(query, k) -> list[RetrievalHit]

Indices are built once over the base corpus and cached; the incremental-update
experiment (E4) builds variant indices to measure update behavior.
"""

from __future__ import annotations

import hashlib
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from benchmark.medical.data_ops.corpus import Chunk, build_base_corpus
from benchmark.medical.infra import REPO_ROOT, cache_get, cache_set, embed_texts

INDEX_DIR = REPO_ROOT / "eval" / "src" / "benchmark" / "medical" / "results" / "_cache" / "index"

TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


@dataclass
class RetrievalHit:
    chunk_id: str
    doc_id: str
    text: str
    score: float
    rank: int
    source: str = ""
    version: int = 1
    timestamp: str = ""
    retracted: bool = False


def _cosine(query: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    qn = query / (np.linalg.norm(query, axis=-1, keepdims=True) + 1e-9)
    mn = matrix / (np.linalg.norm(matrix, axis=-1, keepdims=True) + 1e-9)
    return mn @ qn.T if qn.ndim > 1 else mn @ qn


# ---------------------------------------------------------------------------
# Local MedCPT encoders (no rate-limited relay). Lazy singletons.
# ---------------------------------------------------------------------------

_MEDCPT_ARTICLE = None
_MEDCPT_QUERY = None
_MEDCPT_CHECKED = False
_MEDCPT_LOCK = threading.Lock()

def _medcpt_paths():
    from pathlib import Path as _P
    hub = _P.home() / ".cache" / "huggingface" / "hub"
    return hub / "medcpt-query", hub / "medcpt-article"


def _load_medcpt():
    """Load MedCPT query+article encoders once; returns (qtok,qmodel,atok,amodel,torch) or None."""
    global _MEDCPT_CHECKED, _MEDCPT_ARTICLE, _MEDCPT_QUERY
    if _MEDCPT_CHECKED:
        return (_MEDCPT_QUERY, _MEDCPT_ARTICLE)
    with _MEDCPT_LOCK:
        if _MEDCPT_CHECKED:
            return (_MEDCPT_QUERY, _MEDCPT_ARTICLE)
        try:
            from transformers import AutoTokenizer, AutoModel
            import torch
            torch.set_num_threads(max(1, (os.cpu_count() or 8) - 2))
            qdir, adir = _medcpt_paths()
            if (qdir / "model.safetensors").exists() and (adir / "model.safetensors").exists():
                qtok = AutoTokenizer.from_pretrained(str(qdir))
                qmodel = AutoModel.from_pretrained(str(qdir)).eval()
                atok = AutoTokenizer.from_pretrained(str(adir))
                amodel = AutoModel.from_pretrained(str(adir)).eval()
                _MEDCPT_QUERY = (qtok, qmodel, torch)
                _MEDCPT_ARTICLE = (atok, amodel, torch)
            else:
                _MEDCPT_QUERY = None
                _MEDCPT_ARTICLE = None
        except Exception:
            _MEDCPT_QUERY = None
            _MEDCPT_ARTICLE = None
        _MEDCPT_CHECKED = True
        return (_MEDCPT_QUERY, _MEDCPT_ARTICLE)


def _mean_pool(model_out, inputs, torch):
    import torch as _t
    mask = inputs["attention_mask"].unsqueeze(-1)
    pooled = (model_out * mask).sum(dim=1) / mask.sum(dim=1).clamp_min(1)
    return _t.nn.functional.normalize(pooled, dim=1)


def _medcpt_batch_encoder():
    """Return a function texts->np.ndarray using MedCPT article encoder, or None."""
    q, a = _load_medcpt()
    if a is None:
        return None
    atok, amodel, torch = a

    def encode(texts):
        import numpy as _np
        vectors = []
        batch = 32
        with torch.no_grad():
            for i in range(0, len(texts), batch):
                group = texts[i:i + batch]
                inputs = atok(group, return_tensors="pt", padding=True, truncation=True, max_length=512)
                hidden = amodel(**inputs).last_hidden_state
                pooled = _mean_pool(hidden, inputs, torch)
                vectors.append(pooled.float().cpu().numpy())
        return _np.concatenate(vectors, axis=0).astype(_np.float32)

    return encode


def _medcpt_query_encoder():
    """Return a function query->np.ndarray using MedCPT query encoder, or None."""
    q, a = _load_medcpt()
    if q is None:
        return None
    qtok, qmodel, torch = q

    def encode_query(query):
        with torch.no_grad():
            inputs = qtok([query], return_tensors="pt", padding=True, truncation=True, max_length=512)
            hidden = qmodel(**inputs).last_hidden_state
            pooled = _mean_pool(hidden, inputs, torch)
            return pooled.float().cpu().numpy()[0]

    return encode_query


class CorpusIndex:
    """Builds and caches BM25 + dense embedding indices over chunks."""

    def __init__(self, chunks: list[Chunk] | None = None, cache_tag: str = "base"):
        self.chunks = chunks if chunks is not None else build_base_corpus()
        self.cache_tag = cache_tag
        INDEX_DIR.mkdir(parents=True, exist_ok=True)
        self._bm25: BM25Okapi | None = None
        self._emb: np.ndarray | None = None
        self._by_id = {c.chunk_id: c for c in self.chunks}

    # -- BM25 ---------------------------------------------------------------
    def bm25(self) -> BM25Okapi:
        if self._bm25 is None:
            tokenized = [tokenize(c.text) for c in self.chunks]
            self._bm25 = BM25Okapi(tokenized)
        return self._bm25

    # -- dense embeddings ---------------------------------------------------
    def embeddings(self) -> np.ndarray:
        if self._emb is not None:
            return self._emb
        # Prefer the locally-encoded MedCPT corpus embedding when present: it is the
        # feasible dense backend under relay rate-limits (see EMBEDDING_DECISION.md).
        medcpt_file = INDEX_DIR / "medcpt-corpus-emb.npy"
        if self.cache_tag == "base" and medcpt_file.exists():
            self._emb = np.load(medcpt_file)
            return self._emb
        cache_file = INDEX_DIR / f"emb-{self.cache_tag}.npy"
        if cache_file.exists():
            self._emb = np.load(cache_file)
            return self._emb
        texts = [c.text for c in self.chunks]
        # MedCPT is the only functional embedding backend while the relay is
        # quota/connection-blocked: it encodes locally with no relay dependency.
        # Use it for every corpus (not just "base") so dense retrieval works
        # offline for BioASQ and the dynamic/controlled corpora too.
        encode = _medcpt_batch_encoder()
        if encode is not None:
            self._emb = encode(texts)
            np.save(cache_file, self._emb)
            return self._emb
        # relay embedding fallback (only reached if torch/MedCPT unavailable)
        vectors = []
        batch = 32
        for i in range(0, len(texts), batch):
            group = texts[i:i + batch]
            key = "emb-batch-" + hashlib.sha256("\x00".join(group).encode("utf-8")).hexdigest()
            cached = cache_get("embed", key)
            if cached is not None:
                vectors.extend(cached)
                continue
            emb = embed_texts(group)
            cache_set("embed", key, emb)
            vectors.extend(emb)
        self._emb = np.asarray(vectors, dtype=np.float32)
        np.save(cache_file, self._emb)
        return self._emb

    def embed_query(self, query: str) -> np.ndarray:
        medcpt_file = INDEX_DIR / "medcpt-corpus-emb.npy"
        # MedCPT query encoder works locally for every corpus while the relay is blocked.
        encode_q = _medcpt_query_encoder()
        if encode_q is not None:
            return encode_q(query)
        key = "embq-" + query
        cached = cache_get("embed", key)
        if cached is not None:
            return np.asarray(cached, dtype=np.float32)
        emb = embed_texts([query])[0]
        cache_set("embed", key, emb)
        return np.asarray(emb, dtype=np.float32)

    # -- retrieval ----------------------------------------------------------
    def bm25_retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        scores = self.bm25().get_scores(tokenize(query))
        order = np.argsort(scores)[::-1][:k]
        return self._hits(order, scores)

    def dense_retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        q = self.embed_query(query)
        sims = _cosine(q, self.embeddings())
        order = np.argsort(sims)[::-1][:k]
        return self._hits(order, sims)

    def _hits(self, order: np.ndarray, scores: np.ndarray) -> list[RetrievalHit]:
        hits = []
        for rank, idx in enumerate(order):
            c = self.chunks[int(idx)]
            hits.append(RetrievalHit(
                chunk_id=c.chunk_id, doc_id=c.doc_id, text=c.text,
                score=float(scores[int(idx)]), rank=rank, source=c.source,
                version=c.version, timestamp=c.timestamp, retracted=c.retracted,
            ))
        return hits

    # -- hybrid: RRF fusion of BM25 + dense ---------------------------------
    def hybrid_retrieve(self, query: str, k: int, rrf_k: int = 60,
                        candidate_pool: int = 50) -> list[RetrievalHit]:
        bm = self.bm25_retrieve(query, candidate_pool)
        de = self.dense_retrieve(query, candidate_pool)
        fused = _rrf_fuse([bm, de], rrf_k)
        return fused[:k]

    def get(self, chunk_id: str) -> Chunk | None:
        return self._by_id.get(chunk_id)


def _rrf_fuse(rankings: list[list[RetrievalHit]], rrf_k: int = 60) -> list[RetrievalHit]:
    """Reciprocal rank fusion across multiple rankings (fixed k=60 per PACE)."""
    agg: dict[str, float] = {}
    proto: dict[str, RetrievalHit] = {}
    for ranking in rankings:
        for hit in ranking:
            agg[hit.chunk_id] = agg.get(hit.chunk_id, 0.0) + 1.0 / (rrf_k + hit.rank + 1)
            proto.setdefault(hit.chunk_id, hit)
    order = sorted(agg.items(), key=lambda kv: kv[1], reverse=True)
    out = []
    for rank, (cid, score) in enumerate(order):
        h = proto[cid]
        out.append(RetrievalHit(
            chunk_id=h.chunk_id, doc_id=h.doc_id, text=h.text, score=score,
            rank=rank, source=h.source, version=h.version,
            timestamp=h.timestamp, retracted=h.retracted,
        ))
    return out


# Cross-encoder reranker (fixed version) -------------------------------------

_RERANKER = None


def get_reranker():
    """Load the fixed BGE reranker lazily; None if unavailable."""
    global _RERANKER
    if _RERANKER is not None:
        return _RERANKER
    try:
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        import torch
        name = "BAAI/bge-reranker-v2-m3"
        tok = AutoTokenizer.from_pretrained(name)
        model = AutoModelForSequenceClassification.from_pretrained(name)
        model.eval()
        _RERANKER = (tok, model, torch)
        return _RERANKER
    except Exception:
        _RERANKER = None
        return None


def rerank(query: str, hits: list[RetrievalHit], top: int, *, required: bool = False) -> list[RetrievalHit]:
    """Cross-encoder rerank, optionally failing instead of falling back to the input order."""
    if not hits:
        return []
    loaded = get_reranker()
    if loaded is None:
        if required:
            raise RuntimeError("Required cross-encoder reranker is unavailable")
        return hits[:top]
    tok, model, torch = loaded
    pairs = [[query, h.text] for h in hits]
    try:
        with torch.no_grad():
            inputs = tok(pairs, padding=True, truncation=True, return_tensors="pt", max_length=512)
            scores = model(**inputs).logits.squeeze(-1).tolist()
        if not isinstance(scores, list):
            scores = [scores]
        scored = sorted(zip(hits, scores), key=lambda x: x[1], reverse=True)
        out = []
        for rank, (h, s) in enumerate(scored):
            out.append(RetrievalHit(
                chunk_id=h.chunk_id, doc_id=h.doc_id, text=h.text, score=float(s),
                rank=rank, source=h.source, version=h.version,
                timestamp=h.timestamp, retracted=h.retracted,
            ))
        return out[:top]
    except Exception:
        if required:
            raise
        return hits[:top]

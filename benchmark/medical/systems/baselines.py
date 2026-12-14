"""Retrieval baselines for the medical QA benchmark."""

from __future__ import annotations

import fcntl
from pathlib import Path

import numpy as np

from benchmark.medical.data_ops.datasets import QARecord
from benchmark.medical.retrievers.base import INDEX_DIR, CorpusIndex, RetrievalHit, rerank
from benchmark.medical.systems.base import RAGSystem


class BM25RAG(RAGSystem):
    NAME = "bm25"

    def retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        return self.index.bm25_retrieve(query, k)


class DenseRAG(RAGSystem):
    NAME = "dense"

    def retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        return self.index.dense_retrieve(query, k)


class HybridRAG(RAGSystem):
    NAME = "hybrid"
    REQUIRE_RERANKER: bool = False

    def retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        if k <= 0:
            return []
        candidates = self.index.hybrid_retrieve(query, 4 * k)
        return rerank(query, candidates, k, required=self.REQUIRE_RERANKER) or candidates[:k]


class MedCPTRAG(RAGSystem):
    NAME = "medcpt"
    _ARTICLE_BATCH_ROWS = 16
    _ARTICLE_CHECKPOINT_ROWS = 512

    def __init__(self, index: CorpusIndex):
        super().__init__(index)
        self.available = False
        self._article_embeddings: np.ndarray | None = None
        cache_root = Path.home() / ".cache" / "huggingface" / "hub"
        query_path = cache_root / "medcpt-query"
        article_path = cache_root / "medcpt-article"
        if not query_path.is_dir() or not article_path.is_dir():
            return

        try:
            import torch
            from transformers import AutoModel, AutoTokenizer

            def load(path: Path):
                tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
                model = AutoModel.from_pretrained(path, local_files_only=True).eval()
                return tokenizer, model

            query_encoder = load(query_path)
            article_encoder = load(article_path)
        except Exception:
            return

        self._torch = torch
        self._query_encoder = query_encoder
        self._article_encoder = article_encoder
        self.available = True

    def _encode(self, texts: list[str], encoder) -> np.ndarray:
        tokenizer, model = encoder
        torch = self._torch
        inputs = tokenizer(
            texts, padding=True, truncation=True, max_length=512, return_tensors="pt",
        )
        with torch.inference_mode():
            hidden = model(**inputs).last_hidden_state
            mask = inputs["attention_mask"].unsqueeze(-1)
            pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp_min(1)
            return torch.nn.functional.normalize(pooled, dim=1).float().cpu().numpy()

    def _embeddings(self, dim: int) -> np.ndarray:
        if self._article_embeddings is not None:
            return self._article_embeddings

        tag = self.index.cache_tag
        cache_file = INDEX_DIR / f"medcpt-emb-{tag}.npy"
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        with cache_file.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self._article_embeddings = self._load_or_build_articles(cache_file, dim)
            return self._article_embeddings

    def _load_or_build_articles(self, cache_file: Path, dim: int) -> np.ndarray:
        chunks = self.index.chunks
        shape = (len(chunks), dim)
        if cache_file.exists():
            try:
                cached = np.load(cache_file, mmap_mode="r", allow_pickle=False)
            except (OSError, ValueError):
                pass
            else:
                if cached.shape == shape and cached.dtype == np.float32:
                    return cached

        partial = cache_file.with_suffix(".partial.npy")
        progress = cache_file.with_suffix(".rows")
        start = 0
        if partial.exists() and progress.exists():
            start = int(progress.read_text(encoding="ascii"))
            embeddings = np.lib.format.open_memmap(partial, mode="r+")
            if embeddings.shape != shape or embeddings.dtype != np.float32 or not 0 <= start <= len(chunks):
                raise ValueError(f"Incompatible MedCPT index checkpoint: {partial}")
        else:
            progress.unlink(missing_ok=True)
            embeddings = np.lib.format.open_memmap(partial, mode="w+", dtype=np.float32, shape=shape)

        stride = self._ARTICLE_CHECKPOINT_ROWS
        batch = self._ARTICLE_BATCH_ROWS
        print(f"[medcpt-articles] {start}/{len(chunks)} rows in {partial.name}", flush=True)
        for begin in range(start, len(chunks), stride):
            end = min(begin + stride, len(chunks))
            for first in range(begin, end, batch):
                last = min(first + batch, end)
                embeddings[first:last] = self._encode([chunk.text for chunk in chunks[first:last]], self._article_encoder)
            embeddings.flush()
            temporary = progress.with_suffix(".rows.tmp")
            temporary.write_text(str(end), encoding="ascii")
            temporary.replace(progress)
            if end == len(chunks) or end % (stride * 16) == 0:
                print(f"[medcpt-articles] {end}/{len(chunks)} rows encoded", flush=True)
        del embeddings
        partial.replace(cache_file)
        progress.unlink(missing_ok=True)
        return np.load(cache_file, mmap_mode="r", allow_pickle=False)

    def retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        if k <= 0:
            return []
        if not self.available:
            return self.index.dense_retrieve(query, k)
        if not self.index.chunks:
            return []

        vector = self._encode([query], self._query_encoder)[0]
        scores = self._embeddings(vector.size) @ vector
        order = np.argsort(-scores, kind="stable")[:k]
        return self.index._hits(order, scores)


class MedRAGRAG(HybridRAG):
    NAME = "medrag"

    def mcq_prompt(self, record: QARecord, context_block: str) -> list[dict[str, str]]:
        messages = super().mcq_prompt(record, context_block)
        messages[0]["content"] = (
            "You are a medical expert. Analyze the question step by step using the provided "
            "medical knowledge snippets, then output only the single letter of the correct answer."
        )
        return messages


def build_baselines(index):
    return {
        "bm25": BM25RAG(index),
        "dense": DenseRAG(index),
        "hybrid": HybridRAG(index),
        "medcpt": MedCPTRAG(index),
        "medrag": MedRAGRAG(index),
    }

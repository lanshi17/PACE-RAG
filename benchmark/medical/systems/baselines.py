"""Retrieval baselines for the medical QA benchmark."""

from __future__ import annotations

import os
from pathlib import Path
from tempfile import NamedTemporaryFile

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

    def retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        if k <= 0:
            return []
        candidates = self.index.hybrid_retrieve(query, 4 * k)
        return rerank(query, candidates, k) or candidates[:k]


class MedCPTRAG(RAGSystem):
    NAME = "medcpt"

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

        chunks = self.index.chunks
        tag = getattr(self.index, "cache_tag", "base")
        cache_file = INDEX_DIR / f"medcpt-emb-{tag}.npy"
        shape = (len(chunks), dim)
        if cache_file.exists():
            try:
                cached = np.load(cache_file, mmap_mode="r", allow_pickle=False)
            except (OSError, ValueError):
                pass
            else:
                if cached.shape == shape and cached.dtype == np.float32:
                    self._article_embeddings = cached
                    return cached

        embeddings = np.empty(shape, dtype=np.float32)
        for start in range(0, len(chunks), 16):
            stop = min(start + 16, len(chunks))
            embeddings[start:stop] = self._encode(
                [chunks[i].text for i in range(start, stop)], self._article_encoder,
            )

        cache_file.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=cache_file.parent, delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            with tmp_path.open("wb") as stream:
                np.save(stream, embeddings)
            os.replace(tmp_path, cache_file)
        finally:
            tmp_path.unlink(missing_ok=True)

        self._article_embeddings = embeddings
        return embeddings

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

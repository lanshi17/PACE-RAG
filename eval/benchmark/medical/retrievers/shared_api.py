"""Strict, provenance-keyed dense index for shared-API comparisons."""

from collections.abc import Callable
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

from benchmark.medical.infra import API_BASE, embed_texts
from benchmark.medical.retrievers.base import INDEX_DIR, CorpusIndex, RetrievalHit

MODEL = "text-embedding-3-large"
DIMENSIONS = 3072
_BATCH = 64


def _digest(value) -> str:
    return sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


class SharedAPIIndex(CorpusIndex):
    """Encode ordered corpus texts and queries with the same pinned API model."""

    def __init__(self, chunks, *, cache_tag: str, embedder: Callable[[list[str]], list[list[float]]] | None = None):
        self._embedder = embedder
        fingerprint = sha256()
        for chunk in chunks:
            fingerprint.update(bytes.fromhex(_digest((chunk.chunk_id, chunk.text))))
        self.corpus_fingerprint = fingerprint.hexdigest()
        super().__init__(chunks, cache_tag=f"{cache_tag}-{self.corpus_fingerprint}")
        self._batch_dir = INDEX_DIR / "shared-api-v1" / _digest((API_BASE, MODEL, DIMENSIONS))
        self._queries: dict[str, np.ndarray] = {}

    def _encode_batch(self, texts: list[str]) -> np.ndarray:
        path = self._batch_dir / f"{_digest(texts)}.npy"
        if path.exists():
            result = np.load(path, allow_pickle=False)
        else:
            vectors = self._embedder(texts) if self._embedder is not None else embed_texts(texts, model=MODEL, retries=1)
            result = np.asarray(vectors, dtype=np.float32)
        if result.shape != (len(texts), DIMENSIONS) or result.dtype != np.float32:
            raise ValueError(f"{MODEL} embedding batch has unexpected shape or dtype: {result.shape} {result.dtype}")
        norms = np.linalg.norm(result, axis=1)
        if not np.all(np.isfinite(norms) & (norms > 0)):
            raise ValueError(f"{MODEL} embedding batch has invalid vector norms")
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                tmp = Path(stream.name)
                try:
                    np.save(stream, result, allow_pickle=False)
                    stream.flush()
                    tmp.replace(path)
                finally:
                    tmp.unlink(missing_ok=True)
        result /= norms[:, None]
        return result

    def embeddings(self) -> np.ndarray:
        if self._emb is None:
            matrix = np.empty((len(self.chunks), DIMENSIONS), dtype=np.float32)
            for start in range(0, len(self.chunks), _BATCH):
                batch = self.chunks[start:start + _BATCH]
                matrix[start:start + len(batch)] = self._encode_batch([chunk.text for chunk in batch])
            self._emb = matrix
        return self._emb

    def prepare_queries(self, queries) -> None:
        pending = [query for query in dict.fromkeys(queries) if query not in self._queries]
        for start in range(0, len(pending), _BATCH):
            batch = pending[start:start + _BATCH]
            self._queries.update(zip(batch, self._encode_batch(batch), strict=True))

    def embed_query(self, query: str) -> np.ndarray:
        self.prepare_queries([query])
        return self._queries[query]

    def dense_retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        scores = self.embeddings() @ self.embed_query(query)
        order = np.argsort(-scores, kind="stable")[:k]
        return self._hits(order, scores)

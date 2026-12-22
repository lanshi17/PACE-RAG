"""Run the vendored PathRAG engine on PACE's medical chunks, not a surrogate graph."""

from __future__ import annotations

from contextlib import contextmanager
import asyncio
from hashlib import md5, sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np

from benchmark.baseline.pathrag_client.dependency import ensure_pathrag_import_path
from benchmark.baseline.pathrag_client.event_loop import EventLoopRunner

ensure_pathrag_import_path()
from PathRAG import PathRAG, QueryParam  # noqa: E402
from PathRAG.utils import EmbeddingFunc  # noqa: E402

from benchmark.baseline.pathrag_client.client import _parse_query_context  # noqa: E402
from benchmark.medical.infra import AsyncLLM, COMPLETION_MODEL, CONTEXT_BUDGET_TOKENS, TEMPERATURE, cache_get, cache_set
from benchmark.medical.retrievers.base import RetrievalHit
from benchmark.medical.retrievers.shared_api import DIMENSIONS, MODEL, SharedAPIIndex
from benchmark.medical.systems.base import RAGSystem
from benchmark.medical.systems.context import evidence_encoder

_SOURCE = re.compile(r"^SOURCE_ID: ([^\s,]+)(?:\s|$)")
_DOC_KEY = re.compile(r"^doc-([0-9a-f]{32})$")


class NativePathRAG(RAGSystem):
    NAME = "pathrag"

    def __init__(self, index: SharedAPIIndex, engine, event_loop: EventLoopRunner):
        super().__init__(index)
        self._engine = engine
        self._event_loop = event_loop

    def retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        if k <= 0:
            return []
        context = self._event_loop.run(self._engine.aquery(query, param=QueryParam(
            mode="hybrid", top_k=k, only_need_context=True, max_token_for_text_unit=CONTEXT_BUDGET_TOKENS,
        )))
        text = context if isinstance(context, str) else ""
        rows = _parse_query_context(text).get("sources", [])
        hits = []
        seen = set()
        for row in rows:
            match = _SOURCE.match(row.get("content", ""))
            if match is None:
                raise ValueError("PathRAG returned a source without a medical chunk ID")
            chunk_id = match[1]
            if chunk_id in seen:
                continue
            chunk = self.index.get(chunk_id)
            if chunk is None:
                raise ValueError(f"PathRAG returned a source outside the pinned corpus: {chunk_id}")
            seen.add(chunk_id)
            # PathRAG exposes source order but no source similarity score.
            hits.append(RetrievalHit(chunk_id=chunk.chunk_id, doc_id=chunk.doc_id, text=chunk.text,
                                     source=chunk.source, rank=len(hits), score=0., version=chunk.version,
                                     timestamp=chunk.timestamp, retracted=chunk.retracted))
            if len(hits) == k:
                break
        return hits


def _engine(working_dir: Path, relay: AsyncLLM, scope: str) -> PathRAG:
    async def complete(prompt, system_prompt=None, history_messages=None, **_) -> str:
        messages: list[dict[str, str]] = []
        if isinstance(history_messages, list):
            for message in history_messages:
                if isinstance(message, dict):
                    role = message.get("role")
                    content = message.get("content")
                    if isinstance(role, str) and isinstance(content, str):
                        messages.append({"role": role, "content": content})
        if system_prompt:
            messages.insert(0, {"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        key = json.dumps((scope, COMPLETION_MODEL, messages), ensure_ascii=False)
        answer = cache_get("pathrag_native_chat", key)
        if answer is None:
            import httpx
            for attempt in range(6):
                try:
                    answer = await relay.chat(messages, model=COMPLETION_MODEL, temperature=TEMPERATURE, max_tokens=8192)
                    if answer and answer.strip():
                        break
                except Exception:
                    if attempt == 5:
                        raise
                await asyncio.sleep(5 * (attempt + 1))
            if not answer or not answer.strip():
                raise RuntimeError("PathRAG received an empty completion")
            cache_set("pathrag_native_chat", key, answer)
        return answer

    async def embed(texts: list[str]) -> np.ndarray:
        keys = [sha256(text.encode("utf-8")).hexdigest() for text in texts]
        rows = [cache_get("pathrag_native_embed", key) for key in keys]
        missing = [i for i, row in enumerate(rows) if row is None]
        if missing:
            import httpx
            for attempt in range(6):
                try:
                    fresh = await relay.embed([texts[i] for i in missing], model=MODEL)
                    break
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code != 429 or attempt == 5:
                        raise
                    await asyncio.sleep(5 * (attempt + 1))
            if len(fresh) != len(missing):
                raise ValueError("PathRAG embedding response has the wrong length")
            for i, row in zip(missing, fresh, strict=True):
                rows[i] = row
                cache_set("pathrag_native_embed", keys[i], row)
        matrix = np.asarray(rows, dtype=np.float32)
        if matrix.shape != (len(texts), DIMENSIONS) or not np.isfinite(matrix).all():
            raise ValueError("PathRAG received malformed shared API vectors")
        return matrix

    return PathRAG(working_dir=str(working_dir), llm_model_func=complete, llm_model_name=COMPLETION_MODEL,
                   embedding_func=EmbeddingFunc(embedding_dim=DIMENSIONS, max_token_size=8192, func=embed),
                   llm_model_max_async=256, embedding_func_max_async=2,
                   chunk_token_size=CONTEXT_BUDGET_TOKENS, chunk_overlap_token_size=0)


def _load_engine(index: SharedAPIIndex, root: Path, event_loop: EventLoopRunner, relay: AsyncLLM, scope: str):
    directory = root / "pathrag_index"
    documents = [] if not directory.exists() else None
    encoder = evidence_encoder()
    expected = set()
    for chunk in index.chunks:
        # PathRAG serializes sources as CSV text. Keep the identity on the
        # same physical line: an unquoted newline otherwise corrupts the row.
        doc = f"SOURCE_ID: {chunk.chunk_id} {chunk.text.strip()}"
        expected.add(f"doc-{md5(doc.encode()).hexdigest()}")
        if documents is not None:
            if len(encoder.encode_ordinary(doc)) > CONTEXT_BUDGET_TOKENS:
                raise ValueError(f"PathRAG source does not fit a single native text unit: {chunk.chunk_id}")
            documents.append(doc)
        if _DOC_KEY.fullmatch(f"doc-{md5(doc.encode()).hexdigest()}") is None:
            raise ValueError(f"Invalid PathRAG document key: {chunk.chunk_id}")
    if not expected:
        raise ValueError("PathRAG needs medical source chunks")

    async def open_checked(path: Path, *, build: bool):
        engine = _engine(path, relay, scope)
        if build:
            await engine.ainsert(documents)
        stored = set(await engine.full_docs.all_keys())
        if stored != expected:
            raise RuntimeError(f"Incomplete PathRAG index: {len(stored & expected)}/{len(expected)} medical documents")
        return engine

    if documents is not None:
        # Do not promote stores that PathRAG flushed after an interrupted ingestion.
        with TemporaryDirectory(dir=root, prefix="pathrag-build-") as temporary:
            path = Path(temporary) / "index"
            event_loop.run(open_checked(path, build=True))
            path.replace(directory)
    return event_loop.run(open_checked(directory, build=False))


@contextmanager
def native_pathrag(index: SharedAPIIndex, root: Path):
    event_loop = EventLoopRunner()
    relay = AsyncLLM(concurrency=256)
    try:
        yield NativePathRAG(index, _load_engine(index, root, event_loop, relay, root.name), event_loop)
    finally:
        try:
            event_loop.run(relay.close())
        finally:
            event_loop.close()

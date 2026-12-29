"""Shared infrastructure: LLM/embedding clients, async concurrency, disk cache.

All systems and evaluations route model access through here so that the
unified experimental controls (single LLM API, single embedding API,
temperature 0, fixed reranker) are enforced in one place.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Iterable

import httpx

REPO_ROOT = Path(__file__).resolve().parents[4]
ENV_PATH = REPO_ROOT / "eval" / "src" / "benchmark" / ".env"
CACHE_ROOT = REPO_ROOT / "eval" / "src" / "benchmark" / "medical" / "results" / "_cache"

# Unified experimental controls (final matrix).
CONTEXT_BUDGET_TOKENS = 8192
TEMPERATURE = 0.0
TOP_KS = (5, 10, 20)
RERANKER_MODEL = "bge-reranker-v2-m3"  # fixed version; local cross-encoder
EMBEDDING_DIM = 3072


def load_env(path: Path = ENV_PATH) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        env[key.strip()] = value.strip()
    return env


_ENV = load_env()
API_BASE = _ENV.get("OPENAI_API_BASE") or _ENV.get("RAG_API_BASE") or ""
API_KEY = _ENV.get("OPENAI_API_KEY") or _ENV.get("RAG_API_KEY") or ""
COMPLETION_MODEL = _ENV.get("RAG_COMPLETION_MODEL", "gpt-6-luna:stable")
EMBEDDING_MODEL = _ENV.get("RAG_EMBEDDING_MODEL", "text-embedding-3-large")
JUDGE_MODEL = _ENV.get("JUDGE_COMPLETION_MODEL", COMPLETION_MODEL)

_TIMEOUT = httpx.Timeout(120.0, connect=30.0)


def _client() -> httpx.Client:
    return httpx.Client(timeout=_TIMEOUT)


def chat_completion(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    temperature: float = TEMPERATURE,
    max_tokens: int = 8192,
    retries: int = 4,
) -> str:
    """Synchronous chat completion with backoff; returns assistant content."""
    payload = {
        "model": model or COMPLETION_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {"Authorization": f"Bearer {API_KEY}"}
    delay = 2.0
    for attempt in range(retries):
        try:
            with _client() as client:
                resp = client.post(f"{API_BASE}/chat/completions", json=payload, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                return data["choices"][0]["message"].get("content") or ""
            if resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(delay)
                delay = min(delay * 2, 30)
                continue
            raise RuntimeError(f"chat completion HTTP {resp.status_code}: {resp.text[:200]}")
        except (httpx.HTTPError, KeyError, IndexError):
            if attempt == retries - 1:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 30)
    return ""


async def achat_completion(
    messages: list[dict[str, str]],
    *,
    client: httpx.AsyncClient,
    model: str | None = None,
    temperature: float = TEMPERATURE,
    max_tokens: int = 8192,
    retries: int = 4,
) -> str:
    payload = {
        "model": model or COMPLETION_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {"Authorization": f"Bearer {API_KEY}"}
    delay = 2.0
    for attempt in range(retries):
        try:
            resp = await client.post(f"{API_BASE}/chat/completions", json=payload, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                return data["choices"][0]["message"].get("content") or ""
            if resp.status_code in (429, 500, 502, 503, 504):
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)
                continue
            raise RuntimeError(f"chat completion HTTP {resp.status_code}: {resp.text[:200]}")
        except (httpx.HTTPError, KeyError, IndexError):
            if attempt == retries - 1:
                raise
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)
    return ""


def embed_texts(texts: list[str], *, model: str | None = None, retries: int = 5) -> list[list[float]]:
    """Embed a batch of texts (single request), with backoff on rate limits."""
    payload = {"model": model or EMBEDDING_MODEL, "input": texts}
    headers = {"Authorization": f"Bearer {API_KEY}"}
    delay = 3.0
    for attempt in range(retries):
        try:
            with _client() as client:
                resp = client.post(f"{API_BASE}/embeddings", json=payload, headers=headers)
            if resp.status_code == 200:
                data = resp.json()["data"]
                data.sort(key=lambda d: d["index"])
                return [d["embedding"] for d in data]
            if resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(delay)
                delay = min(delay * 1.7, 40)
                continue
            resp.raise_for_status()
        except httpx.HTTPError:
            if attempt == retries - 1:
                raise
            time.sleep(delay)
            delay = min(delay * 1.7, 40)
    raise RuntimeError("embed_texts exhausted retries")

async def aembed_texts(
    texts: list[str], *, client: httpx.AsyncClient, model: str | None = None
) -> list[list[float]]:
    payload = {"model": model or EMBEDDING_MODEL, "input": texts}
    headers = {"Authorization": f"Bearer {API_KEY}"}
    resp = await client.post(f"{API_BASE}/embeddings", json=payload, headers=headers)
    resp.raise_for_status()
    data = resp.json()["data"]
    data.sort(key=lambda d: d["index"])
    return [d["embedding"] for d in data]


# ---------------------------------------------------------------------------
# Disk cache for embeddings and generations. Keyed by content hash so repeats
# and ablations never recompute identical calls.
# ---------------------------------------------------------------------------

def _cache_path(kind: str, key: str) -> Path:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    d = CACHE_ROOT / kind / digest[:2]
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{digest}.json"


def cache_get(kind: str, key: str) -> Any | None:
    p = _cache_path(kind, key)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
    return None


def cache_set(kind: str, key: str, value: Any) -> None:
    p = _cache_path(kind, key)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


# Async batch runner with bounded concurrency --------------------------------

async def run_batched(
    items: Iterable[Any],
    worker,
    *,
    concurrency: int = 32,
) -> list[Any]:
    """Run async ``worker(item)`` over items with bounded concurrency, ordered."""
    items = list(items)
    results: list[Any] = [None] * len(items)
    sem = asyncio.Semaphore(concurrency)

    async def _one(i: int, item: Any) -> None:
        async with sem:
            results[i] = await worker(item)

    await asyncio.gather(*(_one(i, it) for i, it in enumerate(items)))
    return results


class AsyncLLM:
    """Shared async client holder so connections are reused across a run."""

    def __init__(self, concurrency: int = 32):
        self._client = httpx.AsyncClient(timeout=_TIMEOUT, limits=httpx.Limits(max_connections=concurrency * 2))

    @property
    def client(self) -> httpx.AsyncClient:
        return self._client

    async def close(self) -> None:
        await self._client.aclose()

    async def chat(self, messages: list[dict[str, str]], **kw: Any) -> str:
        return await achat_completion(messages, client=self._client, **kw)

    async def embed(self, texts: list[str], **kw: Any) -> list[list[float]]:
        return await aembed_texts(texts, client=self._client, **kw)


def count_tokens(text: str) -> int:
    """Cheap token estimate: ~4 chars/token, sufficient for budget packing."""
    return max(1, len(text) // 4)


def truncate_to_budget(text: str, budget_tokens: int) -> str:
    return text[: budget_tokens * 4]

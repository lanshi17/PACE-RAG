"""Validate or resume the frozen medical base embedding cache without generating QA."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
import fcntl
import json
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic, sleep
from typing import TypedDict

import httpx
import numpy as np

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.infra import API_BASE, API_KEY
from benchmark.medical.retrievers.shared_api import DIMENSIONS, MODEL, SharedAPIIndex, _BATCH, _digest

_FROZEN_FINGERPRINT = "797912f510254325c6fae8807e315c92af644d828a49c4d1b92a2b51bdabaac4"
_MAX_CALLS = 314


class WarmResult(TypedDict):
    corpus_fingerprint: str
    target_vectors: int
    cached_vectors_before: int
    cached_vectors: int
    uncached_unique_batches: int
    request_limit: int
    min_interval_seconds: float
    requests_sent: int
    successful_responses: int
    responses_with_usage: int
    reported_embedding_tokens: int
    stop_http_status: int | None
    status: str


def _validate(vectors: np.ndarray, n: int) -> None:
    if vectors.shape != (n, DIMENSIONS) or vectors.dtype != np.float32:
        raise ValueError("Unexpected embedding batch shape or dtype")
    norms = np.linalg.norm(vectors, axis=1)
    if not np.all(np.isfinite(norms) & (norms > 0)):
        raise ValueError("Invalid embedding vector norms")


def _save(path: Path, vectors: np.ndarray) -> None:
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            np.save(stream, vectors, allow_pickle=False)
            stream.flush()
            path.hardlink_to(tmp)
        finally:
            tmp.unlink(missing_ok=True)


def _warm(index: SharedAPIIndex, *, limit: int, client: httpx.Client | None, endpoint: str, token: str,
          min_interval_seconds: float = 0) -> WarmResult:
    batches = []
    for start in range(0, len(index.chunks), _BATCH):
        texts = [chunk.text for chunk in index.chunks[start:start + _BATCH]]
        batches.append((index._batch_dir / f"{_digest(texts)}.npy", texts))
    cached = 0
    pending = {}
    for path, texts in batches:
        if path.exists():
            _validate(np.load(path, allow_pickle=False), len(texts))
            cached += len(texts)
        else:
            pending.setdefault(path, (texts, 0))
            pending[path] = (texts, pending[path][1] + len(texts))
    result = WarmResult(corpus_fingerprint=index.corpus_fingerprint, target_vectors=len(index.chunks), cached_vectors_before=cached,
                  cached_vectors=cached, uncached_unique_batches=len(pending), request_limit=limit, requests_sent=0,
                  min_interval_seconds=min_interval_seconds,
                  successful_responses=0, responses_with_usage=0, reported_embedding_tokens=0,
                  stop_http_status=None, status="complete" if not pending else "planned")
    if limit == 0 or not pending:
        return result
    assert client is not None
    result["status"] = "request_limit_reached"
    next_request = 0.0
    for path, (texts, represented_rows) in pending.items():
        if result["requests_sent"] == limit:
            break
        delay = next_request - monotonic()
        if delay > 0:
            sleep(delay)
        next_request = monotonic() + min_interval_seconds
        result["requests_sent"] += 1
        try:
            response = client.post(f"{endpoint}/embeddings", headers={"Authorization": f"Bearer {token}"},
                                   json={"model": MODEL, "input": texts})
            response.raise_for_status()
            result["successful_responses"] += 1
            body = response.json()
            usage = (body.get("usage") or {}).get("total_tokens")
            if type(usage) is int and usage >= 0:
                result["responses_with_usage"] += 1
                result["reported_embedding_tokens"] += usage
            entries = sorted(body["data"], key=lambda entry: entry["index"])
            if body.get("model") != MODEL or [entry["index"] for entry in entries] != list(range(len(texts))):
                raise ValueError("Embedding response model or row indices differ from request")
            vectors = np.asarray([entry["embedding"] for entry in entries], dtype=np.float32)
            _validate(vectors, len(texts))
            _save(path, vectors)
        except httpx.HTTPError as exc:
            result["status"] = "stopped_http_or_transport"
            if isinstance(exc, httpx.HTTPStatusError):
                result["stop_http_status"] = exc.response.status_code
            break
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            result["status"] = "stopped_response_or_cache_error"
            break
        result["cached_vectors"] += represented_rows
        result["uncached_unique_batches"] -= 1
    if result["cached_vectors"] == len(index.chunks):
        result["status"] = "complete"
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-requests", type=int, default=0, help="Hard API request cap; default 0 is offline validation only")
    parser.add_argument("--min-interval-seconds", type=float, default=30, help="Minimum start-to-start interval between requests")
    args = parser.parse_args()
    if not 0 <= args.max_requests <= _MAX_CALLS:
        parser.error(f"--max-requests must be between 0 and {_MAX_CALLS}")
    if not isfinite(args.min_interval_seconds) or args.min_interval_seconds < 0:
        parser.error("--min-interval-seconds must be finite and nonnegative")
    index = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if index.corpus_fingerprint != _FROZEN_FINGERPRINT:
        parser.exit(2, "Medical base corpus differs from the frozen benchmark.\n")
    if args.max_requests == 0:
        lock_context = nullcontext(None)
        client_context = nullcontext(None)
    else:
        if not API_BASE or not API_KEY:
            parser.exit(2, "Shared embedding API configuration is missing.\n")
        index._batch_dir.mkdir(parents=True, exist_ok=True)
        lock_context = (index._batch_dir / f"{index.corpus_fingerprint}.authorized-base.lock").open("a")
        client_context = httpx.Client(timeout=httpx.Timeout(120, connect=30), follow_redirects=False,
                                      transport=httpx.HTTPTransport(retries=0))
    with lock_context as lock, client_context as client:
        if lock is not None:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = _warm(index, limit=args.max_requests, client=client, endpoint=API_BASE, token=API_KEY,
                       min_interval_seconds=args.min_interval_seconds)
    print(json.dumps(result, indent=2), flush=True)
    if result["status"].startswith("stopped_"):
        raise SystemExit(2)


if __name__ == "__main__":
    main()

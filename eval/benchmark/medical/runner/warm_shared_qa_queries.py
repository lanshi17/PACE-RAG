"""Plan or warm exact shared E1/E3 direct-query cache keys; no generation."""

import argparse
import fcntl
import json
from pathlib import Path

import httpx
import numpy as np

from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.data_ops.multihop_dataset import load_multihop_custom
from benchmark.medical.infra import API_BASE, API_KEY
from benchmark.medical.retrievers.shared_api import MODEL, SharedAPIIndex, _BATCH, _digest
from benchmark.medical.runner.run_bounded_e5 import _Models, _Stopped
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT, _save, _validate


def _key(directory: Path, texts: list[str]) -> Path:
    return directory / f"{_digest(texts)}.npy"


def _schedule(directory: Path, scopes: dict[str, set[str]]) -> tuple[dict, list[list[str]]]:
    missing = sorted(query for query in set().union(*scopes.values()) if not _key(directory, [query]).is_file())
    missing_set = set(missing)
    batches = [missing[start:start + _BATCH] for start in range(0, len(missing), _BATCH)]
    absent = sum(not _key(directory, batch).is_file() for batch in batches)
    return {
        "embedding_model": MODEL, "plan_fingerprint": _digest((directory.name, batches)),
        "scopes": {name: {"unique_queries": len(queries), "missing_singletons": len(queries & missing_set)}
                   for name, queries in scopes.items()},
        "missing_unique_queries": len(missing), "planned_batches": len(batches),
        "uncached_embedding_requests": absent,
        "scope": "Exact direct E1/E3 query texts only; no corpus, follow-up queries or generation.",
    }, batches


def _populate(directory: Path, batches: list[list[str]], models: _Models) -> int:
    saved = 0
    for batch in batches:
        path = _key(directory, batch)
        cached = path.is_file()
        vectors = np.load(path, allow_pickle=False) if cached else np.asarray(models.embed(batch), dtype=np.float32)
        _validate(vectors, len(batch))
        if not cached:
            _save(path, vectors)
        if len(batch) == 1:
            saved += not cached
            continue
        for row, query in enumerate(batch):
            singleton = _key(directory, [query])
            if singleton.is_file():
                _validate(np.load(singleton, allow_pickle=False), 1)
                continue
            _save(singleton, vectors[row:row + 1])
            saved += 1
    return saved


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-requests", type=int, default=0, help="Authorized cap; default 0 only prints the plan")
    parser.add_argument("--expect-plan", help="Exact plan_fingerprint from the offline plan")
    args = parser.parse_args()
    if args.max_requests < 0 or (args.max_requests > 0 and not args.expect_plan):
        parser.error("A positive --max-requests requires --expect-plan")
    scopes = {
        "mirage": {r.question for records in load_mirage().values() for r in records},
        "medhopqa": {r.question for r in load_medhopqa()},
        "multihop_custom": {r["question"] for r in load_multihop_custom()},
    }
    directory = SharedAPIIndex([], cache_tag="medical-qa-queries")._batch_dir
    plan, _ = _schedule(directory, scopes)
    if args.max_requests == 0:
        print(json.dumps(plan, indent=2))
        return
    if not API_BASE or not API_KEY:
        parser.exit(2, "Shared embedding API configuration is missing.\n")
    directory.mkdir(parents=True, exist_ok=True)
    lock_path = directory / f"{_FROZEN_FINGERPRINT}.authorized-base.lock"
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan, batches = _schedule(directory, scopes)
        if plan["plan_fingerprint"] != args.expect_plan or plan["uncached_embedding_requests"] > args.max_requests:
            parser.exit(2, "The current direct-query plan differs from the approved plan or exceeds the cap.\n")
        with httpx.Client(headers={"Authorization": f"Bearer {API_KEY}"}, timeout=httpx.Timeout(120, connect=30),
                          follow_redirects=False, transport=httpx.HTTPTransport(retries=0)) as client:
            models = _Models(client, limits={"embeddings": args.max_requests, "chat/completions": 0})
            result: dict = {"status": "stopped_cache_error"}
            try:
                result.update(status="complete", singleton_vectors_written=_populate(directory, batches, models))
            except _Stopped as exc:
                result.update(status="stopped", reason=exc.reason, stop_http_status=exc.http_status)
            finally:
                print(json.dumps({**plan, **result, **models.accounting()}, indent=2), flush=True)
    if result["status"] == "stopped":
        raise SystemExit(2)


if __name__ == "__main__":
    main()

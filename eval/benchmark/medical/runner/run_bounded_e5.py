"""Plan or run the five-system shared-API E5 panel with hard request caps."""

import argparse
from collections import Counter
import fcntl
import json
import os
from pathlib import Path
from time import monotonic, sleep

import httpx

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.evals.e5_conflict import build_conflict_corpus, eval_conflict
from benchmark.medical.infra import API_BASE, API_KEY, COMPLETION_MODEL, TEMPERATURE, TOP_KS
from benchmark.medical.retrievers.base import get_reranker
from benchmark.medical.retrievers.shared_api import MODEL, SharedAPIIndex, _BATCH, _digest
from benchmark.medical.runner.harness import RESULTS, GenerationRun
from benchmark.medical.runner.run_full import build_all_systems
from benchmark.medical.runner.run_shared_qa import REPEATS, _E5_SYSTEMS, _hash, _settings
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
from benchmark.medical.systems.context import evidence_encoder

_LIMITS = {"embeddings": 31, "chat/completions": 1350}
_EMBED_INTERVAL = 30


class _Stopped(RuntimeError):
    def __init__(self, operation: str, reason: str, http_status: int | None = None):
        super().__init__(f"{operation}: {reason}")
        self.operation = operation
        self.reason = reason
        self.http_status = http_status


class _Models:
    def __init__(self, client: httpx.Client, *, limits=None, embedding_interval: float = _EMBED_INTERVAL):
        self.client = client
        self.limits = _LIMITS if limits is None else limits
        self.embedding_interval = embedding_interval
        self.next_embedding = 0.0
        self.requests = Counter()
        self.usage_tokens = Counter()
        self.usage_responses = Counter()

    def _post(self, operation: str, payload: dict) -> dict:
        if self.requests[operation] >= self.limits[operation]:
            raise _Stopped(operation, "request_cap")
        if operation == "embeddings":
            delay = self.next_embedding - monotonic()
            if delay > 0:
                sleep(delay)
            self.next_embedding = monotonic() + self.embedding_interval
        self.requests[operation] += 1
        try:
            response = self.client.post(f"{API_BASE}/{operation}", json=payload)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise _Stopped(operation, "http_error", exc.response.status_code) from None
        except httpx.HTTPError:
            raise _Stopped(operation, "transport_error") from None
        except ValueError:
            raise _Stopped(operation, "invalid_response") from None
        if not isinstance(body, dict):
            raise _Stopped(operation, "invalid_response")
        usage = body.get("usage")
        tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
        if type(tokens) is int and tokens >= 0:
            self.usage_tokens[operation] += tokens
            self.usage_responses[operation] += 1
        return body

    def embed(self, texts: list[str]) -> list[list[float]]:
        body = self._post("embeddings", {"model": MODEL, "input": texts})
        try:
            entries = sorted(body["data"], key=lambda row: row["index"])
            if body.get("model") != MODEL or any(type(row["index"]) is not int for row in entries):
                raise ValueError
            if [row["index"] for row in entries] != list(range(len(texts))):
                raise ValueError
            return [row["embedding"] for row in entries]
        except (KeyError, TypeError, ValueError):
            raise _Stopped("embeddings", "invalid_response") from None

    def complete(self, messages: list[dict[str, str]], *, max_tokens: int = 8192) -> str:
        operation = "chat/completions"
        body = self._post(operation, {"model": COMPLETION_MODEL, "messages": messages,
                                      "temperature": TEMPERATURE, "max_tokens": max_tokens})
        try:
            choice = body["choices"][0]
            message = choice["message"]
            if choice["finish_reason"] == "content_filter" or message.get("refusal"):
                raise _Stopped(operation, "provider_filter")
            text = message.get("content")
            if choice["finish_reason"] != "stop" or not isinstance(text, str) or not text.strip():
                raise ValueError
            return text
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            raise _Stopped(operation, "invalid_or_incomplete_response") from None

    def accounting(self) -> dict:
        return {"requests": {op: self.requests[op] for op in self.limits},
                "reported_usage_tokens": {op: self.usage_tokens[op] for op in self.limits},
                "responses_reporting_usage": {op: self.usage_responses[op] for op in self.limits}}


def _plan(index: SharedAPIIndex, stems: list[str]) -> dict:
    keys = {_digest([chunk.text for chunk in index.chunks[start:start + _BATCH]])
            for start in range(0, len(index.chunks), _BATCH)}
    keys.update(_digest([stem]) for stem in stems)
    scheduled = len(_E5_SYSTEMS) * len(TOP_KS) * REPEATS * len(stems)
    if len(keys) > _LIMITS["embeddings"] or scheduled != _LIMITS["chat/completions"]:
        raise RuntimeError("The E5 schedule differs from the authorized request envelope")
    return {"systems": _E5_SYSTEMS, "top_ks": TOP_KS, "repeats": REPEATS,
            "questions": len(stems), "snapshot_fingerprint": index.corpus_fingerprint,
            "uncached_embedding_keys": sum(not (index._batch_dir / f"{key}.npy").is_file() for key in keys),
            "scheduled_attempts": scheduled, "request_limits": _LIMITS}


def _panel(index: SharedAPIIndex, stems: list[str], run: GenerationRun, models: _Models) -> dict:
    systems = build_all_systems(index)
    if get_reranker() is None:
        raise RuntimeError("E5 requires the fixed BGE cross-encoder")
    systems["medrag"].REQUIRE_RERANKER = True
    index.embeddings()
    for query in dict.fromkeys(stems):
        index.embed_query(query)
    return eval_conflict({name: systems[name] for name in _E5_SYSTEMS}, concurrency=1,
                         ks=TOP_KS, repeats=REPEATS, run=run, shared_index=index, complete=models.complete)


def _run(root: Path, protocol: dict, corpus: dict, stems: list[str], models: _Models) -> str:
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".generation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = root / "protocol.json"
        if manifest.exists():
            if _hash(json.loads(manifest.read_text(encoding="utf-8"))) != root.name:
                raise ValueError("Existing E5 protocol manifest differs from its namespace")
        else:
            with manifest.open("x", encoding="utf-8") as stream:
                json.dump(protocol, stream, indent=2, sort_keys=True)
                stream.write("\n")
        output = root / "e5" / "generation"
        if (output / "e5_summary.json").exists():
            if not (output / "e5_raw.jsonl").is_file():
                raise RuntimeError("E5 summary exists without its raw attempts")
            return "already_published"
        if (output / "e5_raw.jsonl").exists():
            raise RuntimeError("Refusing to replace existing E5 raw attempts without a summary")
        index = SharedAPIIndex(corpus["chunks"], cache_tag="medical-e5", embedder=models.embed)
        _panel(index, stems, GenerationRun(root), models)
        # No user-facing result until the evaluator wrote both files in the same final pass.
        assert (output / "e5_summary.json").is_file() and (output / "e5_raw.jsonl").is_file()
        return "complete"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Send authorized requests; default is offline preflight")
    args = parser.parse_args()
    corpus = build_conflict_corpus()
    stems = [row["question"] for row in corpus["questions"]]
    index = SharedAPIIndex(corpus["chunks"], cache_tag="medical-e5")
    if not args.execute:
        print(json.dumps(_plan(index, stems), indent=2))
        return
    if not API_BASE or not API_KEY:
        parser.exit(2, "Shared model API configuration is missing.\n")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    evidence_encoder()
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if base.corpus_fingerprint != _FROZEN_FINGERPRINT:
        parser.exit(2, "Medical base corpus differs from the frozen benchmark.\n")
    plan = _plan(index, stems)
    protocol = {**_settings(base, {**load_mirage(), "medhopqa": load_medhopqa()}),
                "scope": "bounded_e5", "controlled_snapshot": plan["snapshot_fingerprint"],
                "systems": _E5_SYSTEMS, "transport_policy": "serial, zero retries, stop at first error"}
    root = RESULTS / "shared_api_qa" / _hash(protocol)
    base._batch_dir.mkdir(parents=True, exist_ok=True)
    base_lock = base._batch_dir / f"{base.corpus_fingerprint}.authorized-base.lock"
    print(f"[bounded-e5] waiting on authorized base lock; output {root}", flush=True)
    with base_lock.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        print("[bounded-e5] base lock acquired", flush=True)
        with httpx.Client(headers={"Authorization": f"Bearer {API_KEY}"},
                          timeout=httpx.Timeout(120, connect=30), follow_redirects=False,
                          transport=httpx.HTTPTransport(retries=0)) as client:
            models = _Models(client)
            record: dict[str, str | int | None] = {"status": "stopped_local_error", "protocol": root.name}
            try:
                record["status"] = _run(root, protocol, corpus, stems, models)
            except _Stopped as exc:
                record.update(status="stopped", operation=exc.operation, reason=exc.reason, http_status=exc.http_status)
            finally:
                print(json.dumps({**record, **models.accounting()}), flush=True)
    if record["status"] == "stopped":
        raise SystemExit(2)


if __name__ == "__main__":
    main()

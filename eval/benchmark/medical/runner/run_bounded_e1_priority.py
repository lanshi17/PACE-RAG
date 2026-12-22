"""Bounded E1 MedQA top-5 priority runner under the authorized 9,000-call envelope."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
import fcntl
import json
import os
from pathlib import Path
import threading
from typing import Any

import httpx

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.evals.e1_qa import summarize_e1
from benchmark.medical.infra import API_BASE, API_KEY, COMPLETION_MODEL, TEMPERATURE, cache_get, cache_set
from benchmark.medical.retrievers.base import RetrievalHit, get_reranker
from benchmark.medical.retrievers.shared_api import SharedAPIIndex, _BATCH, _digest
from benchmark.medical.runner.harness import RESULTS, _gen_key, _record, _reusable, save_results
from benchmark.medical.runner.run_bounded_e5 import _Stopped
from benchmark.medical.runner.run_shared_qa import REPEATS, _hash, _settings
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
from benchmark.medical.systems.baselines import BM25RAG, DenseRAG, HybridRAG
from benchmark.medical.systems.ours import OursPACE

K = 5
PRIOR_GLOBAL_CHAT_REQUESTS = 3913
TOTAL_GLOBAL_CHAT_BUDGET = 11000
MAX_NEW_CHAT_REQUESTS = TOTAL_GLOBAL_CHAT_BUDGET - PRIOR_GLOBAL_CHAT_REQUESTS
PRIORITY_SYSTEMS = ("ours", "bm25", "dense", "hybrid")
WORKERS = 4


def _question_digest(question: str) -> str:
    return _hash({"question": question})


class _CachedHybridRAG(HybridRAG):
    """Hybrid baseline using prefetched deterministic top-5 hits."""

    def __init__(self, index: SharedAPIIndex, hits_by_question: dict[str, list[RetrievalHit]]):
        super().__init__(index)
        self._hits_by_question = hits_by_question
        self.REQUIRE_RERANKER = True

    def retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        if k != K or query not in self._hits_by_question:
            raise RuntimeError("Prefetched Hybrid hits are missing for the requested query")
        return self._hits_by_question[query]


def _load_hybrid_hits(path: Path, records: list[Any]) -> dict[str, list[RetrievalHit]]:
    by_qid = {r.qid: r for r in records}
    by_question: dict[str, list[RetrievalHit]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        record = by_qid.get(item.get("qid"))
        if record is None or item.get("question_sha256") != _question_digest(record.question):
            raise ValueError("Prefetched Hybrid hit file does not match MedQA questions")
        hits = [RetrievalHit(**hit) for hit in item.get("hits", [])]
        if len(hits) != K or [hit.rank for hit in hits] != list(range(K)):
            raise ValueError(f"Expected {K} ranked Hybrid hits for {record.qid}")
        if len({hit.chunk_id for hit in hits}) != K:
            raise ValueError("Duplicate Hybrid hit chunk IDs")
        by_question[record.question] = hits
    if len(by_question) != len(records) or set(by_question) != {r.question for r in records}:
        raise ValueError("Prefetched Hybrid hits do not cover all MedQA questions")
    return by_question


def _protocol(base: SharedAPIIndex) -> dict:
    questions = {**load_mirage(), "medhopqa": load_medhopqa()}
    return _settings(base, questions)


def _root(protocol: dict) -> Path:
    return RESULTS / "shared_api_qa" / _hash(protocol)


def _plan(base: SharedAPIIndex, protocol: dict) -> dict:
    questions = load_mirage()
    mirage = sum(len(records) for records in questions.values())
    missing = 0
    for start in range(0, len(base.chunks), _BATCH):
        texts = [chunk.text for chunk in base.chunks[start:start + _BATCH]]
        if not (base._batch_dir / f"{_digest(texts)}.npy").is_file():
            missing += 1
    for records in questions.values():
        for record in records:
            if not (base._batch_dir / f"{_digest([record.question])}.npy").is_file():
                missing += 1
    medqa = len(questions["medqa"])
    return {
        "protocol": _root(protocol).name,
        "scope": "E1 priority: Ours then BM25 on MedQA top-5, three repeats, shared API embedding",
        "systems": list(PRIORITY_SYSTEMS),
        "dataset": "medqa",
        "top_k": K,
        "repeats": REPEATS,
        "mirage_questions": mirage,
        "medqa_questions": medqa,
        "scheduled_medqa_slots": len(PRIORITY_SYSTEMS) * medqa * REPEATS,
        "prior_global_chat_requests": PRIOR_GLOBAL_CHAT_REQUESTS,
        "total_global_chat_budget": TOTAL_GLOBAL_CHAT_BUDGET,
        "max_new_chat_requests": MAX_NEW_CHAT_REQUESTS,
        "embedding_requests_allowed": 0,
        "missing_embedding_keys": missing,
        "preflight_ok": missing == 0 and _root(protocol).name == _hash(protocol),
    }


def _cache_key(base: SharedAPIIndex, system: str, record, k: int, repeat: int) -> str:
    return json.dumps(
        (base.corpus_fingerprint, record.dataset, _gen_key(system, record.qid, k, repeat)),
        ensure_ascii=False,
    )


class _ConcurrentModels:
    """Thread-safe single-attempt chat client with a hard shared request cap."""

    def __init__(self, *, limit: int, ledger_path: Path, transport: httpx.BaseTransport | None = None,
                 attempts_path: Path | None = None):
        self.limit = limit
        self.ledger_path = ledger_path
        self.attempts_path = attempts_path
        self._transport = transport
        self._headers = {"Authorization": f"Bearer {API_KEY}"}
        self._local = threading.local()
        self._clients: list[httpx.Client] = []
        self.requests = Counter()
        self.usage_tokens = Counter()
        self.usage_responses = Counter()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.error: _Stopped | None = None
        self.error_detail: str | None = None

    def _client(self) -> httpx.Client:
        client = getattr(self._local, "client", None)
        if client is None:
            client = httpx.Client(
                headers=self._headers,
                timeout=httpx.Timeout(120, connect=30),
                follow_redirects=False,
                transport=self._transport or httpx.HTTPTransport(retries=0),
            )
            self._local.client = client
            with self._lock:
                self._clients.append(client)
        return client

    def close(self) -> None:
        with self._lock:
            clients = list(self._clients)
            self._clients.clear()
        for client in clients:
            client.close()

    def stop(self, error: _Stopped | None = None) -> None:
        with self._lock:
            if error is not None and self.error is None:
                self.error = error
            self._stop.set()

    def complete(self, messages: list[dict[str, str]], *, max_tokens: int = 8192, allow_truncated: bool = False) -> str:
        with self._lock:
            if self._stop.is_set():
                raise _Stopped("chat/completions", "stopped_after_error")
            if self.requests["chat/completions"] >= self.limit:
                raise _Stopped("chat/completions", "request_cap")
            self.requests["chat/completions"] += 1
            seq = self.requests["chat/completions"]
            if self.attempts_path is not None:
                with self.attempts_path.open("a", encoding="utf-8") as attempts:
                    attempts.write(json.dumps({"seq": seq}) + "\n")
                    attempts.flush()
        error: _Stopped | None = None
        body: dict[str, Any] | None = None
        try:
            response = self._client().post(
                f"{API_BASE}/chat/completions",
                json={
                    "model": COMPLETION_MODEL,
                    "messages": messages,
                    "temperature": TEMPERATURE,
                    "max_tokens": max_tokens,
                },
            )
            response.raise_for_status()
            parsed = response.json()
            if not isinstance(parsed, dict):
                raise ValueError("non-object response")
            body = parsed
        except httpx.HTTPStatusError as exc:
            error = _Stopped("chat/completions", "http_error", exc.response.status_code)
            self.error_detail = exc.response.text[:1000]
        except httpx.HTTPError as exc:
            error = _Stopped("chat/completions", f"transport_error:{type(exc).__name__}")
        except ValueError:
            error = _Stopped("chat/completions", "invalid_response")
        if error is not None:
            with self._lock:
                if self.error is None:
                    self.error = error
                self._stop.set()
            raise error
        assert body is not None
        usage = body.get("usage")
        tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
        with self._lock:
            if type(tokens) is int and tokens >= 0:
                self.usage_tokens["chat/completions"] += tokens
                self.usage_responses["chat/completions"] += 1
            with self.ledger_path.open("a", encoding="utf-8") as ledger:
                ledger.write(json.dumps({
                    "seq": seq,
                    "requests_after": self.requests["chat/completions"],
                    "reported_usage_tokens": tokens if type(tokens) is int and tokens >= 0 else None,
                    "finish_reason": (body.get("choices") or [{}])[0].get("finish_reason"),
                }, ensure_ascii=False) + "\n")
                ledger.flush()
        try:
            choice = body["choices"][0]
            message = choice["message"]
            if choice["finish_reason"] == "content_filter" or message.get("refusal"):
                raise _Stopped("chat/completions", "provider_filter")
            text = message.get("content")
            if allow_truncated:
                if choice["finish_reason"] not in ("stop", "length") or (
                    text is not None and not isinstance(text, str)
                ):
                    raise ValueError("incomplete response")
                return text or ""
            if choice["finish_reason"] != "stop" or not isinstance(text, str) or not text.strip():
                raise ValueError("incomplete response")
            return text
        except _Stopped as exc:
            with self._lock:
                if self.error is None:
                    self.error = exc
                self._stop.set()
            raise
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            error = _Stopped("chat/completions", "invalid_or_incomplete_response")
            with self._lock:
                if self.error is None:
                    self.error = error
                self._stop.set()
            raise error

    def accounting(self) -> dict:
        with self._lock:
            return {
                "requests": {op: self.requests[op] for op in ("embeddings", "chat/completions")},
                "reported_usage_tokens": {op: self.usage_tokens[op] for op in ("embeddings", "chat/completions")},
                "responses_reporting_usage": {op: self.usage_responses[op] for op in ("embeddings", "chat/completions")},
            }


def _run(root: Path, protocol: dict, plan: dict, base: SharedAPIIndex,
         transport: httpx.BaseTransport | None = None,
         hybrid_hits_path: Path | None = None) -> dict:
    root.mkdir(parents=True, exist_ok=True)
    output = root / "e1"
    output.mkdir(parents=True, exist_ok=True)
    raw_path = output / "e1_raw.jsonl"
    status_path = output / "priority_status.json"
    ledger_path = output / "request_ledger.jsonl"

    merged: dict[tuple[str, str, str, int, int], dict[str, Any]] = {}
    if raw_path.exists():
        for line in raw_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                merged[(row["system"], row["dataset"], row["qid"], row["k"], row["repeat"])] = row

    prior: dict[str, Any] = {}
    if status_path.exists():
        prior = json.loads(status_path.read_text(encoding="utf-8"))
        prior_requests = int(prior["requests"].get("chat/completions", 0))
        prior_usage = int(prior["reported_usage_tokens"].get("chat/completions", 0))
        prior_responses = int(prior["responses_reporting_usage"].get("chat/completions", 0))
        prior_embeddings = int(prior["requests"].get("embeddings", 0))
        unrecorded_usage = int(prior.get("usage_unrecorded_requests", 0))
    else:
        # The predecessor serial run saved 75 Ours rows before being stopped. Its
        # rows each consumed one chat request; their usage tokens were not saved.
        prior_requests = len(merged)
        prior_usage = 0
        prior_responses = 0
        prior_embeddings = 0
        unrecorded_usage = len(merged)

    remaining = MAX_NEW_CHAT_REQUESTS - prior_requests
    if remaining <= 0:
        raise RuntimeError("The authorized 2,087-call new budget has already been consumed")
    if prior_embeddings:
        raise RuntimeError("The E1 priority runner must not send embedding requests")

    with (root / ".generation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = root / "protocol.json"
        if manifest.exists():
            if _hash(json.loads(manifest.read_text(encoding="utf-8"))) != root.name:
                raise ValueError("Existing protocol manifest differs from its namespace")
        else:
            with manifest.open("x", encoding="utf-8") as stream:
                json.dump(protocol, stream, indent=2, sort_keys=True)
                stream.write("\n")
        for path in (output / "plan.json", root / "plan.json"):
            path.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        def checkpoint() -> None:
            tmp = raw_path.with_suffix(".tmp")
            save_results(list(merged.values()), tmp)
            tmp.replace(raw_path)

        # Preload cached vectors and identify all tasks that still need an answer call.
        records = load_mirage()["medqa"]
        base.prepare_queries([r.question for r in records])
        base.embeddings()
        systems = {
            "ours": OursPACE(base),
            "bm25": BM25RAG(base),
            "dense": DenseRAG(base),
        }
        if hybrid_hits_path is not None:
            systems["hybrid"] = _CachedHybridRAG(base, _load_hybrid_hits(hybrid_hits_path, records))
        else:
            if get_reranker() is None:
                raise RuntimeError("Hybrid E1 priority requires the fixed reranker")
            systems["hybrid"] = HybridRAG(base)
            systems["hybrid"].REQUIRE_RERANKER = True
        cache_kind = f"gen-{root.name}"
        pending: list[tuple[str, Any, int, str, tuple[str, str, str, int, int]]] = []
        for system_name in PRIORITY_SYSTEMS:
            for repeat in range(REPEATS):
                for record in records:
                    row_key = (system_name, record.dataset, record.qid, K, repeat)
                    if _reusable(merged.get(row_key)):
                        continue
                    key = _cache_key(base, system_name, record, K, repeat)
                    cached = cache_get(cache_kind, key)
                    if isinstance(cached, dict) and _reusable(cached):
                        row: dict[str, Any] = dict(cached)
                        row["eval"] = "e1"
                        merged[row_key] = row
                        continue
                    pending.append((system_name, record, repeat, key, row_key))
        checkpoint()

        models = _ConcurrentModels(limit=remaining, ledger_path=ledger_path, transport=transport)
        status: dict[str, Any] = {"protocol": root.name, "status": "stopped_local_error", "plan": plan}
        attempts_total = 0
        first_error: _Stopped | None = None
        next_index = 0
        futures: dict[Future[dict[str, Any]], tuple[str, int, str, tuple[str, str, str, int, int]]] = {}

        def task(system_name: str, record, repeat: int) -> dict[str, Any]:
            if models._stop.is_set():
                raise _Stopped("chat/completions", "stopped_after_error")
            out = systems[system_name].answer_question(record, K, models.complete)
            row = _record(system_name, record, K, repeat, out, None)
            row["eval"] = "e1"
            return row

        try:
            with ThreadPoolExecutor(max_workers=WORKERS) as executor:
                while next_index < len(pending) or futures:
                    while (
                        next_index < len(pending)
                        and len(futures) < WORKERS
                        and not models._stop.is_set()
                        and models.requests["chat/completions"] < remaining
                    ):
                        system_name, record, repeat, key, row_key = pending[next_index]
                        next_index += 1
                        future = executor.submit(task, system_name, record, repeat)
                        futures[future] = (key, repeat, system_name, row_key)
                    if not futures:
                        break
                    done, _ = wait(futures, return_when=FIRST_COMPLETED)
                    for future in done:
                        key, repeat, system_name, row_key = futures.pop(future)
                        try:
                            row = future.result()
                        except _Stopped as exc:
                            if first_error is None:
                                first_error = exc
                            models.stop(exc)
                            continue
                        except Exception as exc:
                            if first_error is None:
                                first_error = _Stopped("chat/completions", f"local_error:{type(exc).__name__}")
                            models.stop(first_error)
                            continue
                        cache_set(cache_kind, key, row)
                        merged[row_key] = row
                        attempts_total += 1
                        if attempts_total % 25 == 0:
                            checkpoint()
                            print(
                                f"[e1-priority] rows={len(merged)} requests={models.requests['chat/completions']}/{remaining}",
                                flush=True,
                            )
                    if first_error is not None and not futures:
                        break
        finally:
            models.close()

        checkpoint()
        summary = summarize_e1(list(merged.values()), repeats=REPEATS, output_dir=output)
        status["cells"] = len(summary["cells"])
        status["complete_cells"] = sum(c["complete"] for c in summary["cells"].values())
        status["paired_contrasts"] = len(summary["paired_ours_minus_baseline"])
        status["rows"] = len(merged)
        status["ours_medqa_complete"] = bool(
            summary["cells"].get("ours|medqa|k5", {}).get("complete")
        )
        status["bm25_medqa_complete"] = bool(
            summary["cells"].get("bm25|medqa|k5", {}).get("complete")
        )
        status["complete_medqa_systems"] = [
            name for name in PRIORITY_SYSTEMS
            if summary["cells"].get(f"{name}|medqa|k5", {}).get("complete")
        ]
        if first_error is not None:
            status.update(
                status="stopped",
                operation=first_error.operation,
                reason=first_error.reason,
                http_status=first_error.http_status,
            )
        elif next_index < len(pending):
            status.update(status="budget_cap", reason="request_cap")
        else:
            status["status"] = "complete_priority_stage"

        acct = models.accounting()
        combined_requests = {
            op: (prior_requests if op == "chat/completions" else prior_embeddings)
                + int(acct["requests"].get(op, 0))
            for op in ("embeddings", "chat/completions")
        }
        combined_usage = {
            op: (prior_usage if op == "chat/completions" else 0)
                + int(acct["reported_usage_tokens"].get(op, 0))
            for op in ("embeddings", "chat/completions")
        }
        combined_responses = {
            op: (prior_responses if op == "chat/completions" else 0)
                + int(acct["responses_reporting_usage"].get(op, 0))
            for op in ("embeddings", "chat/completions")
        }
        unrecorded_usage = combined_requests["chat/completions"] - combined_responses["chat/completions"]
        cumulative = {
            "protocol": root.name,
            "status": status["status"],
            "requests": combined_requests,
            "reported_usage_tokens": combined_usage,
            "responses_reporting_usage": combined_responses,
            "usage_unrecorded_requests": unrecorded_usage,
            "cumulative_chat_requests": PRIOR_GLOBAL_CHAT_REQUESTS + combined_requests["chat/completions"],
            "remaining_global_chat_budget": TOTAL_GLOBAL_CHAT_BUDGET
                - (PRIOR_GLOBAL_CHAT_REQUESTS + combined_requests["chat/completions"]),
            "runs": prior.get("runs", []) + [{
                "status": status["status"],
                "requests": acct["requests"],
                "reported_usage_tokens": acct["reported_usage_tokens"],
                "workers": WORKERS,
            }],
            "priority": {k: status.get(k) for k in (
                "cells", "complete_cells", "paired_contrasts", "rows",
                "ours_medqa_complete", "bm25_medqa_complete",
                "complete_medqa_systems",
            )},
        }
        status_path.write_text(json.dumps(cumulative, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (output / "status.json").write_text(json.dumps({"status": status} | acct, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Send authorized requests; default is offline preflight")
    parser.add_argument("--hybrid-hits", type=Path, help="Prefetched deterministic Hybrid top-5 hits JSONL")
    args = parser.parse_args()
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if base.corpus_fingerprint != _FROZEN_FINGERPRINT:
        parser.exit(2, "Medical base corpus differs from the frozen benchmark.\n")
    protocol = _protocol(base)
    plan = _plan(base, protocol)
    if not args.execute:
        print(json.dumps(plan, indent=2))
        return
    if not plan["preflight_ok"]:
        parser.exit(2, "Shared embedding query preflight is incomplete.\n")
    if not API_BASE or not API_KEY:
        parser.exit(2, "Shared dialogue API configuration is missing.\n")
    root = _root(protocol)
    status = _run(root, protocol, plan, base, hybrid_hits_path=args.hybrid_hits)
    print(json.dumps(status, indent=2, sort_keys=True), flush=True)
    if status["status"] not in ("complete_priority_stage", "budget_cap"):
        raise SystemExit(2)


if __name__ == "__main__":
    main()

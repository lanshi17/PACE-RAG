"""Run E1 MedQA top-10 BM25 under the authorized 1,500-request tranche.

Ours is excluded. The runner uses cached/local BM25 retrieval only and never
sends embedding requests. Prefetched top-10 hits are held in memory for the
1,500 question/repeat slots; the global cap includes the 85 requests left over
from the preceding envelope.
"""

from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
import fcntl
import json
import os
from pathlib import Path
from typing import Any

import httpx

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_mirage
from benchmark.medical.evals.e1_qa import summarize_e1
from benchmark.medical.infra import API_BASE, API_KEY, cache_get, cache_set
from benchmark.medical.retrievers.base import RetrievalHit
from benchmark.medical.retrievers.shared_api import SharedAPIIndex
from benchmark.medical.runner.harness import _gen_key, _record, _reusable, save_results
from benchmark.medical.runner.run_bounded_e1_priority import (
    _ConcurrentModels,
    _protocol,
    _root,
)
from benchmark.medical.runner.run_bounded_e5 import _Stopped
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
from benchmark.medical.systems.base import RAGSystem
from benchmark.medical.systems.baselines import BM25RAG

K = 10
REPEATS = 3
SYSTEM = "bm25"
DATASET = "medqa"
WORKERS = 8
PRIOR_GLOBAL_CHAT_REQUESTS = 20613
TOTAL_GLOBAL_CHAT_BUDGET = 22198
MAX_NEW_CHAT_REQUESTS = TOTAL_GLOBAL_CHAT_BUDGET - PRIOR_GLOBAL_CHAT_REQUESTS
STATUS_FILE = "medqa_top10_bm25_status.json"
LEDGER_FILE = "medqa_top10_bm25_ledger.jsonl"
ATTEMPTS_FILE = "medqa_top10_bm25_attempts.jsonl"


class _CachedBM25RAG(RAGSystem):
    NAME = SYSTEM

    def __init__(self, index: SharedAPIIndex, hits_by_question: dict[str, list[RetrievalHit]]):
        super().__init__(index)
        self._hits_by_question = hits_by_question

    def retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        if k != K or query not in self._hits_by_question:
            raise RuntimeError("Prefetched BM25 top-10 hits are missing for the requested question")
        return self._hits_by_question[query]


def _prefetch_hits(base: SharedAPIIndex, records) -> dict[str, list[RetrievalHit]]:
    system = BM25RAG(base)
    by_question: dict[str, list[RetrievalHit]] = {}
    for record in records:
        hits = system.retrieve(record.question, K)
        if len(hits) != K or [h.rank for h in hits] != list(range(K)):
            raise RuntimeError(f"BM25 did not return {K} ranked hits for {record.qid}")
        if len({h.chunk_id for h in hits}) != K:
            raise RuntimeError(f"Duplicate BM25 chunk IDs for {record.qid}")
        by_question[record.question] = hits
    return by_question


def _plan(base: SharedAPIIndex, protocol: dict, records) -> dict:
    return {
        "protocol": _root(protocol).name,
        "scope": "E1 MedQA top-10 BM25 baseline; Ours excluded; no embedding requests",
        "system": SYSTEM,
        "dataset": DATASET,
        "top_k": K,
        "repeats": REPEATS,
        "questions": len(records),
        "scheduled_slots": len(records) * REPEATS,
        "prior_global_chat_requests": PRIOR_GLOBAL_CHAT_REQUESTS,
        "total_global_chat_budget": TOTAL_GLOBAL_CHAT_BUDGET,
        "max_new_chat_requests": MAX_NEW_CHAT_REQUESTS,
        "embedding_requests_allowed": 0,
        "retrieval": "offline BM25 top-10 prefetched in memory; no embedding API",
        "corpus_fingerprint": base.corpus_fingerprint,
    }


def _cache_key(base: SharedAPIIndex, record, repeat: int) -> str:
    return json.dumps(
        (base.corpus_fingerprint, record.dataset, _gen_key(SYSTEM, record.qid, K, repeat)),
        ensure_ascii=False,
    )


def _load_rows(path: Path) -> dict[tuple[str, str, str, int, int], dict[str, Any]]:
    merged: dict[tuple[str, str, str, int, int], dict[str, Any]] = {}
    if not path.exists():
        return merged
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            merged[(row["system"], row["dataset"], row["qid"], row["k"], row["repeat"])] = row
    return merged


def _prior_stage_accounting(output: Path) -> dict[str, int]:
    status_path = output / STATUS_FILE
    if status_path.exists():
        status = json.loads(status_path.read_text(encoding="utf-8"))
        return {
            "requests": int(status.get("requests", {}).get("chat/completions", 0)),
            "usage": int(status.get("reported_usage_tokens", {}).get("chat/completions", 0)),
            "responses": int(status.get("responses_reporting_usage", {}).get("chat/completions", 0)),
        }
    attempts_path = output / ATTEMPTS_FILE
    ledger_path = output / LEDGER_FILE
    requests = 0
    if attempts_path.exists():
        requests = sum(1 for line in attempts_path.read_text(encoding="utf-8").splitlines() if line.strip())
    usage = 0
    responses = 0
    if ledger_path.exists():
        for line in ledger_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            value = json.loads(line).get("reported_usage_tokens")
            if type(value) is int and value >= 0:
                usage += value
                responses += 1
    return {"requests": requests, "usage": usage, "responses": responses}


def _run(root: Path, protocol: dict, plan: dict, base: SharedAPIIndex, records,
         *, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    root.mkdir(parents=True, exist_ok=True)
    output = root / "e1"
    output.mkdir(parents=True, exist_ok=True)
    raw_path = output / "e1_raw.jsonl"
    status_path = output / STATUS_FILE
    ledger_path = output / LEDGER_FILE
    attempts_path = output / ATTEMPTS_FILE
    cache_kind = f"gen-{root.name}"

    merged = _load_rows(raw_path)
    prior = _prior_stage_accounting(output)
    if prior["requests"] > MAX_NEW_CHAT_REQUESTS:
        raise RuntimeError("Stage request history exceeds the authorized new envelope")

    with (root / ".generation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = root / "protocol.json"
        if manifest.exists():
            from benchmark.medical.runner.run_bounded_e1_priority import _hash
            if _hash(json.loads(manifest.read_text(encoding="utf-8"))) != root.name:
                raise ValueError("Existing protocol manifest differs from its namespace")
        else:
            with manifest.open("x", encoding="utf-8") as stream:
                json.dump(protocol, stream, indent=2, sort_keys=True)
                stream.write("\n")

        for path in (output / "top10_bm25_plan.json", root / "top10_bm25_plan.json"):
            path.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        try:
            hits_by_question = _prefetch_hits(base, records)
        except Exception as exc:
            raise RuntimeError(f"Offline BM25 prefetch failed: {type(exc).__name__}") from exc
        system = _CachedBM25RAG(base, hits_by_question)

        pending: list[tuple[Any, int, str, tuple[str, str, str, int, int]]] = []
        for repeat in range(REPEATS):
            for record in records:
                row_key = (SYSTEM, record.dataset, record.qid, K, repeat)
                if _reusable(merged.get(row_key)):
                    continue
                key = _cache_key(base, record, repeat)
                cached = cache_get(cache_kind, key)
                if isinstance(cached, dict) and _reusable(cached):
                    row = dict(cached)
                    row["eval"] = "e1"
                    merged[row_key] = row
                    continue
                pending.append((record, repeat, key, row_key))

        def checkpoint() -> None:
            temporary = raw_path.with_suffix(".tmp")
            save_results(list(merged.values()), temporary)
            temporary.replace(raw_path)

        checkpoint()
        remaining_budget = MAX_NEW_CHAT_REQUESTS - prior["requests"]
        if remaining_budget < 0:
            raise RuntimeError("The authorized top-10 BM25 request envelope is exhausted")
        models = _ConcurrentModels(
            limit=remaining_budget,
            ledger_path=ledger_path,
            attempts_path=attempts_path,
            transport=transport,
        )
        next_index = 0
        futures: dict[Future[dict[str, Any]], tuple[str, tuple[str, str, str, int, int]]] = {}
        first_error: _Stopped | None = None
        rows_done = 0

        def task(record, repeat: int) -> dict[str, Any]:
            if models._stop.is_set():
                raise _Stopped("chat/completions", "stopped_after_error")
            out = system.answer_question(record, K, models.complete)
            row = _record(SYSTEM, record, K, repeat, out, None)
            row["eval"] = "e1"
            return row

        try:
            with ThreadPoolExecutor(max_workers=WORKERS) as executor:
                while next_index < len(pending) or futures:
                    while (
                        next_index < len(pending)
                        and len(futures) < WORKERS
                        and not models._stop.is_set()
                        and models.requests["chat/completions"] < remaining_budget
                    ):
                        record, repeat, key, row_key = pending[next_index]
                        next_index += 1
                        futures[executor.submit(task, record, repeat)] = (key, row_key)
                    if not futures:
                        break
                    done, _ = wait(futures, return_when=FIRST_COMPLETED)
                    for future in done:
                        key, row_key = futures.pop(future)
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
                        rows_done += 1
                        if rows_done % 25 == 0:
                            checkpoint()
                            print(
                                f"[e1-top10-bm25] rows={len(merged)} requests={models.requests['chat/completions']}/{remaining_budget}",
                                flush=True,
                            )
                    if first_error is not None and not futures:
                        break
        finally:
            models.close()

        checkpoint()
        summary = summarize_e1(list(merged.values()), repeats=REPEATS, output_dir=output)
        cell = summary["cells"].get(f"{SYSTEM}|{DATASET}|k{K}", {})
        if first_error is not None:
            run_status = "stopped"
        elif next_index < len(pending):
            run_status = "budget_cap"
        else:
            run_status = "complete"

        acct = models.accounting()
        current_requests = int(acct["requests"].get("chat/completions", 0))
        current_usage = int(acct["reported_usage_tokens"].get("chat/completions", 0))
        current_responses = int(acct["responses_reporting_usage"].get("chat/completions", 0))
        stage_requests = prior["requests"] + current_requests
        stage_usage = prior["usage"] + current_usage
        stage_responses = prior["responses"] + current_responses
        cumulative_global = PRIOR_GLOBAL_CHAT_REQUESTS + stage_requests
        status: dict[str, Any] = {
            "protocol": root.name,
            "status": run_status,
            "plan": plan,
            "system": SYSTEM,
            "dataset": DATASET,
            "top_k": K,
            "repeats": REPEATS,
            "rows": len(merged),
            "slot_rows": rows_done,
            "cell_complete": bool(cell.get("complete")),
            "cell_valid_attempts": int(cell.get("n_valid_attempts", 0)),
            "cell_present": bool(cell),
            "requests": {"chat/completions": stage_requests, "embeddings": 0},
            "reported_usage_tokens": {"chat/completions": stage_usage, "embeddings": 0},
            "responses_reporting_usage": {"chat/completions": stage_responses, "embeddings": 0},
            "usage_unrecorded_requests": stage_requests - stage_responses,
            "run_requests": current_requests,
            "run_usage_tokens": current_usage,
            "cumulative_global_chat_requests": cumulative_global,
            "remaining_global_chat_budget": TOTAL_GLOBAL_CHAT_BUDGET - cumulative_global,
            "prior_stage_requests": prior["requests"],
            "note": "Only BM25 is run; Ours is excluded. Embedding requests are zero.",
        }
        if first_error is not None:
            status.update(
                operation=first_error.operation,
                reason=first_error.reason,
                http_status=first_error.http_status,
            )
        elif next_index < len(pending):
            status.update(reason="request_cap")
        status_path.write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Send authorized requests; default is offline plan")
    args = parser.parse_args()
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if base.corpus_fingerprint != _FROZEN_FINGERPRINT:
        parser.exit(2, "Medical base corpus differs from the frozen benchmark.\n")
    protocol = _protocol(base)
    records = load_mirage()[DATASET]
    plan = _plan(base, protocol, records)
    if not args.execute:
        print(json.dumps(plan, indent=2))
        return
    if not API_BASE or not API_KEY:
        parser.exit(2, "Shared dialogue API configuration is missing.\n")
    root = _root(protocol)
    status = _run(root, protocol, plan, base, records)
    print(json.dumps(status, indent=2, sort_keys=True), flush=True)
    if status["status"] not in ("complete", "budget_cap"):
        raise SystemExit(2)


if __name__ == "__main__":
    main()

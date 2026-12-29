"""Bounded shared-API E3 MedHopQA BM25 baseline run under the remaining budget."""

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
from benchmark.medical.data_ops.datasets import load_medhopqa
from benchmark.medical.evals.e3_multihop import _load_e3, _summarize_e3, build_gold_map
from benchmark.medical.evals.metrics import complete_evidence_recall, evidence_recall
from benchmark.medical.infra import API_BASE, API_KEY, cache_get, cache_set
from benchmark.medical.retrievers.shared_api import SharedAPIIndex, _digest
from benchmark.medical.runner.harness import _gen_key, _record, _reusable, save_results
from benchmark.medical.runner.run_bounded_e1_priority import (
    _ConcurrentModels,
    _protocol,
    _root,
)
from benchmark.medical.runner.run_bounded_e5 import _Stopped
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
from benchmark.medical.systems.baselines import BM25RAG

K = 5
REPEATS = 3
SYSTEM = "bm25"
PRIOR_GLOBAL_CHAT_REQUESTS = 9935
TOTAL_GLOBAL_CHAT_BUDGET = 11000
MAX_NEW_CHAT_REQUESTS = TOTAL_GLOBAL_CHAT_BUDGET - PRIOR_GLOBAL_CHAT_REQUESTS
WORKERS = 16


def _plan(base: SharedAPIIndex, protocol: dict) -> dict:
    records = load_medhopqa("validation")
    missing_queries = 0
    for record in records:
        if not (base._batch_dir / f"{_digest([record.question])}.npy").is_file():
            missing_queries += 1
    return {
        "protocol": _root(protocol).name,
        "scope": "E3 MedHopQA top-5 BM25 baseline, three repeats, shared generator protocol",
        "system": SYSTEM,
        "dataset": "medhopqa",
        "questions": len(records),
        "top_k": K,
        "repeats": REPEATS,
        "scheduled_final_slots": len(records) * REPEATS,
        "prior_global_chat_requests": PRIOR_GLOBAL_CHAT_REQUESTS,
        "total_global_chat_budget": TOTAL_GLOBAL_CHAT_BUDGET,
        "max_new_chat_requests": MAX_NEW_CHAT_REQUESTS,
        "embedding_requests_allowed": 0,
        "missing_query_embedding_files": missing_queries,
        "note": "BM25 needs no query embedding; the query-vector check is informational.",
    }


def _with_metrics(row: dict[str, Any], gold: set[str]) -> dict[str, Any]:
    row = dict(row)
    row["eval"] = "e3"
    row["evidence_recall"] = evidence_recall(row["context_ids"], gold)
    row["complete_evidence_recall"] = complete_evidence_recall(row["context_ids"], gold)
    return row


def _run(
    root: Path,
    protocol: dict,
    plan: dict,
    base: SharedAPIIndex,
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    output = root / "e3"
    output.mkdir(parents=True, exist_ok=True)
    raw_path = output / "e3_raw.jsonl"
    status_path = output / "bm25_medhop_status.json"
    ledger_path = output / "bm25_request_ledger.jsonl"

    merged: dict[tuple[str, str, int, int], dict[str, Any]] = {
        (row["system"], row["qid"], row["k"], row["repeat"]): row
        for row in _load_e3(raw_path)
    }
    prior = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
    prior_requests = int(prior.get("requests", {}).get("chat/completions", 0))
    prior_usage = int(prior.get("reported_usage_tokens", {}).get("chat/completions", 0))
    prior_responses = int(prior.get("responses_reporting_usage", {}).get("chat/completions", 0))
    prior_runs = list(prior.get("runs", []))
    if not prior and ledger_path.exists():
        ledger_rows = []
        for line in ledger_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                ledger_rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        prior_requests = len(ledger_rows)
        prior_usage = sum(
            int(row["reported_usage_tokens"])
            for row in ledger_rows
            if type(row.get("reported_usage_tokens")) is int
        )
        prior_responses = sum(
            1 for row in ledger_rows if type(row.get("reported_usage_tokens")) is int
        )
        prior_runs = [{
            "status": "recovered_from_ledger_after_interruption",
            "requests": {"chat/completions": prior_requests, "embeddings": 0},
            "reported_usage_tokens": {"chat/completions": prior_usage, "embeddings": 0},
            "responses_reporting_usage": {"chat/completions": prior_responses, "embeddings": 0},
        }]
        print(
            f"[e3-medhop-bm25] recovered prior ledger requests={prior_requests} "
            f"usage={prior_usage}",
            flush=True,
        )
    remaining = MAX_NEW_CHAT_REQUESTS - prior_requests
    if remaining <= 0:
        raise RuntimeError("The remaining authorized chat request envelope is exhausted")

    records = load_medhopqa("validation")
    gold_map = build_gold_map(base, "validation")
    if set(gold_map) != {record.qid for record in records}:
        raise RuntimeError("MedHopQA gold map qids do not match validation records")
    system = BM25RAG(base)
    cache_kind = f"gen-{root.name}"
    pending: list[tuple[Any, int, str, tuple[str, str, int, int]]] = []
    for repeat in range(REPEATS):
        for record in records:
            row_key = (SYSTEM, record.qid, K, repeat)
            gold = gold_map[record.qid]
            existing = merged.get(row_key)
            if existing is not None and _reusable(existing):
                merged[row_key] = _with_metrics(existing, gold)
                continue
            cache_key = json.dumps(
                (base.corpus_fingerprint, record.dataset, _gen_key(SYSTEM, record.qid, K, repeat)),
                ensure_ascii=False,
            )
            cached = cache_get(cache_kind, cache_key)
            if isinstance(cached, dict) and _reusable(cached):
                row = _with_metrics(cached, gold)
                cache_set(cache_kind, cache_key, row)
                merged[row_key] = row
                continue
            pending.append((record, repeat, cache_key, row_key))

    def checkpoint() -> None:
        temporary = raw_path.with_suffix(".tmp")
        save_results(list(merged.values()), temporary)
        temporary.replace(raw_path)

    checkpoint()
    models = _ConcurrentModels(limit=remaining, ledger_path=ledger_path, transport=transport)
    status: dict[str, Any] = {
        "protocol": root.name,
        "status": "stopped_local_error",
        "plan": plan,
    }
    first_error: _Stopped | None = None

    def task(record, repeat: int) -> dict[str, Any]:
        if models._stop.is_set():
            raise _Stopped("chat/completions", "stopped_after_error")
        out = system.answer_question(record, K, models.complete)
        return _with_metrics(_record(SYSTEM, record, K, repeat, out, None), gold_map[record.qid])

    futures: dict[Future[dict[str, Any]], tuple[str, tuple[str, str, int, int]]] = {}
    next_index = 0
    attempts = 0
    try:
        with ThreadPoolExecutor(max_workers=WORKERS) as executor:
            while next_index < len(pending) or futures:
                while (
                    next_index < len(pending)
                    and len(futures) < WORKERS
                    and not models._stop.is_set()
                    and models.requests["chat/completions"] < remaining
                ):
                    record, repeat, cache_key, row_key = pending[next_index]
                    next_index += 1
                    future = executor.submit(task, record, repeat)
                    futures[future] = (cache_key, row_key)
                if not futures:
                    break
                done, _ = wait(futures, return_when=FIRST_COMPLETED)
                for future in done:
                    cache_key, row_key = futures.pop(future)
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
                    cache_set(cache_kind, cache_key, row)
                    merged[row_key] = row
                    attempts += 1
                    if attempts % 25 == 0:
                        checkpoint()
                        print(
                            f"[e3-medhop-bm25] rows={len(merged)} requests={models.requests['chat/completions']}/{remaining}",
                            flush=True,
                        )
                if first_error is not None and not futures:
                    break
    finally:
        models.close()

    checkpoint()
    summary = _summarize_e3("e3", list(merged.values()), gold_map.keys(), REPEATS, output_dir=output)
    cell = summary["cells"].get("bm25|k5", {})
    status["cell"] = cell
    status["rows"] = len(merged)
    if first_error is not None:
        status.update(
            status="stopped",
            operation=first_error.operation,
            reason=first_error.reason,
            http_status=first_error.http_status,
        )
    elif cell.get("complete"):
        status["status"] = "complete"
    elif next_index < len(pending):
        status.update(status="budget_cap", reason="request_cap")
    else:
        status["status"] = "incomplete"

    acct = models.accounting()
    combined_requests = {
        op: (prior_requests if op == "chat/completions" else 0) + int(acct["requests"].get(op, 0))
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
    cumulative = {
        "protocol": root.name,
        "system": SYSTEM,
        "dataset": "medhopqa",
        "status": status["status"],
        "requests": combined_requests,
        "reported_usage_tokens": combined_usage,
        "responses_reporting_usage": combined_responses,
        "usage_unrecorded_requests": combined_requests["chat/completions"]
        - combined_responses["chat/completions"],
        "cumulative_global_chat_requests": PRIOR_GLOBAL_CHAT_REQUESTS + combined_requests["chat/completions"],
        "remaining_global_chat_budget": TOTAL_GLOBAL_CHAT_BUDGET
        - (PRIOR_GLOBAL_CHAT_REQUESTS + combined_requests["chat/completions"]),
        "runs": prior_runs + [{
            "status": status["status"],
            "requests": acct["requests"],
            "reported_usage_tokens": acct["reported_usage_tokens"],
            "responses_reporting_usage": acct["responses_reporting_usage"],
            "workers": WORKERS,
        }],
        "cell": cell,
    }
    status_path.write_text(json.dumps(cumulative, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (output / "status.json").write_text(json.dumps(status | acct, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Send authorized requests; default is offline preflight")
    args = parser.parse_args()
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if base.corpus_fingerprint != _FROZEN_FINGERPRINT:
        parser.exit(2, "Medical base corpus differs from the frozen benchmark.\n")
    protocol = _protocol(base)
    plan = _plan(base, protocol)
    if not args.execute:
        print(json.dumps(plan, indent=2, sort_keys=True))
        return
    if not API_BASE or not API_KEY:
        parser.exit(2, "Shared dialogue API configuration is missing.\n")
    root = _root(protocol)
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".generation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = root / "protocol.json"
        if manifest.exists():
            from benchmark.medical.runner.run_shared_qa import _hash as _hash_protocol

            if _hash_protocol(json.loads(manifest.read_text(encoding="utf-8"))) != root.name:
                raise ValueError("Existing protocol manifest differs from its namespace")
        status = _run(root, protocol, plan, base)
    print(json.dumps(status, indent=2, sort_keys=True), flush=True)
    if status["status"] != "complete":
        raise SystemExit(2)


if __name__ == "__main__":
    main()

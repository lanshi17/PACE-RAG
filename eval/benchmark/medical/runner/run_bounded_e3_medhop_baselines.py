"""Run requested shared-protocol E3 MedHopQA baselines under a hard global chat cap."""

from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
import fcntl
from hashlib import sha256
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
from benchmark.medical.retrievers.base import RetrievalHit
from benchmark.medical.retrievers.shared_api import SharedAPIIndex, _digest
from benchmark.medical.runner.harness import _gen_key, _record, _reusable, save_results
from benchmark.medical.runner.run_bounded_e1_priority import (
    _ConcurrentModels,
    _protocol,
    _root,
)
from benchmark.medical.runner.run_bounded_e5 import _Stopped
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
from benchmark.medical.systems.base import RAGSystem

K = 5
REPEATS = 3
DEFAULT_SYSTEMS = ("dense", "hybrid", "lightrag", "hipporag2", "bgrag")
PRIOR_GLOBAL_CHAT_REQUESTS = 17011
TOTAL_GLOBAL_CHAT_BUDGET = 20011
MAX_NEW_CHAT_REQUESTS = TOTAL_GLOBAL_CHAT_BUDGET - PRIOR_GLOBAL_CHAT_REQUESTS
WORKERS = 32
STAGE_ATTEMPTS_FILE = "medhop_baseline_attempts_stage2.jsonl"
STAGE_SUCCESSES_FILE = "medhop_baseline_successes_stage2.jsonl"
PRIOR_STAGE_ATTEMPTS_FILE = "medhop_baseline_attempts.jsonl"
PRIOR_STAGE_SUCCESSES_FILE = "medhop_baseline_successes.jsonl"


def _question_sha(question: str) -> str:
    return sha256(question.encode("utf-8")).hexdigest()


class _CachedHitsRAG(RAGSystem):
    NAME = "cached"

    def __init__(self, index: SharedAPIIndex, name: str, hits_by_question: dict[str, list[RetrievalHit]]):
        super().__init__(index)
        self.NAME = name
        self._hits_by_question = hits_by_question

    def retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        if k != K or query not in self._hits_by_question:
            raise RuntimeError(f"Prefetched {self.NAME} hits missing for requested MedHopQA question at k={k}")
        return self._hits_by_question[query]


def _load_hits(path: Path, questions: list[str]) -> dict[str, list[RetrievalHit]]:
    if not path.is_file():
        raise ValueError(f"Prefetched hit file is missing: {path}")
    expected = set(questions)
    by_question: dict[str, list[RetrievalHit]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        question = item.get("question")
        if question not in expected or item.get("question_sha256") != _question_sha(question):
            raise ValueError(f"Prefetched hits do not match a MedHopQA question: {path}")
        hits = [RetrievalHit(**hit) for hit in item.get("hits", [])]
        if len(hits) != K or [hit.rank for hit in hits] != list(range(K)):
            raise ValueError(f"Expected {K} ranked hits for MedHopQA question in {path}")
        if len({hit.chunk_id for hit in hits}) != K:
            raise ValueError(f"Duplicate chunk IDs in prefetched hits: {path}")
        by_question[question] = hits
    if set(by_question) != expected:
        raise ValueError(f"Prefetched hits incomplete for {path}: {len(by_question)}/{len(expected)}")
    return by_question


def _plan(base: SharedAPIIndex, protocol: dict, systems: list[str]) -> dict:
    records = load_medhopqa("validation")
    questions = list(dict.fromkeys(record.question for record in records))
    missing_queries = sum(
        1 for question in questions
        if not (base._batch_dir / f"{_digest([question])}.npy").is_file()
    )
    root = _root(protocol)
    return {
        "protocol": root.name,
        "scope": "E3 MedHopQA top-5 baselines, three repeats, shared generator protocol",
        "systems": systems,
        "dataset": "medhopqa",
        "questions": len(records),
        "unique_questions": len(questions),
        "top_k": K,
        "repeats": REPEATS,
        "slots_per_system": len(records) * REPEATS,
        "prior_global_chat_requests": PRIOR_GLOBAL_CHAT_REQUESTS,
        "total_global_chat_budget": TOTAL_GLOBAL_CHAT_BUDGET,
        "max_new_chat_requests": MAX_NEW_CHAT_REQUESTS,
        "embedding_requests_allowed": 0,
        "missing_query_embedding_files": missing_queries,
        "hits_cache": {
            name: (root / "e3" / f"{name}_hits.jsonl").is_file() for name in systems
        },
        "note": "Requires prefetched deterministic top-5 hits; no embedding requests are sent.",
    }


def _with_metrics(row: dict[str, Any], gold: set[str]) -> dict[str, Any]:
    row = dict(row)
    row["eval"] = "e3"
    row["evidence_recall"] = evidence_recall(row["context_ids"], gold)
    row["complete_evidence_recall"] = complete_evidence_recall(row["context_ids"], gold)
    return row


def _count_attempts(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def _read_successes(path: Path) -> tuple[int, int]:
    tokens = 0
    responses = 0
    if not path.exists():
        return tokens, responses
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        value = row.get("reported_usage_tokens")
        if type(value) is int and value >= 0:
            tokens += value
            responses += 1
    return tokens, responses


def _run(
    root: Path,
    protocol: dict,
    plan: dict,
    base: SharedAPIIndex,
    systems: list[str],
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    output = root / "e3"
    output.mkdir(parents=True, exist_ok=True)
    raw_path = output / "e3_raw.jsonl"
    attempts_path = output / STAGE_ATTEMPTS_FILE
    successes_path = output / STAGE_SUCCESSES_FILE
    prior_attempts_path = output / PRIOR_STAGE_ATTEMPTS_FILE
    prior_successes_path = output / PRIOR_STAGE_SUCCESSES_FILE
    cumulative_path = output / "medhop_baselines_status.json"

    merged: dict[tuple[str, str, int, int], dict[str, Any]] = {
        (row["system"], row["qid"], row["k"], row["repeat"]): row
        for row in _load_e3(raw_path)
    }
    records = load_medhopqa("validation")
    questions = list(dict.fromkeys(record.question for record in records))
    gold_map = build_gold_map(base, "validation")
    if set(gold_map) != {record.qid for record in records}:
        raise RuntimeError("MedHopQA gold map qids do not match validation records")

    hits_by_system = {
        name: _load_hits(output / f"{name}_hits.jsonl", questions) for name in systems
    }
    cache_kind = f"gen-{root.name}"
    pending: list[tuple[str, Any, int, str, tuple[str, str, int, int]]] = []
    for name in systems:
        for repeat in range(REPEATS):
            for record in records:
                row_key = (name, record.qid, K, repeat)
                gold = gold_map[record.qid]
                existing = merged.get(row_key)
                if existing is not None and _reusable(existing):
                    merged[row_key] = _with_metrics(existing, gold)
                    continue
                cache_key = json.dumps(
                    (base.corpus_fingerprint, record.dataset, _gen_key(name, record.qid, K, repeat)),
                    ensure_ascii=False,
                )
                cached = cache_get(cache_kind, cache_key)
                if isinstance(cached, dict) and _reusable(cached):
                    row = _with_metrics(cached, gold)
                    cache_set(cache_kind, cache_key, row)
                    merged[row_key] = row
                    continue
                pending.append((name, record, repeat, cache_key, row_key))

    prior_attempted = _count_attempts(attempts_path)
    remaining = MAX_NEW_CHAT_REQUESTS - prior_attempted
    if remaining <= 0:
        raise RuntimeError("The new MedHopQA chat request envelope is exhausted")

    def checkpoint() -> None:
        temporary = raw_path.with_suffix(".tmp")
        save_results(list(merged.values()), temporary)
        temporary.replace(raw_path)

    checkpoint()
    models = _ConcurrentModels(
        limit=remaining,
        ledger_path=successes_path,
        attempts_path=attempts_path,
        transport=transport,
    )
    status: dict[str, Any] = {
        "protocol": root.name,
        "status": "stopped_local_error",
        "plan": plan,
    }
    first_error: _Stopped | None = None
    attempts = 0
    next_index = 0
    futures: dict[Future[dict[str, Any]], tuple[str, tuple[str, str, int, int]]] = {}

    def task(name: str, record, repeat: int) -> dict[str, Any]:
        if models._stop.is_set():
            raise _Stopped("chat/completions", "stopped_after_error")
        system = _CachedHitsRAG(base, name, hits_by_system[name])
        out = system.answer_question(record, K, models.complete)
        return _with_metrics(_record(name, record, K, repeat, out, None), gold_map[record.qid])

    try:
        with ThreadPoolExecutor(max_workers=WORKERS) as executor:
            while next_index < len(pending) or futures:
                while (
                    next_index < len(pending)
                    and len(futures) < WORKERS
                    and not models._stop.is_set()
                    and models.requests["chat/completions"] < remaining
                ):
                    name, record, repeat, cache_key, row_key = pending[next_index]
                    next_index += 1
                    future = executor.submit(task, name, record, repeat)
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
                            f"[e3-medhop-baselines] rows={len(merged)} "
                            f"requests={models.requests['chat/completions']}/"
                            f"{prior_attempted + models.requests['chat/completions']} "
                            f"cap={MAX_NEW_CHAT_REQUESTS}",
                            flush=True,
                        )
                if first_error is not None and not futures:
                    break
    finally:
        models.close()

    checkpoint()
    summary = _summarize_e3("e3", list(merged.values()), gold_map.keys(), REPEATS, output_dir=output)
    requested_cells = {
        f"{name}|k{K}": summary["cells"].get(f"{name}|k{K}", {}) for name in systems
    }
    if first_error is not None:
        status.update(
            status="stopped",
            operation=first_error.operation,
            reason=first_error.reason,
            http_status=first_error.http_status,
        )
    elif all(cell.get("complete") for cell in requested_cells.values()):
        status["status"] = "complete"
    elif next_index < len(pending):
        status.update(status="budget_cap", reason="request_cap")
    else:
        status["status"] = "incomplete"

    acct = models.accounting()
    run_requests = int(acct["requests"].get("chat/completions", 0))
    stage_attempts = _count_attempts(attempts_path)
    stage_tokens, stage_responses = _read_successes(successes_path)
    prior_medhop_attempts = _count_attempts(prior_attempts_path)
    prior_medhop_tokens, prior_medhop_responses = _read_successes(prior_successes_path)
    total_medhop_attempts = prior_medhop_attempts + stage_attempts
    total_tokens = prior_medhop_tokens + stage_tokens
    total_responses = prior_medhop_responses + stage_responses
    if stage_attempts != prior_attempted + run_requests:
        raise RuntimeError("Attempt ledger and live request accounting disagree")
    cumulative = {
        "protocol": root.name,
        "status": status["status"],
        "requested_systems": systems,
        "base_prior_global_chat_requests": PRIOR_GLOBAL_CHAT_REQUESTS,
        "total_global_chat_budget": TOTAL_GLOBAL_CHAT_BUDGET,
        "max_new_chat_requests": MAX_NEW_CHAT_REQUESTS,
        "prior_medhop_attempts": prior_medhop_attempts,
        "prior_medhop_reported_usage_tokens": prior_medhop_tokens,
        "stage_attempts": stage_attempts,
        "stage_reported_usage_tokens": stage_tokens,
        "requests": {"embeddings": 0, "chat/completions": total_medhop_attempts},
        "reported_usage_tokens": {"embeddings": 0, "chat/completions": total_tokens},
        "responses_reporting_usage": {"embeddings": 0, "chat/completions": total_responses},
        "usage_unrecorded_requests": total_medhop_attempts - total_responses,
        "cumulative_global_chat_requests": PRIOR_GLOBAL_CHAT_REQUESTS + stage_attempts,
        "remaining_global_chat_budget": TOTAL_GLOBAL_CHAT_BUDGET - (PRIOR_GLOBAL_CHAT_REQUESTS + stage_attempts),
        "cells": summary["cells"],
        "paired_ours_minus_baseline": summary["paired_ours_minus_baseline"],
        "last_run": {
            "requested_systems": systems,
            "status": status["status"],
            "requests": acct["requests"],
            "reported_usage_tokens": acct["reported_usage_tokens"],
            "responses_reporting_usage": acct["responses_reporting_usage"],
            "workers": WORKERS,
            "rows": len(merged),
            "pending_before": len(pending),
        },
    }
    status.update(acct)
    status["cumulative"] = {
        "prior_medhop_attempts": cumulative["prior_medhop_attempts"],
        "prior_medhop_reported_usage_tokens": cumulative["prior_medhop_reported_usage_tokens"],
        "stage_attempts": cumulative["stage_attempts"],
        "stage_reported_usage_tokens": cumulative["stage_reported_usage_tokens"],
        "requests": cumulative["requests"],
        "reported_usage_tokens": cumulative["reported_usage_tokens"],
        "responses_reporting_usage": cumulative["responses_reporting_usage"],
        "usage_unrecorded_requests": cumulative["usage_unrecorded_requests"],
        "cumulative_global_chat_requests": cumulative["cumulative_global_chat_requests"],
        "remaining_global_chat_budget": cumulative["remaining_global_chat_budget"],
    }
    status["cells"] = summary["cells"]
    cumulative_path.write_text(json.dumps(cumulative, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (output / "status.json").write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (output / "last_run.json").write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Send authorized requests; default is offline preflight")
    parser.add_argument(
        "--systems",
        default=",".join(DEFAULT_SYSTEMS),
        help="Comma-separated systems (dense,hybrid,lightrag,hipporag2,bgrag) in priority order",
    )
    args = parser.parse_args()
    systems = [s.strip() for s in args.systems.split(",") if s.strip()]
    if not systems or len(set(systems)) != len(systems):
        parser.error("Provide distinct system names")
    if not set(systems) <= set(DEFAULT_SYSTEMS):
        parser.error(f"Systems must be from {','.join(DEFAULT_SYSTEMS)}")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if base.corpus_fingerprint != _FROZEN_FINGERPRINT:
        parser.exit(2, "Medical base corpus differs from the frozen benchmark.\n")
    protocol = _protocol(base)
    plan = _plan(base, protocol, systems)
    if not args.execute:
        print(json.dumps(plan, indent=2, sort_keys=True))
        return
    if plan["missing_query_embedding_files"] != 0:
        parser.exit(2, "MedHopQA query embeddings are incomplete; no requests will be sent.\n")
    if not API_BASE or not API_KEY:
        parser.exit(2, "Shared dialogue API configuration is missing.\n")
    root = _root(protocol)
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".generation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        status = _run(root, protocol, plan, base, systems)
    print(json.dumps(status, indent=2, sort_keys=True), flush=True)
    if status["status"] != "complete" and status["status"] != "budget_cap":
        raise SystemExit(2)


if __name__ == "__main__":
    main()

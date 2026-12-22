"""Run i-MedRAG on MedQA top-5, repeat 1, in the existing repeat-1 baseline protocol.

This fills the missing E1 i-MedRAG baseline without running Ours.  It uses the
same corpus, shared embedding cache, and generation protocol as the repeat-1
baseline panel (`085c1c56...`) and writes to a separate output directory so
existing panel artifacts remain unchanged.

The dialogue budget is a hard 2,000 chat requests for this run.  i-MedRAG makes
at most two follow-up reasoning calls plus one final answer per question:
500 * 3 = 1,500 chat requests for the 500 MedQA questions.  New follow-up
query embeddings are batched and capped separately at 32 requests.
"""

from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import asdict
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import threading
from typing import Any

import httpx

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.evals.e3_multihop import build_gold_map
from benchmark.medical.evals.metrics import complete_evidence_recall, evidence_recall
from benchmark.medical.infra import API_BASE, API_KEY
from benchmark.medical.retrievers.base import _rrf_fuse
from benchmark.medical.retrievers.shared_api import SharedAPIIndex, _digest
from benchmark.medical.runner.harness import RESULTS, _record, _reusable
from benchmark.medical.runner.run_baseline_comparison import (
    SYSTEMS as BASELINE_SYSTEMS,
    _protocol as _baseline_protocol,
)
from benchmark.medical.runner.run_bounded_e1_priority import _ConcurrentModels
from benchmark.medical.runner.run_bounded_e3_medhop_imedrag import (
    _ReasoningCache,
    _reason_key,
    _reasoning_messages,
)
from benchmark.medical.runner.run_bounded_e5 import _Models, _Stopped
from benchmark.medical.runner.run_shared_qa import _hash
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
from benchmark.medical.stats import mean_ci, paired_bootstrap
from benchmark.medical.systems.agentic import IMedRAG, _follow_up_terms
from benchmark.medical.systems.base import SystemOutput

K = 5
REPEATS = 1
MAX_ROUNDS = 3
MAX_NEW_CHAT_REQUESTS = 2000
EMBEDDING_REQUEST_LIMIT = 32
WORKERS = 16
PRIOR_BASELINE_PROTOCOL = "085c1c56c8d51481d52e75c7c0db6acabb74d7c61a43396c5061df695c6a3843"


def _output_subdir(dataset: str) -> str:
    return {"medqa": "imedrag_medqa_panel", "medhopqa": "imedrag_medhopqa_panel"}[dataset]


def _records(dataset: str = "medqa") -> list[Any]:
    if dataset == "medqa":
        return load_mirage()["medqa"]
    if dataset == "medhopqa":
        return load_medhopqa("validation")
    raise ValueError(f"Unsupported dataset: {dataset}")


def _root(protocol: dict) -> Path:
    return RESULTS / "shared_api_qa" / _hash(protocol)


def _question_sha(question: str) -> str:
    return sha256(question.encode("utf-8")).hexdigest()


def _run_reasoning_requests(
    requests: list[tuple[str, list[Any]]],
    system: IMedRAG,
    models: _ConcurrentModels,
    cache: _ReasoningCache,
    error_context: dict[str, Any] | None = None,
) -> tuple[dict[str, str], _Stopped | None]:
    """Run reasoning calls with bounded requests; accept truncated nonempty text.

    ``IMedRAG`` uses a 1,024-token reasoning limit and the original
    ``chat_completion`` helper returns nonempty content even when the provider
    reports ``finish_reason=length``.  Preserve that behavior here while still
    stopping on provider filters, transport errors, empty content, and the
    hard request cap.
    """
    outputs: dict[str, str] = {}
    missing: list[tuple[str, str, list[dict[str, str]]]] = []
    for question, hits in requests:
        evidence = system.build_context_block(hits[:3], budget=1024)
        messages = _reasoning_messages(question, evidence)
        key = _reason_key(messages)
        cached = cache.get(key)
        if cached is not None:
            outputs[question] = cached
        else:
            missing.append((question, key, messages))
    if not missing:
        return outputs, None
    first_error: _Stopped | None = None
    with ThreadPoolExecutor(max_workers=WORKERS) as executor:
        futures: dict[Future[str], tuple[str, str]] = {}
        for question, key, messages in missing:
            def task(messages: list[dict[str, str]] = messages) -> str:
                if models._stop.is_set():
                    raise _Stopped("chat/completions", "stopped_after_error")
                return models.complete(messages, max_tokens=1024, allow_truncated=True)
            futures[executor.submit(task)] = (question, key)
        while futures:
            done, _ = wait(futures, return_when=FIRST_COMPLETED)
            for future in done:
                question, key = futures.pop(future)
                try:
                    text = future.result()
                except _Stopped as exc:
                    if first_error is None:
                        first_error = exc
                        if error_context is not None:
                            error_context.update(question=question, key=key)
                    models.stop(exc)
                    for pending in list(futures):
                        pending.cancel()
                        if pending.cancelled():
                            futures.pop(pending, None)
                    continue
                except Exception as exc:
                    if first_error is None:
                        first_error = _Stopped("chat/completions", f"local_error:{type(exc).__name__}")
                        if error_context is not None:
                            error_context.update(question=question, key=key)
                    models.stop(first_error)
                    for pending in list(futures):
                        pending.cancel()
                        if pending.cancelled():
                            futures.pop(pending, None)
                    continue
                cache.set(key, text)
                outputs[question] = text
    return outputs, first_error


def _plan(base: SharedAPIIndex, protocol: dict, records: list[Any] | None = None,
          *, dataset: str = "medqa", chat_limit: int = MAX_NEW_CHAT_REQUESTS) -> dict[str, Any]:
    records = _records(dataset) if records is None else records
    unique = list(dict.fromkeys(record.question for record in records))
    missing_direct = sum(
        not (base._batch_dir / f"{_digest([question])}.npy").is_file()
        for question in unique
    )
    max_calls = len(records) * REPEATS + len(unique) * (MAX_ROUNDS - 1)
    if max_calls > chat_limit:
        raise RuntimeError(
            f"i-MedRAG {dataset} schedule {max_calls} exceeds the authorized {chat_limit}"
        )
    root = _root(protocol)
    scope = f"{'E1' if dataset == 'medqa' else 'E3'} {dataset} top-5 i-MedRAG baseline, repeat=1; Ours excluded"
    return {
        "scope": scope,
        "protocol": root.name,
        "dataset": dataset,
        "top_k": K,
        "repeats": REPEATS,
        "max_rounds": MAX_ROUNDS,
        "questions": len(records),
        "unique_questions": len(unique),
        "scheduled_final_slots": len(records) * REPEATS,
        "max_followup_reasoning_calls": len(unique) * (MAX_ROUNDS - 1),
        "max_schedule_dialogue_calls": max_calls,
        "max_new_chat_requests": chat_limit,
        "embedding_request_limit": EMBEDDING_REQUEST_LIMIT,
        "missing_direct_query_embeddings": missing_direct,
        "prior_baseline_protocol": PRIOR_BASELINE_PROTOCOL,
        "baseline_systems": list(BASELINE_SYSTEMS),
        "preflight_ok": (
            missing_direct == 0
            and max_calls <= chat_limit
            and root.name == PRIOR_BASELINE_PROTOCOL
        ),
    }


def _load_rows(path: Path, dataset: str = "medqa") -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("system") != "imedrag" or row.get("dataset") != dataset or row.get("k") != K or row.get("repeat") != 0:
            raise ValueError(f"Unexpected row in i-MedRAG {dataset} output: {row.get('system')} {row.get('dataset')}")
        qid = row.get("qid")
        if not isinstance(qid, str) or qid in rows:
            raise ValueError(f"Duplicate or invalid qid in {path}: {qid}")
        rows[qid] = row
    return rows


def _write_rows(path: Path, rows: dict[str, dict[str, Any]]) -> None:
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        for qid in sorted(rows):
            stream.write(json.dumps(rows[qid], ensure_ascii=False) + "\n")
    temporary.replace(path)


def _count_lines(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def _load_blocked(path: Path, records: list[Any]) -> dict[str, dict[str, Any]]:
    """Load recorded provider-blocked qids without changing any prompt."""
    by_qid = {record.qid: record for record in records}
    rows: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        qid = entry.get("qid")
        if not isinstance(qid, str) or qid not in by_qid:
            raise RuntimeError(f"Invalid blocked qid: {qid}")
        if entry.get("question_sha256") != _question_sha(by_qid[qid].question):
            raise RuntimeError(f"Blocked question hash mismatch: {qid}")
        if entry.get("provider_code") not in {"pc_blocked", "content_filter"} or qid in rows:
            raise RuntimeError(f"Invalid or duplicate blocked qid: {qid}")
        rows[qid] = entry
    return rows


def _build_paths(
    base: SharedAPIIndex,
    system: IMedRAG,
    records: list[Any],
    models: _ConcurrentModels,
    cache: _ReasoningCache,
    error_context: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]] | None, _Stopped | None]:
    unique_questions = list(dict.fromkeys(record.question for record in records))
    states: dict[str, dict[str, Any]] = {
        question: {"queries": [], "rankings": [], "pending": None, "done": False}
        for question in unique_questions
    }
    for question in unique_questions:
        hits = system.retrieve(question, K)
        states[question]["queries"].append(question)
        states[question]["rankings"].append(hits)
        if not hits:
            states[question]["done"] = True

    first_requests = [
        (question, states[question]["rankings"][0])
        for question in unique_questions
        if not states[question]["done"]
    ]
    texts, error = _run_reasoning_requests(first_requests, system, models, cache, error_context=error_context)
    if error is not None:
        return None, error
    for question in unique_questions:
        state = states[question]
        if state["done"]:
            continue
        terms = _follow_up_terms(question, state["rankings"][0], texts[question])
        if not terms:
            state["done"] = True
            continue
        next_query = f"{question} {' '.join(terms)}"
        if next_query in state["queries"]:
            state["done"] = True
        else:
            state["pending"] = next_query

    pending = [states[q]["pending"] for q in unique_questions if not states[q]["done"]]
    if pending:
        try:
            base.prepare_queries(pending)
        except _Stopped as exc:
            return None, exc
        except Exception as exc:
            return None, _Stopped("embeddings", f"local_error:{type(exc).__name__}")

    second_requests: list[tuple[str, list[Any]]] = []
    for question in unique_questions:
        state = states[question]
        if state["done"]:
            continue
        query = state["pending"]
        state["queries"].append(query)
        hits = system.retrieve(query, K)
        state["rankings"].append(hits)
        if not hits:
            state["done"] = True
        else:
            second_requests.append((question, hits))

    second_texts, error = _run_reasoning_requests(second_requests, system, models, cache, error_context=error_context)
    if error is not None:
        return None, error
    for question, hits in second_requests:
        state = states[question]
        terms = _follow_up_terms(question, hits, second_texts[question])
        if not terms:
            state["done"] = True
            continue
        next_query = f"{question} {' '.join(terms)}"
        if next_query in state["queries"]:
            state["done"] = True
        else:
            state["pending"] = next_query

    pending2 = [states[q]["pending"] for q in unique_questions if not states[q]["done"]]
    if pending2:
        try:
            base.prepare_queries(pending2)
        except _Stopped as exc:
            return None, exc
        except Exception as exc:
            return None, _Stopped("embeddings", f"local_error:{type(exc).__name__}")

    for question in unique_questions:
        state = states[question]
        if state["done"]:
            continue
        query = state["pending"]
        state["queries"].append(query)
        state["rankings"].append(system.retrieve(query, K))
        state["done"] = True

    paths: dict[str, dict[str, Any]] = {}
    for question in unique_questions:
        state = states[question]
        fused = _rrf_fuse(state["rankings"], 60)[:K]
        context_block, evidence = system._context_and_hits(fused)
        paths[question] = {
            "queries": state["queries"],
            "context_block": context_block,
            "evidence": evidence,
            "evidence_chunk_ids": [hit.chunk_id for hit in evidence],
        }
    return paths, None


def _write_paths(path: Path, records: list[Any], paths: dict[str, dict[str, Any]]) -> None:
    seen: set[str] = set()
    rows: list[dict[str, Any]] = []
    for record in records:
        if record.question in seen:
            continue
        seen.add(record.question)
        path_data = paths[record.question]
        rows.append({
            "question_sha256": _question_sha(record.question),
            "queries": path_data["queries"],
            "evidence_chunk_ids": path_data["evidence_chunk_ids"],
            "n_rounds": len(path_data["queries"]),
            "context_block_sha256": sha256(path_data["context_block"].encode("utf-8")).hexdigest(),
        })
    rows.sort(key=lambda row: row["question_sha256"])
    temporary = path.with_suffix(".tmp")
    temporary.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    temporary.replace(path)


def _baseline_cells(path: Path, dataset: str = "medqa") -> dict[str, dict[str, Any]]:
    by_system: dict[str, dict[str, dict[str, Any]]] = {}
    if not path.exists():
        return {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("dataset") != dataset or row.get("k") != K or row.get("repeat") != 0:
            continue
        system = row.get("system")
        qid = row.get("qid")
        if not isinstance(system, str) or not isinstance(qid, str):
            continue
        by_system.setdefault(system, {})[qid] = row
    return by_system


def _summarize(
    rows: dict[str, dict[str, Any]],
    records: list[Any],
    baseline_items: dict[str, dict[str, dict[str, Any]]],
    *,
    dataset: str = "medqa",
) -> dict[str, Any]:
    qids = [record.qid for record in records]
    selected = [rows[qid] for qid in qids if qid in rows and _reusable(rows[qid])]
    complete = len(selected) == len(records)
    cell: dict[str, Any] | None = None
    if complete:
        order = [rows[qid] for qid in qids]
        cell = {
            "dataset": dataset,
            "system": "imedrag",
            "k": K,
            "repeats": REPEATS,
            "n_questions": len(qids),
            "n_valid_attempts": len(order),
            "n_abstentions": sum(bool(row.get("abstained")) for row in order),
            "accuracy": asdict(mean_ci([float(row["acc"]) for row in order])),
            "em": asdict(mean_ci([float(row["em"]) for row in order])),
            "f1": asdict(mean_ci([float(row["f1"]) for row in order])),
            "answer_coverage": asdict(mean_ci([0.0 if row.get("abstained") else 1.0 for row in order])),
            "eval": "e1" if dataset == "medqa" else "e3",
        }
        if dataset == "medhopqa":
            cell["evidence_recall"] = asdict(mean_ci([float(row["evidence_recall"]) for row in order]))
            cell["complete_evidence_recall"] = asdict(mean_ci([float(row["complete_evidence_recall"]) for row in order]))
    contrasts: dict[str, Any] = {}
    if complete:
        metrics = ("acc", "em", "f1") if dataset == "medqa" else ("acc", "evidence_recall")
        for system in BASELINE_SYSTEMS:
            baseline = baseline_items.get(system, {})
            if not all(qid in baseline for qid in qids):
                continue
            for metric in metrics:
                key_metric = metric if metric != "evidence_recall" else "er"
                contrasts[f"{dataset}|imedrag-{system}|k{K}|r1|{key_metric}"] = paired_bootstrap(
                    [float(rows[qid][metric]) for qid in qids],
                    [float(baseline[qid][metric]) for qid in qids],
                )
    scope = f"{'E1' if dataset == 'medqa' else 'E3'} {dataset} top-5 i-MedRAG baseline, repeat=1; Ours excluded"
    return {
        "eval": f"{'e1' if dataset == 'medqa' else 'e3'}_imedrag_baseline",
        "protocol": PRIOR_BASELINE_PROTOCOL,
        "top_k": K,
        "repeats": REPEATS,
        "scope": scope,
        "complete": complete,
        "n_valid_rows": len(selected),
        "cells": {f"{dataset}|imedrag|k{K}|r1": cell} if cell is not None else {},
        "paired_imedrag_minus_baseline": contrasts,
    }


def _run(
    root: Path,
    protocol: dict[str, Any],
    plan: dict[str, Any],
    base: SharedAPIIndex,
    records: list[Any] | None = None,
    *,
    dataset: str = "medqa",
    chat_limit: int = MAX_NEW_CHAT_REQUESTS,
    output_subdir: str | None = None,
    chat_transport: httpx.BaseTransport | None = None,
    embed_client: httpx.Client | None = None,
    embedding_models: _Models | None = None,
    baseline_items_path: Path | None = None,
) -> dict[str, Any]:
    records = _records(dataset) if records is None else records
    output = root / (output_subdir or _output_subdir(dataset))
    output.mkdir(parents=True, exist_ok=True)
    protocol_path = root / "protocol.json"
    if not protocol_path.exists():
        raise RuntimeError("The existing repeat-1 baseline protocol manifest is missing")
    if _hash(json.loads(protocol_path.read_text(encoding="utf-8"))) != root.name:
        raise RuntimeError("Existing protocol manifest does not match its namespace")
    if root.name != _hash(protocol):
        raise RuntimeError("Computed repeat-1 protocol differs from the existing baseline protocol")

    raw_path = output / "items.jsonl"
    attempts_path = output / "attempts.jsonl"
    successes_path = output / "successes.jsonl"
    reasoning_path = output / "reasoning.jsonl"
    paths_path = output / "paths.jsonl"
    blocked_path = output / "blocked.jsonl"
    status_path = output / "status.json"
    summary_path = output / "summary.json"

    rows = _load_rows(raw_path, dataset)
    blocked = _load_blocked(blocked_path, records)
    active_records = [record for record in records if record.qid not in blocked]
    prior_attempts = _count_lines(attempts_path)
    pending = [record for record in active_records if not _reusable(rows.get(record.qid))]
    remaining = chat_limit - prior_attempts
    if pending and remaining <= 0:
        status = {
            "status": "budget_cap",
            "protocol": root.name,
            "dataset": dataset,
            "reason": "chat_request_cap_exhausted",
            "requests": {"chat/completions": 0, "embeddings": 0},
            "prior_chat_attempts": prior_attempts,
            "max_chat_requests": chat_limit,
            "valid_rows": len(rows),
            "expected_rows": len(records),
            "provider_blocked_qids": sorted(blocked),
        }
        status_path.write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return status

    models = _ConcurrentModels(
        limit=max(0, remaining),
        ledger_path=successes_path,
        attempts_path=attempts_path,
        transport=chat_transport,
    )
    if embedding_models is None and embed_client is not None:
        embedding_models = _Models(
            embed_client,
            limits={"embeddings": EMBEDDING_REQUEST_LIMIT, "chat/completions": 0},
            embedding_interval=0.0,
        )
    first_error: _Stopped | None = None
    error_context: dict[str, Any] = {}
    gold_map = build_gold_map(base, "validation") if dataset == "medhopqa" else None
    if gold_map is not None and set(gold_map) != {record.qid for record in records}:
        raise RuntimeError("MedHopQA gold map qids do not match validation records")
    system = IMedRAG(base, max_rounds=MAX_ROUNDS)
    paths: dict[str, dict[str, Any]] | None = None

    def checkpoint() -> None:
        _write_rows(raw_path, rows)

    try:
        if pending:
            cache = _ReasoningCache(reasoning_path)
            paths, error = _build_paths(base, system, active_records, models, cache, error_context=error_context)
            if error is not None:
                first_error = models.error if models.error is not None else error
            else:
                assert paths is not None
                _write_paths(paths_path, active_records, paths)

        if first_error is None and paths is not None and pending:
            next_index = 0
            futures: dict[Future[dict[str, Any]], str] = {}
            lock = threading.Lock()

            def task(record: Any) -> dict[str, Any]:
                if models._stop.is_set():
                    raise _Stopped("chat/completions", "stopped_after_error")
                path = paths[record.question]
                prompt = (system._format_mcq_prompt(record, path["context_block"])
                          if dataset == "medhopqa" else system.mcq_prompt(record, path["context_block"]))
                raw = models.complete(prompt)
                out = SystemOutput(
                    answer_text=raw,
                    choice=system.extract_choice(raw, list(record.choices)),
                    contexts=path["evidence"],
                    citations=[hit.chunk_id for hit in path["evidence"]],
                    meta={"retrieval_queries": path["queries"]},
                )
                row = _record("imedrag", record, K, 0, out, None)
                row["eval"] = "e1" if dataset == "medqa" else "e3"
                if gold_map is not None:
                    gold = gold_map[record.qid]
                    row["evidence_recall"] = evidence_recall(row["context_ids"], gold)
                    row["complete_evidence_recall"] = complete_evidence_recall(row["context_ids"], gold)
                row["prompt_sha256"] = sha256(json.dumps(prompt, ensure_ascii=False).encode("utf-8")).hexdigest()
                return row

            with ThreadPoolExecutor(max_workers=WORKERS) as executor:
                while next_index < len(pending) or futures:
                    while (next_index < len(pending) and len(futures) < WORKERS
                           and not models._stop.is_set()
                           and models.requests["chat/completions"] < remaining):
                        record = pending[next_index]
                        next_index += 1
                        futures[executor.submit(task, record)] = record.qid
                    if not futures:
                        break
                    done, _ = wait(futures, return_when=FIRST_COMPLETED)
                    for future in done:
                        qid = futures.pop(future)
                        try:
                            row = future.result()
                        except _Stopped as exc:
                            if exc.reason != "request_cap" and first_error is None:
                                first_error = exc
                            models.stop(exc)
                            continue
                        except Exception as exc:
                            if first_error is None:
                                first_error = _Stopped("chat/completions", f"local_error:{type(exc).__name__}")
                            models.stop(first_error)
                            continue
                        with lock:
                            rows[qid] = row
                            if len(rows) % 25 == 0:
                                checkpoint()
                                print(
                                    f"[{dataset}-imedrag] rows={len(rows)} "
                                    f"chat_requests={prior_attempts + models.requests['chat/completions']}/"
                                    f"{chat_limit}",
                                    flush=True,
                                )
        checkpoint()
    finally:
        models.close()
        if embed_client is not None:
            embed_client.close()

    summary = _summarize(
        rows,
        records,
        _baseline_cells(
            baseline_items_path
            if baseline_items_path is not None
            else root / "baseline_panel" / "items.jsonl",
            dataset,
        ),
        dataset=dataset,
    )
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    accounting = models.accounting()
    embed_accounting = (
        embedding_models.accounting()
        if embedding_models is not None
        else {
            "requests": {"embeddings": 0, "chat/completions": 0},
            "reported_usage_tokens": {"embeddings": 0, "chat/completions": 0},
            "responses_reporting_usage": {"embeddings": 0, "chat/completions": 0},
        }
    )
    complete = (
        len(rows) == len(records)
        and all(_reusable(rows[record.qid]) for record in records)
        and not blocked
        and first_error is None
    )
    scope = f"{'E1' if dataset == 'medqa' else 'E3'} {dataset} top-5 i-MedRAG baseline, repeat=1; Ours excluded"
    status: dict[str, Any] = {
        "status": "complete" if complete else "incomplete",
        "protocol": root.name,
        "scope": scope,
        "dataset": dataset,
        "top_k": K,
        "repeats": REPEATS,
        "plan": plan,
        "valid_rows": len(rows),
        "expected_rows": len(records),
        "provider_blocked_qids": sorted(blocked),
        "provider_blocked_count": len(blocked),
        "prior_chat_attempts": prior_attempts,
        "chat_request_limit": chat_limit,
        "requests": {
            "chat/completions": accounting["requests"]["chat/completions"],
            "embeddings": embed_accounting["requests"]["embeddings"],
        },
        "cumulative_chat_attempts_for_this_runner": prior_attempts + accounting["requests"]["chat/completions"],
        "remaining_chat_requests": chat_limit - prior_attempts - accounting["requests"]["chat/completions"],
        "reported_usage_tokens": {
            "chat/completions": accounting["reported_usage_tokens"]["chat/completions"],
            "embeddings": embed_accounting["reported_usage_tokens"]["embeddings"],
        },
        "responses_reporting_usage": {
            "chat/completions": accounting["responses_reporting_usage"]["chat/completions"],
            "embeddings": embed_accounting["responses_reporting_usage"]["embeddings"],
        },
        "summary": summary,
    }
    if first_error is not None:
        if first_error.reason == "request_cap":
            status.update(status="budget_cap", reason="request_cap")
        else:
            status.update(
                status="stopped",
                operation=first_error.operation,
                reason=first_error.reason,
                http_status=first_error.http_status,
            )
        if models.error is not None:
            status["root_error"] = {
                "operation": models.error.operation,
                "reason": models.error.reason,
                "http_status": models.error.http_status,
                "detail": models.error_detail,
            }
        if error_context:
            status["error_context"] = error_context
    elif blocked and len(rows) == len(active_records) and all(
        _reusable(rows.get(record.qid)) for record in active_records
    ):
        status.update(status="partial_provider_blocked", reason="provider_blocked_question")
    elif not complete:
        status.update(status="budget_cap", reason="request_cap")
    status_path.write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Send authorized requests; default prints the offline plan")
    parser.add_argument("--dataset", choices=("medqa", "medhopqa"), default="medqa")
    parser.add_argument("--chat-limit", type=int, default=MAX_NEW_CHAT_REQUESTS)
    args = parser.parse_args()
    if args.chat_limit < 1:
        parser.error("--chat-limit must be positive")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if base.corpus_fingerprint != _FROZEN_FINGERPRINT:
        parser.exit(2, "Medical base corpus differs from the frozen benchmark.\n")
    protocol = _baseline_protocol(base)
    records = _records(args.dataset)
    plan = _plan(base, protocol, records, dataset=args.dataset, chat_limit=args.chat_limit)
    if not args.execute:
        print(json.dumps(plan, indent=2, sort_keys=True))
        return
    if not API_BASE or not API_KEY:
        parser.exit(2, "Shared dialogue/embedding API configuration is missing.\n")
    if not plan["preflight_ok"]:
        parser.exit(2, "Offline preflight failed; no requests were sent.\n")
    root = _root(protocol)
    root.mkdir(parents=True, exist_ok=True)
    embed_client = httpx.Client(
        headers={"Authorization": f"Bearer {API_KEY}"},
        timeout=httpx.Timeout(120, connect=30),
        follow_redirects=False,
        transport=httpx.HTTPTransport(retries=0),
    )
    embedding_models = _Models(
        embed_client,
        limits={"embeddings": EMBEDDING_REQUEST_LIMIT, "chat/completions": 0},
        embedding_interval=0.0,
    )
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base", embedder=embedding_models.embed)
    with (root / f".imedrag_{args.dataset}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        status = _run(
            root, protocol, plan, base, records,
            dataset=args.dataset, chat_limit=args.chat_limit,
            embed_client=embed_client, embedding_models=embedding_models,
        )
    print(json.dumps(status, indent=2, sort_keys=True), flush=True)
    if status["status"] != "complete":
        raise SystemExit(2)


if __name__ == "__main__":
    main()

"""Run repeat-1 baseline cells on MedQA top-10, Ours excluded.

The repeat-1 protocol namespace is kept identical to the existing baseline
panel.  This module writes to a separate output directory so it does not
overwrite top-5 or MedHopQA artifacts.
"""

from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import asdict
import fcntl
import json
import os
from pathlib import Path
import threading
from typing import Any

import httpx

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_mirage
from benchmark.medical.infra import API_BASE, API_KEY
from benchmark.medical.retrievers.base import RetrievalHit
from benchmark.medical.retrievers.shared_api import SharedAPIIndex
from benchmark.medical.runner.harness import _record, _reusable
from benchmark.medical.runner.run_baseline_comparison import _protocol, _root
from benchmark.medical.runner.run_bounded_e1_priority import _ConcurrentModels
from benchmark.medical.runner.run_bounded_e5 import _Stopped
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
from benchmark.medical.stats import mean_ci, paired_bootstrap
from benchmark.medical.systems.agentic import BGRAGSystem, HippoRAG2System, LightRAGSystem
from benchmark.medical.systems.baselines import BM25RAG, DenseRAG, HybridRAG, MedRAGRAG

K = 20
SYSTEMS = ("bm25", "dense", "lightrag", "hipporag2", "bgrag", "hybrid", "medrag")
TOTAL_ATTEMPT_CAP = 10**9  # User granted unrestricted requests for the historical remaining panels.
WORKERS = 32
OUT_NAME = "baseline_panel_top20_medqa"


def _systems(index: SharedAPIIndex) -> dict[str, Any]:
    return {
        "bm25": BM25RAG(index),
        "dense": DenseRAG(index),
        "hybrid": HybridRAG(index),
        "medrag": MedRAGRAG(index),
        "lightrag": LightRAGSystem(index),
        "hipporag2": HippoRAG2System(index),
        "bgrag": BGRAGSystem(index),
    }


def _datasets() -> dict[str, list[Any]]:
    return {"medqa": load_mirage()["medqa"]}


def _hit_items(path: Path) -> dict[tuple[str, str], list[RetrievalHit]]:
    rows: dict[tuple[str, str], list[RetrievalHit]] = {}
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        hits = [RetrievalHit(**hit) for hit in item["hits"]]
        if len(hits) != K or [h.rank for h in hits] != list(range(K)):
            raise ValueError(f"Invalid hit list in {path}")
        if len({h.chunk_id for h in hits}) != K:
            raise ValueError(f"Duplicate chunk IDs in {path}")
        rows[item["dataset"], item["query"]] = hits
    return rows


def _prefetch_hits(out: Path, systems: dict[str, Any], datasets: dict[str, list[Any]],
                   selected: tuple[str, ...] = SYSTEMS) -> dict[str, dict[tuple[str, str], list[RetrievalHit]]]:
    expected = {
        (name, query)
        for name, records in datasets.items()
        for query in dict.fromkeys(record.question for record in records)
    }
    all_hits: dict[str, dict[tuple[str, str], list[RetrievalHit]]] = {}
    hybrid_hits: dict[tuple[str, str], list[RetrievalHit]] | None = None
    for name in selected:
        path = out / f"hits_{name}.jsonl"
        if name == "medrag":
            if hybrid_hits is None:
                raise RuntimeError("Hybrid hits must be computed before MedRAG")
            cache = dict(hybrid_hits)
            if not path.exists():
                path.write_text("", encoding="utf-8")
        else:
            cache = _hit_items(path)
        missing = sorted(expected - set(cache))
        if missing:
            with path.open("a", encoding="utf-8") as stream:
                for i, (dataset, query) in enumerate(missing, 1):
                    hits = systems[name].retrieve(query, K)
                    if len(hits) != K or [h.rank for h in hits] != list(range(K)):
                        raise RuntimeError(f"{name} returned an invalid hit list for {dataset}")
                    if len({h.chunk_id for h in hits}) != K:
                        raise RuntimeError(f"{name} returned duplicate chunk IDs for {dataset}")
                    row = {"dataset": dataset, "query": query, "hits": [asdict(hit) for hit in hits]}
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                    cache[(dataset, query)] = hits
                    if i % 25 == 0:
                        stream.flush()
                        print(f"[medqa-top20-hits] {name} {i}/{len(missing)}", flush=True)
                stream.flush()
        all_hits[name] = cache
        if name == "hybrid":
            hybrid_hits = cache
        if set(cache) != expected:
            raise RuntimeError(f"Hit cache incomplete for {name}: {len(cache)}/{len(expected)}")
    return all_hits


def _install_hits(system: Any, hits: dict[tuple[str, str], list[RetrievalHit]], name: str) -> None:
    by_query: dict[str, list[RetrievalHit]] = {}
    for (dataset, query), items in hits.items():
        if query in by_query and by_query[query] != items:
            raise RuntimeError(f"Conflicting {name} hits across datasets: {dataset}")
        by_query[query] = items

    def retrieve(query: str, k: int):
        if k != K or query not in by_query:
            raise RuntimeError(f"Prefetched {name} hits missing for query")
        return by_query[query]
    system.retrieve = retrieve


def _load_rows(path: Path) -> dict[tuple[str, str, str, int, int], dict[str, Any]]:
    rows: dict[tuple[str, str, str, int, int], dict[str, Any]] = {}
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        rows[(row["system"], row["dataset"], row["qid"], row["k"], row["repeat"])] = row
    return rows


def _count_lines(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def _row(record: Any, system: str, out: Any) -> dict[str, Any]:
    row = _record(system, record, K, 0, out, None)
    row["eval"] = "e1"
    return row


def _summarize(rows: list[dict[str, Any]], records: list[Any]) -> dict[str, Any]:
    qids = [r.qid for r in records]
    cells: dict[str, Any] = {}
    by_system: dict[str, dict[str, float]] = {}
    for name in SYSTEMS:
        selected = [r for r in rows if r["dataset"] == "medqa" and r["system"] == name and r["k"] == K and r["repeat"] == 0]
        if len(selected) != len(qids):
            continue
        by_qid = {r["qid"]: r for r in selected}
        order = [by_qid[q] for q in qids]
        cells[f"medqa|{name}|k{K}|r1"] = {
            "dataset": "medqa",
            "system": name,
            "eval": "e1",
            "k": K,
            "repeats": 1,
            "n_questions": len(qids),
            "n_valid_attempts": len(order),
            "n_abstentions": sum(bool(r.get("abstained")) for r in order),
            "accuracy": asdict(mean_ci([float(r["acc"]) for r in order])),
            "em": asdict(mean_ci([float(r["em"]) for r in order])),
            "f1": asdict(mean_ci([float(r["f1"]) for r in order])),
            "answer_coverage": asdict(mean_ci([0.0 if r.get("abstained") else 1.0 for r in order])),
        }
        by_system[name] = {r["qid"]: float(r["acc"]) for r in order}
    contrasts: dict[str, Any] = {}
    names = [n for n in SYSTEMS if n in by_system]
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            contrasts[f"medqa|{a}-{b}|k{K}|r1|acc"] = paired_bootstrap(
                [by_system[a][q] for q in qids],
                [by_system[b][q] for q in qids],
            )
    return {"eval": "baseline_comparison_top20_medqa", "top_k": K, "repeats": 1,
            "scope": "Baseline-only repeat-1 panel; Ours excluded; separate from top-5 panels",
            "cells": cells, "paired_baseline_minus_baseline": contrasts}


def _run(root: Path, protocol: dict[str, Any], base: SharedAPIIndex, datasets: dict[str, list[Any]],
         systems: dict[str, Any], *, selected: tuple[str, ...] = SYSTEMS,
         transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    out = root / OUT_NAME
    out.mkdir(parents=True, exist_ok=True)
    raw_path = out / "items.jsonl"
    attempts_path = out / "attempts.jsonl"
    ledger_path = out / "successes.jsonl"
    status_path = out / "status.json"
    prior_protocol = root / "protocol.json"
    if prior_protocol.exists() and _protocol_hash(prior_protocol.read_text(encoding="utf-8")) != root.name:
        raise ValueError("Existing protocol manifest differs from namespace")
    prior_protocol.write_text(json.dumps(protocol, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    hits = _prefetch_hits(out, systems, datasets, selected)
    for name in selected:
        _install_hits(systems[name], hits[name], name)
    records = datasets["medqa"]
    rows = _load_rows(raw_path)
    pending: list[tuple[str, str, Any, tuple[str, str, str, int, int]]] = []
    for name in selected:
        for record in records:
            key = (name, "medqa", record.qid, K, 0)
            if _reusable(rows.get(key)):
                continue
            pending.append((name, "medqa", record, key))
    prior_attempts = _count_lines(attempts_path)
    remaining = TOTAL_ATTEMPT_CAP - prior_attempts
    if remaining <= 0 and pending:
        raise RuntimeError("MedQA top-10 attempt cap is exhausted")
    status: dict[str, Any] = {
        "protocol": root.name,
        "status": "stopped_local_error",
        "resume": {"prior_attempts": prior_attempts, "rows_before": len(rows), "pending": len(pending)},
        "plan": {"systems": list(selected), "dataset": "medqa", "questions": len(records),
                 "top_k": K, "repeats": 1, "new_chat_attempts_cap": TOTAL_ATTEMPT_CAP,
                 "requested_attempts_available": remaining},
    }
    if not pending:
        summary = _summarize(list(rows.values()), records)
        (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        status.update(status="complete", rows=len(rows), requests=0)
        status_path.write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return status

    models = _ConcurrentModels(limit=remaining, ledger_path=ledger_path, attempts_path=attempts_path, transport=transport)
    futures: dict[Future[dict[str, Any]], tuple[str, str, str, int, int]] = {}
    first_error: _Stopped | None = None
    attempts = 0
    next_index = 0
    lock = threading.Lock()

    def checkpoint() -> None:
        temporary = raw_path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as stream:
            for row in sorted(rows.values(), key=lambda r: (r["system"], r["qid"], r["k"], r["repeat"])):
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        temporary.replace(raw_path)

    def task(name: str, record: Any) -> dict[str, Any]:
        if models._stop.is_set():
            raise _Stopped("chat/completions", "stopped_after_error")
        return _row(record, name, systems[name].answer_question(record, K, models.complete))

    try:
        with ThreadPoolExecutor(max_workers=WORKERS) as executor:
            while next_index < len(pending) or futures:
                while (next_index < len(pending) and len(futures) < WORKERS
                       and not models._stop.is_set()
                       and models.requests["chat/completions"] < remaining):
                    name, dataset, record, key = pending[next_index]
                    next_index += 1
                    futures[executor.submit(task, name, record)] = key
                if not futures:
                    break
                done, _ = wait(futures, return_when=FIRST_COMPLETED)
                for future in done:
                    key = futures.pop(future)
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
                    with lock:
                        rows[key] = row
                        attempts += 1
                        if attempts % 10 == 0:
                            checkpoint()
                            print(f"[medqa-top20-panel] rows={len(rows)} attempts={prior_attempts + attempts}", flush=True)
                if first_error is not None and not futures:
                    break
    finally:
        models.close()
    checkpoint()
    summary = _summarize(list(rows.values()), records)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    expected_rows = len(selected) * sum(len(v) for v in datasets.values())
    if first_error is not None:
        status.update(status="stopped", operation=first_error.operation, reason=first_error.reason, http_status=first_error.http_status)
    elif len(rows) == expected_rows:
        status["status"] = "complete"
    elif next_index < len(pending):
        status.update(status="budget_cap", reason="request_cap")
    else:
        status["status"] = "incomplete"
    accounting = models.accounting()
    status.update(accounting)
    status["rows"] = len(rows)
    status["cells"] = len(summary["cells"])
    status["paired_contrasts"] = len(summary["paired_baseline_minus_baseline"])
    status["updated_attempts"] = prior_attempts + attempts
    status_path.write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return status


def _protocol_hash(text: str) -> str:
    from benchmark.medical.runner.run_shared_qa import _hash
    return _hash(json.loads(text))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Send requests; default is offline prefetch/plan")
    parser.add_argument("--systems", default=",".join(SYSTEMS),
                        help="Comma-separated baseline systems for this run (all systems in summary)")
    args = parser.parse_args()
    selected = tuple(name.strip() for name in args.systems.split(",") if name.strip())
    if not selected or any(name not in SYSTEMS for name in selected) or len(set(selected)) != len(selected):
        parser.error(f"--systems must be a nonempty subset of {SYSTEMS}")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if base.corpus_fingerprint != _FROZEN_FINGERPRINT:
        parser.exit(2, "Medical base corpus differs from the frozen benchmark.\n")
    datasets = _datasets()
    protocol = _protocol(base)
    root = _root(protocol)
    systems = _systems(base)
    # Prefetch always uses offline retrieval only.
    out = root / OUT_NAME
    out.mkdir(parents=True, exist_ok=True)
    hits = _prefetch_hits(out, systems, datasets, selected)
    if not args.execute:
        print(json.dumps({"protocol": root.name, "dataset": "medqa", "questions": len(datasets["medqa"]),
                          "systems": list(selected), "top_k": K, "repeats": 1,
                          "hit_caches": {k: len(v) for k, v in hits.items()},
                          "authorized_new_requests": "unrestricted", "prior_unused_requests": 0,
                          "total_attempt_cap": TOTAL_ATTEMPT_CAP, "ours_included": False}, indent=2))
        return
    if not API_BASE or not API_KEY:
        parser.exit(2, "Shared dialogue API configuration is missing.\n")
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".generation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        status = _run(root, protocol, base, datasets, systems, selected=selected)
    print(json.dumps(status, indent=2, sort_keys=True), flush=True)
    if status["status"] != "complete":
        raise SystemExit(2)


if __name__ == "__main__":
    main()

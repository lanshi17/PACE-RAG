"""Bounded E1 MedQA top-5 extension for MedRAG and LightRAG only.

Offline preflight is the default. `--execute` requires an explicit hard request
cap and never runs Ours. Retrieval hits are prefetched and verified; the only
paid calls are final-answer chat completions, at most one per scheduled slot.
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
from benchmark.medical.retrievers.shared_api import SharedAPIIndex, _BATCH, _digest
from benchmark.medical.runner.harness import _record, _reusable, save_results
from benchmark.medical.runner.run_bounded_e1_priority import (
    K,
    REPEATS,
    _ConcurrentModels,
    _cache_key,
    _load_hybrid_hits,
    _protocol,
    _root,
)
from benchmark.medical.runner.run_bounded_e5 import _Stopped
from benchmark.medical.runner.run_shared_qa import _hash
from benchmark.medical.systems.agentic import LightRAGSystem
from benchmark.medical.systems.baselines import MedRAGRAG

SYSTEMS = ("medrag", "lightrag")
MAX_EXTENSION_REQUESTS = 3100
WORKERS = 4


class _PrefetchedMedRAG(MedRAGRAG):
    def __init__(self, index: SharedAPIIndex, hits_by_question: dict[str, Any]):
        super().__init__(index)
        self._hits_by_question = hits_by_question
        self.REQUIRE_RERANKER = True

    def retrieve(self, query: str, k: int) -> list[Any]:
        if k != K or query not in self._hits_by_question:
            raise RuntimeError("Prefetched MedRAG hits are missing for the requested query")
        return self._hits_by_question[query]


class _PrefetchedLightRAG(LightRAGSystem):
    def __init__(self, index: SharedAPIIndex, hits_by_question: dict[str, Any]):
        super().__init__(index)
        self._hits_by_question = hits_by_question

    def retrieve(self, query: str, k: int) -> list[Any]:
        if k != K or query not in self._hits_by_question:
            raise RuntimeError("Prefetched LightRAG hits are missing for the requested query")
        return self._hits_by_question[query]


def _e1_dir(root: Path) -> Path:
    return root / "e1"


def _hits_paths(e1_dir: Path) -> dict[str, Path]:
    return {
        "medrag": e1_dir / "hybrid_hits.jsonl",
        "lightrag": e1_dir / "lightrag_hits.jsonl",
    }


def _plan(base: SharedAPIIndex, root: Path, cap: int, prior_global: int) -> dict:
    records = load_mirage()["medqa"]
    missing_embedding_keys = 0
    for start in range(0, len(base.chunks), _BATCH):
        texts = [chunk.text for chunk in base.chunks[start:start + _BATCH]]
        if not (base._batch_dir / f"{_digest(texts)}.npy").is_file():
            missing_embedding_keys += 1
    for record in records:
        if not (base._batch_dir / f"{_digest([record.question])}.npy").is_file():
            missing_embedding_keys += 1
    hits = _hits_paths(_e1_dir(root))
    return {
        "protocol": root.name,
        "scope": "E1 MedQA top-5 extension: MedRAG and LightRAG only; Ours excluded",
        "systems": list(SYSTEMS),
        "dataset": "medqa",
        "top_k": K,
        "repeats": REPEATS,
        "medqa_questions": len(records),
        "scheduled_extension_slots": len(records) * REPEATS * len(SYSTEMS),
        "request_cap": cap,
        "prior_global_chat_requests": prior_global,
        "connect_retries": 5,
        "embedding_requests_allowed": 0,
        "missing_embedding_keys": missing_embedding_keys,
        "prefetch_files_present": {name: path.is_file() for name, path in hits.items()},
        "preflight_ok": missing_embedding_keys == 0 and all(path.is_file() for path in hits.values()),
    }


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


def _systems(base: SharedAPIIndex, records: list[Any], e1_dir: Path) -> dict[str, Any]:
    paths = _hits_paths(e1_dir)
    return {
        "medrag": _PrefetchedMedRAG(base, _load_hybrid_hits(paths["medrag"], records)),
        "lightrag": _PrefetchedLightRAG(base, _load_hybrid_hits(paths["lightrag"], records)),
    }


def _run(root: Path, plan: dict, base: SharedAPIIndex, transport: httpx.BaseTransport | None = None) -> dict:
    out = _e1_dir(root) / "medqa_baseline_extension"
    out.mkdir(parents=True, exist_ok=True)
    ext_raw = out / "items.jsonl"
    status_path = out / "status.json"
    ledger_path = out / "request_ledger.jsonl"
    old_rows = _load_rows(_e1_dir(root) / "e1_raw.jsonl")
    ext_rows = _load_rows(ext_raw)
    prior = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
    prior_requests = int(prior.get("requests", {}).get("chat/completions", 0))
    prior_usage = int(prior.get("reported_usage_tokens", {}).get("chat/completions", 0))
    prior_responses = int(prior.get("responses_reporting_usage", {}).get("chat/completions", 0))
    if prior.get("requests", {}).get("embeddings", 0):
        raise RuntimeError("The E1 extension runner must not send embedding requests")
    cap = int(plan["request_cap"])
    remaining = cap - prior_requests
    if remaining < 0 or prior_requests > cap:
        raise RuntimeError("Extension request cap is already consumed")

    with (root / ".generation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = root / "protocol.json"
        if manifest.exists():
            if _hash(json.loads(manifest.read_text(encoding="utf-8"))) != root.name:
                raise ValueError("Existing protocol manifest differs from its namespace")
        else:
            raise ValueError("Protocol manifest is missing; run the base E1 protocol first")
        (out / "plan.json").write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        def checkpoint() -> None:
            tmp = ext_raw.with_suffix(".tmp")
            save_results(list(ext_rows.values()), tmp)
            tmp.replace(ext_raw)

        records = load_mirage()["medqa"]
        base.prepare_queries([r.question for r in records])
        base.embeddings()
        systems = _systems(base, records, _e1_dir(root))
        cache_kind = f"gen-{root.name}"
        pending: list[tuple[str, Any, int, str, tuple[str, str, str, int, int]]] = []
        for system_name in SYSTEMS:
            for repeat in range(REPEATS):
                for record in records:
                    row_key = (system_name, record.dataset, record.qid, K, repeat)
                    if _reusable(ext_rows.get(row_key)):
                        continue
                    key = _cache_key(base, system_name, record, K, repeat)
                    cached = cache_get(cache_kind, key)
                    if isinstance(cached, dict) and _reusable(cached):
                        row = dict(cached)
                        row["eval"] = "e1"
                        ext_rows[row_key] = row
                        continue
                    pending.append((system_name, record, repeat, key, row_key))
        checkpoint()
        if remaining < 0:
            raise RuntimeError("Extension request budget is exhausted")

        models = _ConcurrentModels(limit=remaining, ledger_path=ledger_path, transport=transport)
        # Avoid stale keep-alive reuse on this endpoint; each request may open a
        # fresh connection. The optional transport retries connection-level
        # errors only; HTTP/model responses are never retried.
        models._headers["Connection"] = "close"
        status: dict[str, Any] = {"protocol": root.name, "plan": plan, "status": "stopped_local_error"}
        first_error: _Stopped | None = None
        attempts = 0
        next_index = 0
        futures: dict[Future[dict[str, Any]], tuple[str, int, str, tuple[str, str, str, int, int]]] = {}

        def task(system_name: str, record: Any, repeat: int) -> dict[str, Any]:
            if models._stop.is_set():
                raise _Stopped("chat/completions", "stopped_after_error")
            out_value = systems[system_name].answer_question(record, K, models.complete)
            row = _record(system_name, record, K, repeat, out_value, None)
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
                            if exc.reason != "request_cap" and first_error is None:
                                first_error = exc
                            models.stop(exc)
                            continue
                        except Exception as exc:
                            if first_error is None:
                                first_error = _Stopped("chat/completions", f"local_error:{type(exc).__name__}")
                            models.stop(first_error)
                            continue
                        cache_set(cache_kind, key, row)
                        ext_rows[row_key] = row
                        attempts += 1
                        if attempts % 25 == 0:
                            checkpoint()
                            print(
                                f"[e1-medqa-extension] rows={len(ext_rows)} "
                                f"requests={models.requests['chat/completions']}/{remaining}",
                                flush=True,
                            )
                    if first_error is not None and not futures:
                        break
        finally:
            models.close()

        checkpoint()
        combined = {**old_rows, **ext_rows}
        summary = summarize_e1(list(combined.values()), repeats=REPEATS, output_dir=out)
        status["complete_cells"] = sum(c["complete"] for c in summary["cells"].values())
        status["rows"] = len(combined)
        status["extension_rows"] = len(ext_rows)
        status["paired_contrasts"] = len(summary["paired_ours_minus_baseline"])
        if first_error is not None:
            status.update(status="stopped", operation=first_error.operation,
                          reason=first_error.reason, http_status=first_error.http_status)
        elif next_index < len(pending):
            status.update(status="budget_cap", reason="request_cap")
        else:
            status["status"] = "complete_extension_stage"

        acct = models.accounting()
        total_chat = prior_requests + int(acct["requests"]["chat/completions"])
        total_usage = prior_usage + int(acct["reported_usage_tokens"]["chat/completions"])
        total_responses = prior_responses + int(acct["responses_reporting_usage"]["chat/completions"])
        status.update(
            requests={"embeddings": 0, "chat/completions": total_chat},
            reported_usage_tokens={"embeddings": 0, "chat/completions": total_usage},
            responses_reporting_usage={"embeddings": 0, "chat/completions": total_responses},
            cumulative_global_chat_requests=int(plan["prior_global_chat_requests"]) + total_chat,
            runs=prior.get("runs", []) + [{
                "status": status["status"],
                "requests": acct["requests"],
                "reported_usage_tokens": acct["reported_usage_tokens"],
                "workers": WORKERS,
            }],
        )
        status_path.write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Send authorized requests; default is offline preflight")
    parser.add_argument("--max-requests", type=int, default=0, help="Hard total cap for this extension (<= 3000)")
    parser.add_argument("--prior-global-chat-requests", type=int, default=14000)
    args = parser.parse_args()
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    root = _root(_protocol(base))
    plan = _plan(base, root, args.max_requests, args.prior_global_chat_requests)
    if not args.execute:
        print(json.dumps(plan, indent=2, sort_keys=True))
        return
    if args.max_requests <= 0 or args.max_requests > MAX_EXTENSION_REQUESTS:
        parser.error(f"--max-requests must be between 1 and {MAX_EXTENSION_REQUESTS}")
    if not plan["preflight_ok"]:
        parser.exit(2, "Embedding or prefetched-hit preflight is incomplete.\n")
    if not API_BASE or not API_KEY:
        parser.exit(2, "Shared dialogue API configuration is missing.\n")
    status = _run(root, plan, base, transport=httpx.HTTPTransport(retries=5))
    print(json.dumps(status, indent=2, sort_keys=True), flush=True)
    if status["status"] not in ("complete_extension_stage", "budget_cap"):
        raise SystemExit(2)


if __name__ == "__main__":
    main()

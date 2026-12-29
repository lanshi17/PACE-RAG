"""Run the repeat-1 MedHopQA i-MedRAG top-20 baseline without Ours.

Uses the existing repeat-1 protocol namespace and a separate top-20 output
directory. Reasoning and query-vector caches are reused from the earlier
i-MedRAG runs; only new reasoning prompts or final answers consume the bounded
dialogue allowance.
"""

from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
import fcntl
import json
import os
from pathlib import Path
from typing import Any

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa
from benchmark.medical.evals.e3_multihop import build_gold_map
from benchmark.medical.evals.metrics import complete_evidence_recall, evidence_recall
from benchmark.medical.retrievers.base import _rrf_fuse
from benchmark.medical.retrievers.shared_api import SharedAPIIndex
from benchmark.medical.runner import run_bounded_e3_medhop_imedrag as old
from benchmark.medical.runner.harness import _record, _reusable
from benchmark.medical.runner.run_baseline_comparison_top10 import _protocol, _root
from benchmark.medical.runner.run_bounded_e1_priority import _ConcurrentModels
from benchmark.medical.runner.run_bounded_e5 import _Stopped
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
from benchmark.medical.systems.agentic import IMedRAG, _follow_up_terms

K = 20
REPEATS = 1
MAX_ROUNDS = 3
AVAILABLE_CHAT_REQUESTS = 378  # 78 prior attempts + 300 newly authorized; 36 slack
WORKERS = 16
OLD_ROOT = "b007e26413214ae5b4d728ccd76d43dd1dc28824c3d7398b05794a6dcf3a78d7"


def _paths(base: SharedAPIIndex, system: IMedRAG, records: list[Any], models: _ConcurrentModels,
           cache: old._ReasoningCache) -> tuple[dict[str, dict[str, Any]] | None, _Stopped | None]:
    unique = list(dict.fromkeys(record.question for record in records))
    states = {q: {"queries": [], "rankings": [], "pending": None, "done": False} for q in unique}
    for question in unique:
        hits = system.retrieve(question, K)
        states[question]["queries"].append(question)
        states[question]["rankings"].append(hits)
        if not hits:
            states[question]["done"] = True
    first = [(q, states[q]["rankings"][0]) for q in unique if not states[q]["done"]]
    texts, error = old._run_reasoning_requests(first, system, models, cache)
    if error:
        return None, error
    for q in unique:
        s = states[q]
        if s["done"]:
            continue
        terms = _follow_up_terms(q, s["rankings"][0], texts[q])
        if not terms:
            s["done"] = True
            continue
        nxt = f"{q} {' '.join(terms)}"
        if nxt in s["queries"]:
            s["done"] = True
        else:
            s["pending"] = nxt
    pending = [states[q]["pending"] for q in unique if not states[q]["done"]]
    if pending:
        try:
            base.prepare_queries(pending)
        except Exception as exc:
            return None, _Stopped("embeddings", f"local_error:{type(exc).__name__}")
    second_requests = []
    for q in unique:
        s = states[q]
        if s["done"]:
            continue
        query = s["pending"]
        s["queries"].append(query)
        hits = system.retrieve(query, K)
        s["rankings"].append(hits)
        if not hits:
            s["done"] = True
        else:
            second_requests.append((q, hits))
    second, error = old._run_reasoning_requests(second_requests, system, models, cache)
    if error:
        return None, error
    for q, hits in second_requests:
        s = states[q]
        terms = _follow_up_terms(q, hits, second[q])
        if not terms:
            s["done"] = True
            continue
        nxt = f"{q} {' '.join(terms)}"
        if nxt in s["queries"]:
            s["done"] = True
        else:
            s["pending"] = nxt
    pending2 = [states[q]["pending"] for q in unique if not states[q]["done"]]
    if pending2:
        try:
            base.prepare_queries(pending2)
        except Exception as exc:
            return None, _Stopped("embeddings", f"local_error:{type(exc).__name__}")
    for q in unique:
        s = states[q]
        if s["done"]:
            continue
        s["queries"].append(s["pending"])
        s["rankings"].append(system.retrieve(s["pending"], K))
        s["done"] = True
    result: dict[str, dict[str, Any]] = {}
    for q in unique:
        fused = _rrf_fuse(states[q]["rankings"], 60)[:K]
        block, evidence = system._context_and_hits(fused)
        result[q] = {"queries": states[q]["queries"], "context_block": block,
                     "evidence": evidence, "evidence_chunk_ids": [h.chunk_id for h in evidence]}
    return result, None


def _write_rows(path: Path, rows: dict[str, dict[str, Any]]) -> None:
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        for row in sorted(rows.values(), key=lambda r: r["qid"]):
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    tmp.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base",
                          embedder=lambda texts: (_ for _ in ()).throw(RuntimeError("embedding network disabled")))
    if base.corpus_fingerprint != _FROZEN_FINGERPRINT:
        parser.exit(2, "Medical base corpus differs from frozen benchmark.\n")
    protocol = _protocol(base)
    root = _root(protocol)
    out = root / "imedrag_panel_top20"
    if not args.execute:
        print(json.dumps({"protocol": root.name, "top_k": K, "repeats": REPEATS, "questions": 342,
                          "final_slots": 342, "available_chat_requests": AVAILABLE_CHAT_REQUESTS,
                          "ours_included": False, "output": str(out)}, indent=2))
        return
    out.mkdir(parents=True, exist_ok=True)
    rows_path = out / "items.jsonl"
    attempts_path = out / "attempts.jsonl"
    successes_path = out / "successes.jsonl"
    reasoning_path = out / "reasoning.jsonl"
    with (root / ".imedrag_top20.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rows: dict[str, dict[str, Any]] = {}
        if rows_path.exists():
            for line in rows_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    rows[row["qid"]] = row
        prior_attempts = old._count_attempts(attempts_path)
        remaining = AVAILABLE_CHAT_REQUESTS - prior_attempts
        if remaining <= 0 and len(rows) < 342:
            parser.exit(2, "Authorized chat allowance is exhausted.\n")
        models = _ConcurrentModels(limit=max(remaining, 0), ledger_path=successes_path,
                                   attempts_path=attempts_path)
        cache = old._ReasoningCache(reasoning_path)
        old_cache = old._ReasoningCache(Path("eval/src/benchmark/medical/results/shared_api_qa") / OLD_ROOT / "e3" / "imedrag_reasoning.jsonl")
        for key, text in old_cache.values.items():
            cache.set(key, text)
        records = load_medhopqa("validation")
        gold_map = build_gold_map(base, "validation")
        if set(gold_map) != {r.qid for r in records}:
            parser.exit(2, "MedHopQA gold map mismatch.\n")
        first_error: _Stopped | None = None
        system = IMedRAG(base, max_rounds=MAX_ROUNDS)
        paths, error = _paths(base, system, records, models, cache)
        if error:
            first_error = error
        elif paths is not None:
            pending = [r for r in records if not (r.qid in rows and _reusable(rows[r.qid]))]
            futures: dict[Future[dict[str, Any]], str] = {}
            def task(record: Any) -> dict[str, Any]:
                if models._stop.is_set():
                    raise _Stopped("chat/completions", "stopped_after_error")
                path = paths[record.question]
                prompt = system._format_mcq_prompt(record, path["context_block"])
                raw = models.complete(prompt)
                from benchmark.medical.systems.base import SystemOutput
                output = SystemOutput(answer_text=raw, choice=system.extract_choice(raw, list(record.choices)),
                                      contexts=path["evidence"], citations=[h.chunk_id for h in path["evidence"]],
                                      meta={"retrieval_queries": path["queries"]})
                row = _record("imedrag", record, K, 0, output, None)
                row["evidence_recall"] = evidence_recall(row["context_ids"], gold_map[record.qid])
                row["complete_evidence_recall"] = complete_evidence_recall(row["context_ids"], gold_map[record.qid])
                return row
            with ThreadPoolExecutor(max_workers=WORKERS) as executor:
                index = 0
                while index < len(pending) or futures:
                    while index < len(pending) and len(futures) < WORKERS and not models._stop.is_set():
                        record = pending[index]
                        index += 1
                        futures[executor.submit(task, record)] = record.qid
                    if not futures:
                        break
                    done, _ = wait(futures, return_when=FIRST_COMPLETED)
                    for future in done:
                        qid = futures.pop(future)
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
                        rows[qid] = row
                        _write_rows(rows_path, rows)
                        if len(rows) % 10 == 0:
                            print(f"[imedrag-top20] rows={len(rows)} attempts={prior_attempts + models.requests['chat/completions']}/{AVAILABLE_CHAT_REQUESTS}", flush=True)
        models.close()
        _write_rows(rows_path, rows)
        status = {"protocol": root.name, "status": "complete" if len(rows) == 342 and first_error is None else "incomplete",
                  "valid_rows": len(rows), "expected_rows": 342, "top_k": K, "repeats": REPEATS,
                  "ours_included": False, "requests": dict(models.requests),
                  "reported_usage_tokens": dict(models.usage_tokens),
                  "responses_reporting_usage": dict(models.usage_responses),
                  "prior_attempts": prior_attempts, "updated_attempts": prior_attempts + models.requests["chat/completions"],
                  "available_chat_requests": AVAILABLE_CHAT_REQUESTS,
                  "remaining_chat_requests": AVAILABLE_CHAT_REQUESTS - (prior_attempts + models.requests["chat/completions"])}
        if first_error is not None:
            status.update(reason=first_error.reason, http_status=first_error.http_status)
        (out / "status.json").write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(status, indent=2), flush=True)
        if status["status"] != "complete":
            raise SystemExit(2)


if __name__ == "__main__":
    main()

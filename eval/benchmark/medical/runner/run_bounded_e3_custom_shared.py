"""Run the eight-system shared-API self-built multi-hop panel under a dialogue cap."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.evals.e3_multihop import _load_e3, _summarize_e3, prepare_custom_multihop
from benchmark.medical.evals.metrics import complete_evidence_recall, evidence_recall
from benchmark.medical.infra import API_BASE, API_KEY, COMPLETION_MODEL, TEMPERATURE, cache_get, cache_set
from benchmark.medical.retrievers.base import get_reranker
from benchmark.medical.retrievers.shared_api import SharedAPIIndex, _digest
from benchmark.medical.runner.harness import RESULTS, _gen_key, _record, _reusable, save_results
from benchmark.medical.runner.run_bounded_e5 import _Models, _Stopped
from benchmark.medical.runner.run_full import build_all_systems
from benchmark.medical.runner.run_shared_qa import REPEATS, _hash, _settings
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT

SYSTEMS = ("bm25", "dense", "hybrid", "imedrag", "lightrag", "hipporag2", "bgrag", "ours")
KS = (5, 10, 20)
PRIOR_CHAT_REQUESTS = 3011  # 2921 before this round + 90 for BM25 top-20
TOTAL_CHAT_BUDGET = 4000
TOTAL_E3_CUSTOM_CAP = 989  # 4000 - 3011, including any retry/resume attempts
MAX_EMBEDDING_REQUESTS = 200
SCHEDULED_FINAL_SLOTS = len(SYSTEMS) * 10 * len(KS) * REPEATS
MAX_ADDITIONAL_IMEDRAG_CALLS = 10 * len(KS) * REPEATS * 2  # max_rounds=3 -> 2 follow-ups


def _protocol(base: SharedAPIIndex) -> dict:
    questions = {**load_mirage(), "medhopqa": load_medhopqa()}
    return {
        **_settings(base, questions),
        "scope": "bounded_e3_custom_shared",
        "systems": list(SYSTEMS),
        "top_ks": list(KS),
        "repeats": REPEATS,
        "scheduled_final_slots": SCHEDULED_FINAL_SLOTS,
        "max_additional_imedrag_calls": MAX_ADDITIONAL_IMEDRAG_CALLS,
        "prior_chat_requests": PRIOR_CHAT_REQUESTS,
        "total_chat_budget": TOTAL_CHAT_BUDGET,
        "max_embedding_requests": MAX_EMBEDDING_REQUESTS,
        "transport_policy": "serial, zero retries, stop at first error; IMedRAG follow-up uses bounded chat",
    }


def _plan(base: SharedAPIIndex, protocol: dict) -> dict:
    aug, records, _ = prepare_custom_multihop(base)
    assert isinstance(aug, SharedAPIIndex)
    root = RESULTS / "shared_api_qa" / _hash(protocol)
    cumulative_path = root / "status.cumulative.json"
    prior = json.loads(cumulative_path.read_text(encoding="utf-8")) if cumulative_path.exists() else None
    prior_used = prior["requests"]["chat/completions"] if prior else 0
    prior_emb = prior["requests"]["embeddings"] if prior else 0
    remaining = TOTAL_CHAT_BUDGET - PRIOR_CHAT_REQUESTS - prior_used
    missing = 0
    # Check that all corpus batches are cached; direct custom-question query vectors are also cached.
    for start in range(0, len(aug.chunks), 64):
        batch = [chunk.text for chunk in aug.chunks[start:start + 64]]
        if not (aug._batch_dir / f"{_digest(batch)}.npy").is_file():
            missing += 1
    for record in records:
        if not (aug._batch_dir / f"{_digest([record.question])}.npy").is_file():
            missing += 1
    return {
        "protocol": root.name,
        "systems": list(SYSTEMS),
        "questions": len(records),
        "top_ks": list(KS),
        "repeats": REPEATS,
        "scheduled_final_slots": SCHEDULED_FINAL_SLOTS,
        "max_additional_imedrag_calls": MAX_ADDITIONAL_IMEDRAG_CALLS,
        "max_actual_chat_calls": SCHEDULED_FINAL_SLOTS + MAX_ADDITIONAL_IMEDRAG_CALLS,
        "prior_chat_requests": PRIOR_CHAT_REQUESTS + prior_used,
        "prior_e3_custom_requests": prior_used,
        "remaining_chat_budget_before_run": remaining,
        "request_limits": {"embeddings": max(0, MAX_EMBEDDING_REQUESTS - prior_emb),
                           "chat/completions": max(0, min(TOTAL_E3_CUSTOM_CAP - prior_used, remaining))},
        "missing_embedding_keys": missing,
        "preflight_ok": missing == 0 and remaining > 0,
    }


def _bounded_chat(models: _Models):
    def complete(messages, *, model=None, temperature=TEMPERATURE, max_tokens=1024, retries=None):
        if retries is not None and retries < 0:
            raise ValueError(f"Unexpected IMedRAG retries: {retries}")
        if model not in (None, COMPLETION_MODEL):
            raise ValueError(f"Unexpected IMedRAG model: {model}")
        if temperature != TEMPERATURE:
            raise ValueError(f"Unexpected IMedRAG temperature: {temperature}")
        return models.complete(messages, max_tokens=max_tokens)
    return complete


def _run(root: Path, protocol: dict, plan: dict, base: SharedAPIIndex, models: _Models) -> dict:
    root.mkdir(parents=True, exist_ok=True)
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
        (root / "plan.json").write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        prior_path = root / "status.cumulative.json"
        prior = json.loads(prior_path.read_text(encoding="utf-8")) if prior_path.exists() else {
            "requests": {"embeddings": 0, "chat/completions": 0},
            "reported_usage_tokens": {"embeddings": 0, "chat/completions": 0},
            "responses_reporting_usage": {"embeddings": 0, "chat/completions": 0},
            "prior_chat_requests_before_e3_custom": PRIOR_CHAT_REQUESTS,
            "runs": [],
        }
        status: dict[str, object] = {"protocol": root.name, "status": "stopped_local_error"}
        try:
            aug, records, gold_map = prepare_custom_multihop(base, embedder=models.embed)
            assert isinstance(aug, SharedAPIIndex)
            all_systems = build_all_systems(base)
            if get_reranker() is None:
                raise RuntimeError("Shared E3 custom requires the fixed BGE cross-encoder")
            all_systems["hybrid"].REQUIRE_RERANKER = True
            systems = {name: all_systems[name].with_index(aug) for name in SYSTEMS}
            output = root / "e3"
            output.mkdir(parents=True, exist_ok=True)
            raw_path = output / "e3_custom_raw.jsonl"
            merged = {(r["system"], r["qid"], r["k"], r["repeat"]): r for r in _load_e3(raw_path)}

            def checkpoint() -> None:
                tmp = raw_path.with_suffix(".tmp")
                save_results(list(merged.values()), tmp)
                tmp.replace(raw_path)

            cache_kind = f"gen-{root.name}"
            with patch("benchmark.medical.systems.agentic.chat_completion", _bounded_chat(models)):
                for sys_name in SYSTEMS:
                    system = systems[sys_name]
                    for k in KS:
                        for rep in range(REPEATS):
                            pending = [rec for rec in records
                                       if not _reusable(merged.get((sys_name, rec.qid, k, rep)))]
                            if not pending:
                                continue
                            for rec in pending:
                                cache_key = json.dumps(
                                    (aug.corpus_fingerprint, rec.dataset, _gen_key(sys_name, rec.qid, k, rep)),
                                    ensure_ascii=False,
                                )
                                cached = cache_get(cache_kind, cache_key)
                                if _reusable(cached):
                                    assert isinstance(cached, dict)
                                    row: dict[str, Any] = cached
                                else:
                                    out = system.answer_question(rec, k, models.complete)
                                    row = _record(sys_name, rec, k, rep, out, None)
                                    gold = gold_map[rec.qid]
                                    row["evidence_recall"] = evidence_recall(row["context_ids"], gold)
                                    row["complete_evidence_recall"] = complete_evidence_recall(row["context_ids"], gold)
                                    row["eval"] = "e3_custom"
                                    cache_set(cache_kind, cache_key, row)
                                merged[sys_name, rec.qid, k, rep] = row
                            checkpoint()
                            print(f"[e3_custom] {sys_name} k{k} r{rep} done; merged={len(merged)} req={models.accounting()['requests']['chat/completions']}", flush=True)
                if len(merged) != SCHEDULED_FINAL_SLOTS:
                    raise RuntimeError(f"Unexpected merged row count: {len(merged)} != {SCHEDULED_FINAL_SLOTS}")
                checkpoint()
                summary = _summarize_e3("e3_custom", list(merged.values()), gold_map.keys(), REPEATS, output_dir=output)
                if len(summary["cells"]) != len(SYSTEMS) * len(KS) or any(not c["complete"] for c in summary["cells"].values()):
                    raise RuntimeError("E3 custom summary is incomplete")
                status["e3_custom"] = "complete"
                status["cells"] = len(summary["cells"])
                status["paired_contrasts"] = len(summary["paired_ours_minus_baseline"])
                status["status"] = "complete"
        except _Stopped as exc:
            status.update(status="stopped", operation=exc.operation, reason=exc.reason, http_status=exc.http_status)
        finally:
            acct = models.accounting()
            combined = {
                "protocol": root.name,
                "status": status["status"],
                "prior_chat_requests_before_e3_custom": PRIOR_CHAT_REQUESTS,
                "requests": {op: prior["requests"][op] + acct["requests"][op] for op in ("embeddings", "chat/completions")},
                "reported_usage_tokens": {op: prior["reported_usage_tokens"][op] + acct["reported_usage_tokens"][op] for op in ("embeddings", "chat/completions")},
                "responses_reporting_usage": {op: prior["responses_reporting_usage"][op] + acct["responses_reporting_usage"][op] for op in ("embeddings", "chat/completions")},
                "cumulative_chat_requests": PRIOR_CHAT_REQUESTS + prior["requests"]["chat/completions"] + acct["requests"]["chat/completions"],
                "remaining_chat_budget": TOTAL_CHAT_BUDGET - (PRIOR_CHAT_REQUESTS + prior["requests"]["chat/completions"] + acct["requests"]["chat/completions"]),
                "runs": prior.get("runs", []) + [{"status": status["status"], "requests": acct["requests"], "reported_usage_tokens": acct["reported_usage_tokens"]}],
                "stages": {"e3_custom": status.get("e3_custom", "incomplete"), "cells": status.get("cells"), "paired_contrasts": status.get("paired_contrasts")},
            }
            prior_path.write_text(json.dumps(combined, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            (root / "status.json").write_text(json.dumps(status | acct, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Send authorized requests; default is offline preflight")
    args = parser.parse_args()
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if base.corpus_fingerprint != _FROZEN_FINGERPRINT:
        parser.exit(2, "Medical base corpus differs from the frozen benchmark.\n")
    protocol = _protocol(base)
    plan = _plan(base, protocol)
    if not args.execute:
        print(json.dumps(plan, indent=2))
        return
    if not plan["preflight_ok"]:
        parser.exit(2, "Shared embedding preflight is incomplete or dialogue budget is exhausted.\n")
    if not API_BASE or not API_KEY:
        parser.exit(2, "Shared model API configuration is missing.\n")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    root = RESULTS / "shared_api_qa" / _hash(protocol)
    base._batch_dir.mkdir(parents=True, exist_ok=True)
    base_lock = base._batch_dir / f"{base.corpus_fingerprint}.authorized-base.lock"
    print(f"[bounded-e3-custom] root {root}", flush=True)
    with base_lock.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with httpx.Client(headers={"Authorization": f"Bearer {API_KEY}"},
                          timeout=httpx.Timeout(120, connect=30), follow_redirects=False,
                          transport=httpx.HTTPTransport(retries=0)) as client:
            models = _Models(client, limits=plan["request_limits"], embedding_interval=1.0)
            status = _run(root, protocol, plan, base, models)
    print(json.dumps(status, indent=2), flush=True)
    if status["status"] != "complete":
        raise SystemExit(2)


if __name__ == "__main__":
    main()

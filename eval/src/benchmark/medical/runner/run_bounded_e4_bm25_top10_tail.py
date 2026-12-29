"""Add BM25 top-10 for 5%/10% ratios using the existing top-10 cache root."""

from __future__ import annotations

import argparse
import fcntl
import json
import math
import os
from pathlib import Path

import httpx

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.evals.e4_update import _EVENT_TYPES, apply_events, build_dynamic_corpus, eval_update
from benchmark.medical.infra import API_BASE, API_KEY
from benchmark.medical.retrievers.shared_api import SharedAPIIndex, _BATCH, _digest
from benchmark.medical.runner.harness import GenerationRun
from benchmark.medical.runner.run_bounded_e5 import _Models, _Stopped
from benchmark.medical.runner.run_shared_qa import _hash
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
from benchmark.medical.systems.baselines import BM25RAG
from benchmark.medical.systems.context import evidence_encoder
from benchmark.medical.systems.ours import OursPACE

RATIOS = (0.05, 0.10)
KS = (10,)
REPEATS = 3
SYSTEMS = ("bm25", "ours")
PRIOR_CHAT_REQUESTS = 1423
TOTAL_CHAT_BUDGET = 1500
NEW_REQUEST_LIMIT = 75
CACHE_ROOT = Path(
    "eval/src/benchmark/medical/results/shared_api_qa/"
    "9a5d26566f180a17ce06e7c9c34d55042d761efa618dbe4fe0583340c32f1a48"
)


def _plan(index: SharedAPIIndex) -> dict:
    from benchmark.medical.evals.e4_update import build_update_questions

    corpus = build_dynamic_corpus()
    question_count = 0
    snapshot_batches = set()
    for kind in _EVENT_TYPES:
        events = [event for event in corpus["events"] if event["event_type"] == kind]
        for ratio in RATIOS:
            count = math.ceil(len(events) * ratio)
            question_count += count * (2 if kind == "conflict" else 1)
            chunks = apply_events(corpus["base_chunks"], events, count)
            for start in range(0, len(chunks), _BATCH):
                snapshot_batches.add(_digest([chunk.text for chunk in chunks[start:start + _BATCH]]))
    stems = {row["question"] for row in build_update_questions()}
    query_keys = {_digest([stem]) for stem in stems}
    missing = sum(not (index._batch_dir / f"{key}.npy").is_file() for key in snapshot_batches | query_keys)
    scheduled = len(SYSTEMS) * question_count * len(KS) * REPEATS
    new_bm25 = question_count * len(KS) * REPEATS
    if new_bm25 != NEW_REQUEST_LIMIT:
        raise RuntimeError("BM25 top-10 tail schedule differs from the cap")
    if PRIOR_CHAT_REQUESTS + new_bm25 > TOTAL_CHAT_BUDGET:
        raise RuntimeError("BM25 top-10 tail exceeds the cumulative dialogue budget")
    return {
        "systems": list(SYSTEMS), "top_ks": list(KS), "ratios": list(RATIOS),
        "event_types": list(_EVENT_TYPES), "repeats": REPEATS,
        "question_instances": question_count,
        "scheduled_attempts_including_cached_ours": scheduled,
        "new_bm25_attempts": new_bm25,
        "expected_ours_cache_hits": scheduled - new_bm25,
        "request_limits": {"embeddings": 0, "chat/completions": NEW_REQUEST_LIMIT},
        "prior_chat_requests": PRIOR_CHAT_REQUESTS,
        "cumulative_chat_request_limit": TOTAL_CHAT_BUDGET,
        "snapshot_embedding_keys": len(snapshot_batches), "query_embedding_keys": len(query_keys),
        "missing_embedding_keys": missing, "preflight_ok": missing == 0,
    }


def _index_factory(models: _Models):
    def make(chunks):
        return SharedAPIIndex(chunks, cache_tag="medical-e4", embedder=models.embed)
    return make


def _run(root: Path, plan: dict, models: _Models) -> dict:
    output = root / "e4" / "top10_bm25_5_10"
    output.mkdir(parents=True, exist_ok=True)
    (output / "plan.json").write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    status: dict[str, object] = {"cache_root": root.name, "status": "stopped_local_error"}
    try:
        if (output / "summary.json").exists():
            if not (output / "items.jsonl").is_file():
                raise RuntimeError("BM25 tail summary exists without raw rows")
            status["top10_bm25_tail"] = "already_published"
        else:
            base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base", embedder=models.embed)
            eval_update(
                {"bm25": BM25RAG(base), "ours": OursPACE(base)},
                ratios=RATIOS, concurrency=1, ks=KS, repeats=REPEATS,
                event_types=_EVENT_TYPES, output_dir=output, run=GenerationRun(root),
                index_factory=_index_factory(models), complete=models.complete,
            )
            status["top10_bm25_tail"] = "complete"
        status["status"] = "complete"
    except _Stopped as exc:
        status.update(status="stopped", operation=exc.operation, reason=exc.reason, http_status=exc.http_status)
    finally:
        status.update(models.accounting())
        (output / "status.json").write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Send authorized requests; default is offline preflight")
    args = parser.parse_args()
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if base.corpus_fingerprint != _FROZEN_FINGERPRINT:
        parser.exit(2, "Medical base corpus differs from the frozen benchmark.\n")
    plan = _plan(base)
    if not args.execute:
        print(json.dumps(plan, indent=2))
        return
    if not plan["preflight_ok"]:
        parser.exit(2, "Shared embedding preflight is incomplete; refusing to send dialogue requests.\n")
    if not API_BASE or not API_KEY:
        parser.exit(2, "Shared model API configuration is missing.\n")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    evidence_encoder()
    root = CACHE_ROOT.resolve()
    if not (root / "protocol.json").exists() or _hash(json.loads((root / "protocol.json").read_text(encoding="utf-8"))) != root.name:
        parser.exit(2, "Existing top-10 protocol root is missing or invalid.\n")
    base._batch_dir.mkdir(parents=True, exist_ok=True)
    base_lock = base._batch_dir / f"{base.corpus_fingerprint}.authorized-base.lock"
    print(f"[bounded-e4-bm25-tail] cache root {root}", flush=True)
    with base_lock.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with httpx.Client(headers={"Authorization": f"Bearer {API_KEY}"},
                          timeout=httpx.Timeout(120, connect=30), follow_redirects=False,
                          transport=httpx.HTTPTransport(retries=0)) as client:
            models = _Models(client, limits={"embeddings": 0, "chat/completions": NEW_REQUEST_LIMIT})
            status = _run(root, plan, models)
    print(json.dumps(status, indent=2), flush=True)
    if status["status"] != "complete":
        raise SystemExit(2)


if __name__ == "__main__":
    main()

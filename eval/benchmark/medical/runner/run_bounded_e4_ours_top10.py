"""Run Ours Full at top-10 on the small E4 panel within the remaining dialogue budget."""

from __future__ import annotations

import argparse
import fcntl
import json
import math
import os
from pathlib import Path

import httpx

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.evals.e4_update import (
    _EVENT_TYPES, apply_events, build_dynamic_corpus, build_update_questions, eval_update,
)
from benchmark.medical.infra import API_BASE, API_KEY
from benchmark.medical.retrievers.shared_api import SharedAPIIndex, _BATCH, _digest
from benchmark.medical.runner.harness import RESULTS, GenerationRun
from benchmark.medical.runner.run_bounded_e5 import _Models, _Stopped
from benchmark.medical.runner.run_shared_qa import REPEATS, _hash, _settings
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
from benchmark.medical.systems.context import evidence_encoder
from benchmark.medical.systems.ours import OursPACE

RATIOS = (0.01, 0.05, 0.10)
KS = (10,)
LIMITS = {"embeddings": 0, "chat/completions": 90}
PRIOR_CHAT_REQUESTS = 883
TOTAL_CHAT_BUDGET = 1000


def _plan(index: SharedAPIIndex) -> dict:
    corpus = build_dynamic_corpus()
    questions = build_update_questions()
    stems = {row["question"] for row in questions}
    snapshot_batches = set()
    question_count = 0
    for kind in _EVENT_TYPES:
        events = [event for event in corpus["events"] if event["event_type"] == kind]
        for ratio in RATIOS:
            count = math.ceil(len(events) * ratio)
            question_count += count * (2 if kind == "conflict" else 1)
            chunks = apply_events(corpus["base_chunks"], events, count)
            for start in range(0, len(chunks), _BATCH):
                snapshot_batches.add(_digest([chunk.text for chunk in chunks[start:start + _BATCH]]))
    query_keys = {_digest([stem]) for stem in stems}
    missing = sum(not (index._batch_dir / f"{key}.npy").is_file() for key in snapshot_batches | query_keys)
    scheduled = question_count * len(KS) * REPEATS
    if scheduled > LIMITS["chat/completions"]:
        raise RuntimeError("Ours top-10 schedule exceeds the remaining dialogue cap")
    if PRIOR_CHAT_REQUESTS + scheduled > TOTAL_CHAT_BUDGET:
        raise RuntimeError("Ours top-10 schedule exceeds the cumulative dialogue budget")
    return {
        "systems": ["ours"], "top_ks": list(KS), "ratios": list(RATIOS),
        "event_types": list(_EVENT_TYPES), "repeats": REPEATS,
        "question_instances": question_count, "scheduled_attempts": scheduled,
        "request_limits": LIMITS, "prior_chat_requests": PRIOR_CHAT_REQUESTS,
        "cumulative_chat_request_cap": TOTAL_CHAT_BUDGET,
        "snapshot_embedding_keys": len(snapshot_batches),
        "query_embedding_keys": len(query_keys),
        "missing_embedding_keys": missing, "preflight_ok": missing == 0,
    }


def _index_factory(models: _Models):
    def make(chunks):
        return SharedAPIIndex(chunks, cache_tag="medical-e4", embedder=models.embed)
    return make


def _run(root: Path, protocol: dict, plan: dict, models: _Models) -> dict:
    root.mkdir(parents=True, exist_ok=True)
    manifest = root / "protocol.json"
    if manifest.exists():
        if _hash(json.loads(manifest.read_text(encoding="utf-8"))) != root.name:
            raise ValueError("Existing protocol manifest differs from its namespace")
    else:
        with manifest.open("x", encoding="utf-8") as stream:
            json.dump(protocol, stream, indent=2, sort_keys=True)
            stream.write("\n")
    (root / "plan.json").write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    status: dict[str, object] = {"protocol": root.name, "status": "stopped_local_error"}
    try:
        base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base", embedder=models.embed)
        output = root / "e4" / "ours_top10"
        if (output / "summary.json").exists():
            if not (output / "items.jsonl").is_file():
                raise RuntimeError("Ours top-10 summary exists without raw rows")
            status["e4_ours_top10"] = "already_published"
        else:
            eval_update(
                {"ours": OursPACE(base)}, ratios=RATIOS, concurrency=1, ks=KS, repeats=REPEATS,
                event_types=_EVENT_TYPES, output_dir=output, run=GenerationRun(root),
                index_factory=_index_factory(models), complete=models.complete,
            )
            status["e4_ours_top10"] = "complete"
        status["status"] = "complete"
    except _Stopped as exc:
        status.update(status="stopped", operation=exc.operation, reason=exc.reason, http_status=exc.http_status)
    finally:
        status.update(models.accounting())
        (root / "status.json").write_text(json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8")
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
    protocol = {
        **_settings(base, {**load_mirage(), "medhopqa": load_medhopqa()}),
        "scope": "bounded_e4_ours_top10", "systems": ["ours"], "top_ks": list(KS),
        "ratios": list(RATIOS), "event_types": list(_EVENT_TYPES), "repeats": REPEATS,
        "scheduled_attempts": plan["scheduled_attempts"],
        "transport_policy": "serial, zero retries, stop at first error",
    }
    root = RESULTS / "shared_api_qa" / _hash(protocol)
    base._batch_dir.mkdir(parents=True, exist_ok=True)
    base_lock = base._batch_dir / f"{base.corpus_fingerprint}.authorized-base.lock"
    print(f"[bounded-e4-ours-top10] output {root}", flush=True)
    with base_lock.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with httpx.Client(headers={"Authorization": f"Bearer {API_KEY}"},
                          timeout=httpx.Timeout(120, connect=30), follow_redirects=False,
                          transport=httpx.HTTPTransport(retries=0)) as client:
            models = _Models(client, limits=LIMITS)
            status = _run(root, protocol, plan, models)
    print(json.dumps(status, indent=2), flush=True)
    if status["status"] != "complete":
        raise SystemExit(2)


if __name__ == "__main__":
    main()

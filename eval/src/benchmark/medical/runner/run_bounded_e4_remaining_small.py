"""Complete the remaining required small dynamic-update panels under a hard cap.

Runs: E4 top-20 for the six required systems, BM25 top-10 at 1%, and E7
non-Full freshness ablations for update/retract/conflict. Ours Full top-20
is part of the six required systems. The script never starts E1/E3 or P1 work.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import math
import os
from pathlib import Path
from typing import Any
import httpx

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.evals.e4_update import (
    _EVENT_TYPES, apply_events, build_dynamic_corpus, build_update_questions, eval_update,
)
from benchmark.medical.infra import API_BASE, API_KEY, TOP_KS
from benchmark.medical.retrievers.base import get_reranker
from benchmark.medical.retrievers.shared_api import SharedAPIIndex, _BATCH, _digest
from benchmark.medical.runner.harness import RESULTS, GenerationRun
from benchmark.medical.runner.run_bounded_e5 import _Models, _Stopped
from benchmark.medical.runner.run_shared_qa import REPEATS, _hash, _settings
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
from benchmark.medical.systems.agentic import BGRAGSystem, HippoRAG2System, LightRAGSystem
from benchmark.medical.systems.base import RAGSystem
from benchmark.medical.systems.baselines import BM25RAG, DenseRAG, HybridRAG
from benchmark.medical.systems.context import evidence_encoder
from benchmark.medical.systems.ours import OursPACE, build_ablations

RATIOS = (0.01, 0.05, 0.10)
TOP20_SYSTEMS = ("dense", "hybrid", "lightrag", "hipporag2", "bgrag", "ours")
FRESHNESS_VARIANTS = ("ours_no_m1", "ours_no_m2", "ours_no_m3", "ours_no_m4")
FRESHNESS_EVENT_TYPES = ("update", "retract", "conflict")
FRESHNESS_KS = tuple(TOP_KS)
PREVIOUS_CHAT_REQUESTS = 1498
TOTAL_CHAT_BUDGET = 3000
NEW_REQUEST_LIMIT = 1419
LIMITS = {"embeddings": 0, "chat/completions": NEW_REQUEST_LIMIT}


def _question_count(corpus: dict, event_types: tuple[str, ...], ratios: tuple[float, ...]) -> int:
    total = 0
    for kind in event_types:
        events = [event for event in corpus["events"] if event["event_type"] == kind]
        for ratio in ratios:
            count = math.ceil(len(events) * ratio)
            total += count * (2 if kind == "conflict" else 1)
    return total


def _plan(index: SharedAPIIndex) -> dict:
    corpus = build_dynamic_corpus()
    top20_questions = _question_count(corpus, _EVENT_TYPES, RATIOS)
    bm25_questions = _question_count(corpus, _EVENT_TYPES, (0.01,))
    freshness_questions = _question_count(corpus, FRESHNESS_EVENT_TYPES, RATIOS)
    top20_scheduled = len(TOP20_SYSTEMS) * top20_questions * 3
    bm25_scheduled = bm25_questions * 3
    freshness_scheduled = len(FRESHNESS_VARIANTS) * freshness_questions * len(FRESHNESS_KS) * REPEATS
    scheduled = top20_scheduled + bm25_scheduled + freshness_scheduled
    if (top20_scheduled, bm25_scheduled, freshness_scheduled) != (540, 15, 864):
        raise RuntimeError("Remaining small-panel schedule differs from the authorized cap")
    if scheduled != NEW_REQUEST_LIMIT:
        raise RuntimeError("Remaining small-panel schedule differs from the authorized new-request cap")
    if PREVIOUS_CHAT_REQUESTS + scheduled > TOTAL_CHAT_BUDGET:
        raise RuntimeError("Remaining small-panel schedule exceeds the cumulative dialogue budget")

    snapshot_batches = set()
    for kind in _EVENT_TYPES:
        events = [event for event in corpus["events"] if event["event_type"] == kind]
        for ratio in RATIOS:
            count = math.ceil(len(events) * ratio)
            chunks = apply_events(corpus["base_chunks"], events, count)
            for start in range(0, len(chunks), _BATCH):
                snapshot_batches.add(_digest([chunk.text for chunk in chunks[start:start + _BATCH]]))
    stems = {row["question"] for row in build_update_questions()}
    query_keys = {_digest([stem]) for stem in stems}
    missing = sum(not (index._batch_dir / f"{key}.npy").is_file() for key in snapshot_batches | query_keys)
    return {
        "systems_top20": list(TOP20_SYSTEMS),
        "top20_ks": [20],
        "bm25_top10_ratios": [0.01],
        "freshness_variants": list(FRESHNESS_VARIANTS),
        "freshness_event_types": list(FRESHNESS_EVENT_TYPES),
        "freshness_top_ks": list(FRESHNESS_KS),
        "ratios": list(RATIOS),
        "repeats": REPEATS,
        "e4_top20_question_instances": top20_questions,
        "e4_top20_scheduled_attempts": top20_scheduled,
        "e4_bm25_top10_question_instances": bm25_questions,
        "e4_bm25_top10_scheduled_attempts": bm25_scheduled,
        "e7_freshness_question_instances": freshness_questions,
        "e7_freshness_scheduled_attempts": freshness_scheduled,
        "scheduled_attempts": scheduled,
        "request_limits": LIMITS,
        "prior_chat_requests": PREVIOUS_CHAT_REQUESTS,
        "cumulative_chat_request_budget": TOTAL_CHAT_BUDGET,
        "expected_cumulative_chat_requests": PREVIOUS_CHAT_REQUESTS + scheduled,
        "expected_remaining_budget": TOTAL_CHAT_BUDGET - (PREVIOUS_CHAT_REQUESTS + scheduled),
        "snapshot_embedding_keys": len(snapshot_batches),
        "query_embedding_keys": len(query_keys),
        "missing_embedding_keys": missing,
        "preflight_ok": missing == 0,
    }


def _index_factory(models: _Models):
    def make(chunks):
        return SharedAPIIndex(chunks, cache_tag="medical-e4", embedder=models.embed)
    return make


def _top20_systems(index: SharedAPIIndex) -> dict[str, RAGSystem]:
    systems = {
        "dense": DenseRAG(index),
        "hybrid": HybridRAG(index),
        "lightrag": LightRAGSystem(index),
        "hipporag2": HippoRAG2System(index),
        "bgrag": BGRAGSystem(index),
        "ours": OursPACE(index),
    }
    systems["hybrid"].REQUIRE_RERANKER = True
    return systems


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
    status: dict[str, Any] = {"protocol": root.name, "status": "stopped_local_error", "stages": {}}
    outputs = {
        "top20": root / "e4" / "top20_required",
        "bm25_1": root / "e4" / "top10_bm25_1",
        "freshness_nonfull": root / "e7" / "freshness_nonfull",
    }
    try:
        base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base", embedder=models.embed)
        if (outputs["top20"] / "summary.json").exists():
            if not (outputs["top20"] / "items.jsonl").is_file():
                raise RuntimeError("Top-20 summary exists without raw rows")
            status["stages"]["top20"] = "already_published"
        else:
            if get_reranker() is None:
                raise RuntimeError("Shared E4 requires the fixed BGE cross-encoder")
            eval_update(
                _top20_systems(base), ratios=RATIOS, concurrency=1, ks=(20,), repeats=REPEATS,
                event_types=_EVENT_TYPES, output_dir=outputs["top20"], run=GenerationRun(root),
                index_factory=_index_factory(models), complete=models.complete,
            )
            status["stages"]["top20"] = "complete"

        if (outputs["bm25_1"] / "summary.json").exists():
            if not (outputs["bm25_1"] / "items.jsonl").is_file():
                raise RuntimeError("BM25 top-10 summary exists without raw rows")
            status["stages"]["bm25_1"] = "already_published"
        else:
            eval_update(
                {"bm25": BM25RAG(base)}, ratios=(0.01,), concurrency=1, ks=(10,), repeats=REPEATS,
                event_types=_EVENT_TYPES, output_dir=outputs["bm25_1"], run=GenerationRun(root),
                index_factory=_index_factory(models), complete=models.complete,
            )
            status["stages"]["bm25_1"] = "complete"

        if (outputs["freshness_nonfull"] / "summary.json").exists():
            if not (outputs["freshness_nonfull"] / "items.jsonl").is_file():
                raise RuntimeError("Freshness non-Full summary exists without raw rows")
            status["stages"]["freshness_nonfull"] = "already_published"
        else:
            variants = {
                name: system for name, system in build_ablations(base).items()
                if name in FRESHNESS_VARIANTS
            }
            if set(variants) != set(FRESHNESS_VARIANTS):
                raise RuntimeError("Freshness ablation variants are incomplete")
            eval_update(
                variants, ratios=RATIOS, concurrency=1, ks=FRESHNESS_KS, repeats=REPEATS,
                event_types=FRESHNESS_EVENT_TYPES, output_dir=outputs["freshness_nonfull"],
                run=GenerationRun(root), index_factory=_index_factory(models), complete=models.complete,
            )
            status["stages"]["freshness_nonfull"] = "complete"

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
        "scope": "bounded_e4_remaining_small",
        "e4_top20_systems": plan["systems_top20"], "e4_top20_top_ks": plan["top20_ks"],
        "e4_bm25_top10_ratios": plan["bm25_top10_ratios"],
        "freshness_variants": plan["freshness_variants"],
        "freshness_event_types": plan["freshness_event_types"],
        "freshness_top_ks": plan["freshness_top_ks"],
        "ratios": plan["ratios"], "repeats": plan["repeats"],
        "scheduled_attempts": plan["scheduled_attempts"],
        "transport_policy": "serial, zero retries, stop at first error",
    }
    root = RESULTS / "shared_api_qa" / _hash(protocol)
    base._batch_dir.mkdir(parents=True, exist_ok=True)
    base_lock = base._batch_dir / f"{base.corpus_fingerprint}.authorized-base.lock"
    print(f"[bounded-e4-remaining-small] output {root}", flush=True)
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

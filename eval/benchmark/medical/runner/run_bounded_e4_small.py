"""Plan or run the small dynamic-update panel with a hard shared-dialogue cap."""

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
from benchmark.medical.infra import API_BASE, API_KEY, TOP_KS
from benchmark.medical.retrievers.base import get_reranker
from benchmark.medical.retrievers.shared_api import SharedAPIIndex, _BATCH, _digest
from benchmark.medical.runner.harness import RESULTS, GenerationRun
from benchmark.medical.runner.run_full import build_all_systems
from benchmark.medical.runner.run_bounded_e5 import _Models, _Stopped
from benchmark.medical.runner.run_shared_qa import REPEATS, _E4_SYSTEMS, _hash, _settings
from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
from benchmark.medical.systems.context import evidence_encoder
from benchmark.medical.systems.ours import build_ablations

RATIOS = (0.01, 0.05, 0.10)
E4_KS = (5,)
FRESHNESS_KS = TOP_KS
FRESHNESS_EVENT_TYPES = ("insert",)
FRESHNESS_VARIANTS = ("ours_full", "ours_no_m1", "ours_no_m2", "ours_no_m3", "ours_no_m4")
LIMITS = {"embeddings": 0, "chat/completions": 1000}


def _selected_counts() -> dict[str, int]:
    corpus = build_dynamic_corpus()
    counts: dict[str, int] = {}
    for kind in _EVENT_TYPES:
        events = [event for event in corpus["events"] if event["event_type"] == kind]
        for ratio in RATIOS:
            count = math.ceil(len(events) * ratio)
            counts[f"{kind}|{ratio}"] = count * (2 if kind == "conflict" else 1)
    return counts


def _plan(index: SharedAPIIndex) -> dict:
    corpus = build_dynamic_corpus()
    questions = build_update_questions()
    stems = {row["question"] for row in questions}
    snapshot_batches = set()
    for kind in _EVENT_TYPES:
        events = [event for event in corpus["events"] if event["event_type"] == kind]
        for ratio in RATIOS:
            count = math.ceil(len(events) * ratio)
            chunks = apply_events(corpus["base_chunks"], events, count)
            for start in range(0, len(chunks), _BATCH):
                snapshot_batches.add(_digest([chunk.text for chunk in chunks[start:start + _BATCH]]))
    query_keys = {_digest([stem]) for stem in stems}
    missing_embeddings = sum(not (index._batch_dir / f"{key}.npy").is_file() for key in snapshot_batches | query_keys)
    counts = _selected_counts()
    e4_questions = sum(counts.values())
    insert_questions = sum(count for key, count in counts.items() if key.startswith("insert|"))
    e4_scheduled = len(_E4_SYSTEMS) * e4_questions * len(E4_KS) * REPEATS
    freshness_scheduled = len(FRESHNESS_VARIANTS) * insert_questions * len(FRESHNESS_KS) * REPEATS
    total_scheduled = e4_scheduled + freshness_scheduled
    if total_scheduled > LIMITS["chat/completions"]:
        raise RuntimeError("Small E4 schedule exceeds the dialogue cap")
    return {
        "systems": list(_E4_SYSTEMS), "e4_top_ks": list(E4_KS), "ratios": list(RATIOS),
        "e4_event_types": list(_EVENT_TYPES), "freshness_variants": list(FRESHNESS_VARIANTS),
        "freshness_top_ks": list(FRESHNESS_KS), "freshness_event_types": list(FRESHNESS_EVENT_TYPES),
        "repeats": REPEATS, "e4_question_instances": e4_questions,
        "freshness_question_instances": insert_questions,
        "e4_scheduled_attempts": e4_scheduled,
        "freshness_scheduled_attempts": freshness_scheduled,
        "scheduled_attempts": total_scheduled,
        "request_limits": LIMITS,
        "snapshot_embedding_keys": len(snapshot_batches),
        "query_embedding_keys": len(query_keys),
        "missing_embedding_keys": missing_embeddings,
        "preflight_ok": missing_embeddings == 0,
    }


def _index_factory(models: _Models):
    def make(chunks):
        return SharedAPIIndex(chunks, cache_tag="medical-e4", embedder=models.embed)
    return make


def _panel(index: SharedAPIIndex, output: Path, models: _Models) -> None:
    systems = build_all_systems(index)
    if get_reranker() is None:
        raise RuntimeError("Shared E4 requires the fixed BGE cross-encoder")
    systems["hybrid"].REQUIRE_RERANKER = True
    eval_update(
        {name: systems[name] for name in _E4_SYSTEMS},
        ratios=RATIOS, concurrency=1, ks=E4_KS, repeats=REPEATS,
        event_types=_EVENT_TYPES, output_dir=output, run=GenerationRun(output.parents[1]),
        index_factory=_index_factory(models), complete=models.complete,
    )


def _freshness(index: SharedAPIIndex, output: Path, models: _Models) -> None:
    variants = {"ours" if name == "ours_full" else name: system
                for name, system in build_ablations(index).items()}
    eval_update(
        variants, ratios=RATIOS, concurrency=1, ks=FRESHNESS_KS, repeats=REPEATS,
        event_types=FRESHNESS_EVENT_TYPES, output_dir=output, run=GenerationRun(output.parents[1]),
        index_factory=_index_factory(models), complete=models.complete,
    )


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
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base", embedder=models.embed)
    outputs = {
        "e4": root / "e4" / "generation",
        "freshness": root / "e7" / "freshness",
    }
    try:
        if (outputs["e4"] / "summary.json").exists():
            if not (outputs["e4"] / "items.jsonl").is_file():
                raise RuntimeError("E4 summary exists without raw rows")
            status["e4"] = "already_published"
        else:
            _panel(base, outputs["e4"], models)
            status["e4"] = "complete"
        if (outputs["freshness"] / "summary.json").exists():
            if not (outputs["freshness"] / "items.jsonl").is_file():
                raise RuntimeError("Freshness summary exists without raw rows")
            status["freshness"] = "already_published"
        else:
            _freshness(base, outputs["freshness"], models)
            status["freshness"] = "complete"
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
        "scope": "bounded_e4_small",
        "e4_systems": plan["systems"], "e4_top_ks": plan["e4_top_ks"],
        "ratios": plan["ratios"], "e4_event_types": plan["e4_event_types"],
        "freshness_variants": plan["freshness_variants"],
        "freshness_top_ks": plan["freshness_top_ks"],
        "freshness_event_types": plan["freshness_event_types"],
        "scheduled_attempts": plan["scheduled_attempts"],
        "transport_policy": "serial, zero retries, stop at first error",
    }
    root = RESULTS / "shared_api_qa" / _hash(protocol)
    base._batch_dir.mkdir(parents=True, exist_ok=True)
    base_lock = base._batch_dir / f"{base.corpus_fingerprint}.authorized-base.lock"
    print(f"[bounded-e4-small] output {root}", flush=True)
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

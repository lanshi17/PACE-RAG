"""Prefetch deterministic Hybrid top-5 retrieval for E1 MedQA without chat calls."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import multiprocessing as mp
import os
from pathlib import Path
import time
from typing import Any

K = 5
_BASE: Any = None
_HYBRID: Any = None


def _init_worker(threads: int) -> None:
    global _BASE, _HYBRID
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    import torch

    torch.set_num_threads(threads)
    from benchmark.medical.data_ops.corpus import build_base_corpus
    from benchmark.medical.data_ops.datasets import load_mirage
    from benchmark.medical.retrievers.base import get_reranker
    from benchmark.medical.retrievers.shared_api import SharedAPIIndex
    from benchmark.medical.systems.baselines import HybridRAG
    from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT

    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if base.corpus_fingerprint != _FROZEN_FINGERPRINT:
        raise RuntimeError("Medical base corpus differs from the frozen benchmark")
    records = load_mirage()["medqa"]
    base.prepare_queries([record.question for record in records])
    base.embeddings()
    if get_reranker() is None:
        raise RuntimeError("Fixed Hybrid reranker is unavailable")
    system = HybridRAG(base)
    system.REQUIRE_RERANKER = True
    _BASE = base
    _HYBRID = system


def _retrieve_one(item: tuple[str, str]) -> dict[str, Any]:
    from benchmark.medical.runner.run_bounded_e1_priority import _question_digest

    qid, question = item
    if _HYBRID is None:
        raise RuntimeError("Hybrid worker was not initialized")
    started = time.monotonic()
    hits = _HYBRID.retrieve(question, K)
    return {
        "qid": qid,
        "question_sha256": _question_digest(question),
        "retrieval_seconds": round(time.monotonic() - started, 3),
        "hits": [asdict(hit) for hit in hits],
    }


def _load_existing(path: Path, by_qid: dict[str, Any]) -> dict[str, dict[str, Any]]:
    from benchmark.medical.runner.run_bounded_e1_priority import _question_digest

    existing: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return existing
    lines = path.read_text(encoding="utf-8").splitlines()
    corrupt_tail = False
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            if index == len(lines) - 1:
                corrupt_tail = True
                break
            raise
        record = by_qid.get(item.get("qid"))
        if record is None or item.get("question_sha256") != _question_digest(record.question):
            raise ValueError(f"Existing Hybrid hit row does not match MedQA: {item.get('qid')}")
        hits = item.get("hits", [])
        if len(hits) != K or [hit.get("rank") for hit in hits] != list(range(K)):
            raise ValueError(f"Invalid prefetched hits for {item.get('qid')}")
        existing[item["qid"]] = item
    if corrupt_tail:
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            "".join(json.dumps(existing[qid], ensure_ascii=False, sort_keys=True) + "\n"
                    for qid in existing),
            encoding="utf-8",
        )
        temporary.replace(path)
    return existing


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Hybrid hits JSONL; defaults to the active E1 protocol directory")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--threads", type=int, default=6)
    parser.add_argument("--limit", type=int, default=0, help="Process at most this many missing questions; 0 means all")
    args = parser.parse_args()
    if args.workers < 1 or args.threads < 1 or args.limit < 0:
        parser.error("workers and threads must be positive; limit must be non-negative")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

    from benchmark.medical.data_ops.corpus import build_base_corpus
    from benchmark.medical.data_ops.datasets import load_mirage
    from benchmark.medical.retrievers.shared_api import SharedAPIIndex
    from benchmark.medical.runner.run_bounded_e1_priority import _plan, _protocol, _root
    from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT

    records = load_mirage()["medqa"]
    by_qid = {record.qid: record for record in records}
    if len(by_qid) != len(records):
        raise ValueError("MedQA qids are not unique")
    if len({record.question for record in records}) != len(records):
        raise ValueError("MedQA question texts are not unique; qid-keyed cache would be ambiguous")
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if base.corpus_fingerprint != _FROZEN_FINGERPRINT:
        raise ValueError("Medical base corpus differs from the frozen benchmark")
    protocol = _protocol(base)
    plan = _plan(base, protocol)
    if plan["missing_embedding_keys"] != 0:
        raise ValueError("Shared embedding query cache is incomplete; prefetch will not call the API")
    output = args.output or (_root(protocol) / "e1" / "hybrid_hits.jsonl")
    output.parent.mkdir(parents=True, exist_ok=True)
    existing = _load_existing(output, by_qid)
    missing = [record for record in records if record.qid not in existing]
    if args.limit:
        missing = missing[:args.limit]
    print(
        f"[hybrid-hits] cached={len(existing)}/{len(records)} to_run={len(missing)} "
        f"workers={args.workers} threads={args.threads} output={output}",
        flush=True,
    )
    if not missing:
        return

    context = mp.get_context("spawn")
    started = time.monotonic()
    with context.Pool(args.workers, initializer=_init_worker, initargs=(args.threads,)) as pool, \
            output.open("a", encoding="utf-8") as stream:
        for done, result in enumerate(pool.imap_unordered(
            _retrieve_one, ((record.qid, record.question) for record in missing), chunksize=1,
        ), 1):
            stream.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()
            if done % 5 == 0 or done == len(missing):
                elapsed = time.monotonic() - started
                print(
                    f"[hybrid-hits] done={done}/{len(missing)} total={len(existing) + done}/{len(records)} "
                    f"elapsed={elapsed:.1f}s",
                    flush=True,
                )
    final = _load_existing(output, by_qid)
    if not args.limit and len(final) != len(records):
        raise RuntimeError(f"Hybrid hit cache incomplete: {len(final)}/{len(records)}")
    print(f"[hybrid-hits] cached={len(final)}/{len(records)} output={output}", flush=True)


if __name__ == "__main__":
    main()

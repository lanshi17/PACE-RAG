"""Prefetch deterministic E3 MedHopQA top-k hits without chat or embedding requests."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
import multiprocessing as mp
import os
from pathlib import Path
import time
from typing import Any

K = 5
SYSTEMS = ("dense", "hybrid", "lightrag", "hipporag2", "bgrag")
_BASE: Any = None
_SYSTEM: Any = None


def _digest_question(question: str) -> str:
    return sha256(question.encode("utf-8")).hexdigest()


def _build_system(name: str, *, offline: bool = True) -> Any:
    from benchmark.medical.data_ops.corpus import build_base_corpus
    from benchmark.medical.data_ops.datasets import load_medhopqa
    from benchmark.medical.retrievers.base import get_reranker
    from benchmark.medical.retrievers.shared_api import SharedAPIIndex, _digest
    import benchmark.medical.retrievers.shared_api as shared_api

    def _deny_embedding(*args, **kwargs):
        raise RuntimeError("Prefetch must use cached query vectors only")

    shared_api.embed_texts = _deny_embedding
    from benchmark.medical.runner.warm_shared_base import _FROZEN_FINGERPRINT
    from benchmark.medical.systems.agentic import BGRAGSystem, HippoRAG2System, LightRAGSystem
    from benchmark.medical.systems.baselines import DenseRAG, HybridRAG

    if offline:
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    if base.corpus_fingerprint != _FROZEN_FINGERPRINT:
        raise RuntimeError("Medical base corpus differs from the frozen benchmark")
    questions = list(dict.fromkeys(record.question for record in load_medhopqa("validation")))
    missing = [q for q in questions if not (base._batch_dir / f"{_digest([q])}.npy").is_file()]
    if missing:
        raise RuntimeError(f"MedHopQA query embeddings missing: {len(missing)}; prefetch will not call the API")
    # Direct-question caches are keyed by singleton queries; loading in batches
    # would miss those keys and trigger embedding requests.
    for question in questions:
        base.prepare_queries([question])
    base.embeddings()
    if name == "dense":
        system = DenseRAG(base)
    elif name == "hybrid":
        if get_reranker() is None:
            raise RuntimeError("Fixed Hybrid reranker is unavailable")
        system = HybridRAG(base)
        system.REQUIRE_RERANKER = True
    elif name == "lightrag":
        system = LightRAGSystem(base)
    elif name == "hipporag2":
        system = HippoRAG2System(base)
    elif name == "bgrag":
        system = BGRAGSystem(base)
    else:
        raise ValueError(f"Unsupported system: {name}")
    return base, system


def _init_worker(name: str, threads: int, k: int) -> None:
    global _BASE, _SYSTEM, K

    import torch

    K = k
    torch.set_num_threads(threads)
    _BASE, _SYSTEM = _build_system(name)


def _retrieve_question(item: tuple[str, str]) -> dict[str, Any]:
    global _SYSTEM
    question, question_sha = item
    if _SYSTEM is None:
        raise RuntimeError("Prefetch worker was not initialized")
    started = time.monotonic()
    hits = _SYSTEM.retrieve(question, K)
    if len(hits) != K or [hit.rank for hit in hits] != list(range(K)):
        raise RuntimeError(f"Expected {K} ranked hits for question {question_sha}")
    return {
        "question": question,
        "question_sha256": question_sha,
        "retrieval_seconds": round(time.monotonic() - started, 3),
        "hits": [asdict(hit) for hit in hits],
    }


def _load_existing(path: Path) -> dict[str, dict[str, Any]]:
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
        question = item.get("question")
        sha = item.get("question_sha256")
        if not isinstance(question, str) or sha != _digest_question(question):
            raise ValueError("Existing MedHopQA hit row has an invalid question digest")
        hits = item.get("hits", [])
        if len(hits) != K or [hit.get("rank") for hit in hits] != list(range(K)):
            raise ValueError("Existing MedHopQA hit row is invalid")
        existing[question] = item
    if corrupt_tail:
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            "".join(json.dumps(existing[q], ensure_ascii=False, sort_keys=True) + "\n" for q in existing),
            encoding="utf-8",
        )
        temporary.replace(path)
    return existing


def _default_output(name: str, k: int = 5) -> Path:
    from benchmark.medical.data_ops.corpus import build_base_corpus
    from benchmark.medical.retrievers.shared_api import SharedAPIIndex
    from benchmark.medical.runner.run_bounded_e1_priority import _protocol, _root

    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    suffix = "" if k == 5 else f"_k{k}"
    return _root(_protocol(base)) / "e3" / f"{name}_hits{suffix}.jsonl"


def main() -> None:
    global _BASE, _SYSTEM, K
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--system", choices=SYSTEMS, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    if args.workers < 1 or args.threads < 1 or args.limit < 0 or args.k < 1:
        parser.error("workers, threads and k must be positive; limit must be non-negative")
    K = args.k
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

    from benchmark.medical.data_ops.datasets import load_medhopqa

    questions = list(dict.fromkeys(record.question for record in load_medhopqa("validation")))
    output = args.output or _default_output(args.system, args.k)
    output.parent.mkdir(parents=True, exist_ok=True)
    existing = _load_existing(output)
    unknown = set(existing) - set(questions)
    if unknown:
        raise ValueError(f"Existing hit cache contains unknown MedHopQA questions: {len(unknown)}")
    missing = [q for q in questions if q not in existing]
    if args.limit:
        missing = missing[:args.limit]
    print(
        f"[medhop-hits:{args.system}] cached={len(existing)}/{len(questions)} "
        f"to_run={len(missing)} workers={args.workers} threads={args.threads} output={output}",
        flush=True,
    )
    if not missing:
        return

    started = time.monotonic()
    items = ((q, _digest_question(q)) for q in missing)
    if args.workers == 1:
        _BASE, _SYSTEM = _build_system(args.system)
        results = map(_retrieve_question, items)
        with output.open("a", encoding="utf-8") as stream:
            for done, result in enumerate(results, 1):
                stream.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
                stream.flush()
                if done % 5 == 0 or done == len(missing):
                    print(
                        f"[medhop-hits:{args.system}] done={done}/{len(missing)} "
                        f"elapsed={time.monotonic() - started:.1f}s",
                        flush=True,
                    )
    else:
        context = mp.get_context("spawn")
        with context.Pool(args.workers, initializer=_init_worker, initargs=(args.system, args.threads, args.k)) as pool, \
                output.open("a", encoding="utf-8") as stream:
            for done, result in enumerate(pool.imap_unordered(_retrieve_question, items, chunksize=1), 1):
                stream.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
                stream.flush()
                if done % 5 == 0 or done == len(missing):
                    print(
                        f"[medhop-hits:{args.system}] done={done}/{len(missing)} "
                        f"elapsed={time.monotonic() - started:.1f}s",
                        flush=True,
                    )
    final = _load_existing(output)
    if not args.limit and len(final) != len(questions):
        raise RuntimeError(f"{args.system} MedHopQA hit cache incomplete: {len(final)}/{len(questions)}")
    print(f"[medhop-hits:{args.system}] cached={len(final)}/{len(questions)} output={output}", flush=True)


if __name__ == "__main__":
    main()

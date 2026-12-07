"""Async evaluation harness.

Runs RAG systems over QA records with bounded concurrency, caching generations
so repeats/ablations never recompute identical calls. Produces per-item scored
records ready for statistical aggregation.

Concurrency model: system.answer_question is synchronous and takes a
`generate(messages)->str` callable. We run each question in a worker thread
(asyncio.to_thread) and back `generate` with run_coroutine_threadsafe onto the
event loop, so retrieval (CPU) and generation (IO) overlap across questions.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from benchmark.medical.data_ops.datasets import QARecord
from benchmark.medical.evals.metrics import accuracy, exact_match, f1_score
from benchmark.medical.infra import AsyncLLM, cache_get, cache_set
from benchmark.medical.systems.base import RAGSystem, SystemOutput

RESULTS = Path(__file__).resolve().parent.parent / "results"
RESULTS.mkdir(parents=True, exist_ok=True)


def _gen_key(system: str, qid: str, k: int, repeat: int) -> str:
    return f"gen|{system}|{qid}|k{k}|r{repeat}"


def _reusable(cached: Any) -> bool:
    """A cached row is reusable only when generation actually returned text.

    Quota failures were cached with ``meta.error`` or an empty answer. Treating
    those as hits would make a resumed run skip the question forever.
    """
    if not isinstance(cached, dict):
        return False
    meta = cached.get("meta") or {}
    if isinstance(meta, dict) and meta.get("error"):
        return False
    return bool(str(cached.get("answer_text") or "").strip())

def _record(system_name: str, rec: QARecord, k: int, repeat: int,
            out: SystemOutput | None, error: str | None) -> dict[str, Any]:
    base = {
        "qid": rec.qid, "dataset": rec.dataset, "system": system_name,
        "k": k, "repeat": repeat, "gold": rec.answer, "gold_text": rec.answer_text,
    }
    if out is None:
        base.update({
            "answer_text": "", "choice": "", "acc": 0.0, "em": 0.0, "f1": 0.0,
            "citations": [], "n_contexts": 0, "context_ids": [], "context_doc_ids": [],
            "abstained": False, "meta": {"error": (error or "")[:200]},
        })
        return base
    base.update({
        "answer_text": out.answer_text, "choice": out.choice,
        "acc": accuracy(out.choice, rec.answer),
        "em": exact_match(out.choice, rec.answer),
        "f1": f1_score(out.choice, rec.answer),
        "citations": out.citations, "n_contexts": len(out.contexts),
        "context_ids": [h.chunk_id for h in out.contexts],
        "context_doc_ids": [h.doc_id for h in out.contexts],
        "abstained": out.abstained, "meta": out.meta,
    })
    return base


def evaluate_system(
    system: RAGSystem,
    records: list[QARecord],
    *,
    k: int = 5,
    repeat: int = 0,
    concurrency: int = 24,
) -> list[dict[str, Any]]:
    """Evaluate one system over records; returns ordered per-item scored dicts."""
    system_name = system.NAME

    async def _run() -> list[dict[str, Any]]:
        llm = AsyncLLM(concurrency=concurrency)
        sem = asyncio.Semaphore(concurrency)
        loop = asyncio.get_running_loop()
        outputs: list[dict[str, Any] | None] = [None] * len(records)

        def _answer_sync(i: int, rec: QARecord) -> None:
            key = _gen_key(system_name, rec.qid, k, repeat)
            def generate(messages):
                fut = asyncio.run_coroutine_threadsafe(llm.chat(messages), loop)
                return fut.result(timeout=180)
            try:
                out: SystemOutput = system.answer_question(rec, k, generate)
                recd = _record(system_name, rec, k, repeat, out, None)
            except Exception as exc:
                recd = _record(system_name, rec, k, repeat, None, str(exc))
            cache_set("gen", key, recd)
            outputs[i] = recd

        async def one(i: int, rec: QARecord) -> None:
            key = _gen_key(system_name, rec.qid, k, repeat)
            cached = cache_get("gen", key)
            if _reusable(cached):
                outputs[i] = cached
                return
            async with sem:
                await asyncio.to_thread(_answer_sync, i, rec)

        await asyncio.gather(*(one(i, r) for i, r in enumerate(records)))
        await llm.close()
        return [o for o in outputs if o is not None]

    return asyncio.run(_run())


def save_results(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def load_results(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

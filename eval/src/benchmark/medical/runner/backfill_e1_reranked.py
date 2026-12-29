"""Retry blank E1 Hybrid/MedRAG attempts using their agreed logged context order."""

from __future__ import annotations

import argparse
from collections import defaultdict
from itertools import groupby
from math import nan

from benchmark.medical.data_ops.datasets import load_mirage
from benchmark.medical.evals import e1_qa
from benchmark.medical.retrievers.base import CorpusIndex, RetrievalHit
from benchmark.medical.runner.harness import evaluate_system, load_results, save_results
from benchmark.medical.systems.baselines import HybridRAG, MedRAGRAG


_SYSTEMS = {"hybrid": HybridRAG, "medrag": MedRAGRAG}


def _retryable(row: dict) -> bool:
    error = (row.get("meta") or {}).get("error")
    return not row["answer_text"].strip() and (error == "" or bool(error and "quota" in error.lower()))


def _context_replay(index: CorpusIndex, rows: list[dict], records: dict) -> tuple[dict, list[dict]]:
    orders: dict[tuple, set[tuple[str, ...]]] = defaultdict(set)
    pending = []
    for row in rows:
        if row["system"] not in _SYSTEMS:
            continue
        key = row["dataset"], row["qid"], row["k"]
        if _retryable(row):
            pending.append(row)
        elif row["answer_text"].strip() and "error" not in (row.get("meta") or {}) and row["context_ids"]:
            orders[key].add(tuple(row["context_ids"]))

    rankings: dict[tuple[str, int], tuple[RetrievalHit, ...]] = {}
    for dataset, qid, k in {(r["dataset"], r["qid"], r["k"]) for r in pending}:
        candidates = orders[dataset, qid, k]
        if len(candidates) != 1:
            raise ValueError(f"No unique logged context order for {dataset}/{qid}/k{k}")
        replay_key = records[dataset, qid].question, k
        ids = next(iter(candidates))
        if replay_key in rankings:
            if tuple(hit.chunk_id for hit in rankings[replay_key]) != ids:
                raise ValueError(f"Conflicting context orders for identical query {dataset}/{qid}/k{k}")
            continue
        hits = []
        for rank, cid in enumerate(ids):
            chunk = index.get(cid)
            if chunk is None:
                raise ValueError(f"Logged context chunk absent from the index: {cid}")
            # Score was not logged. The original answer builders use only text and order.
            hits.append(RetrievalHit(cid, chunk.doc_id, chunk.text, nan, rank, chunk.source,
                                     chunk.version, chunk.timestamp, chunk.retracted))
        rankings[replay_key] = tuple(hits)
    return rankings, pending


def backfill(index: CorpusIndex, *, concurrency: int = 8) -> dict:
    """Replay only failed rows; previous valid generations are not rewritten semantically."""
    path = e1_qa.OUT / "e1_raw.jsonl"
    rows = load_results(path)
    records = {(r.dataset, r.qid): r for group in load_mirage().values() for r in group}
    rankings, pending = _context_replay(index, rows, records)

    def retrieve(query: str, k: int) -> list[RetrievalHit]:
        return list(rankings[query, k])

    def fields(row: dict) -> tuple:
        return tuple(row[name] for name in ("system", "dataset", "k", "repeat"))

    systems = {name: cls(index) for name, cls in _SYSTEMS.items()}
    for system in systems.values():
        system.retrieve = retrieve
    restored = failed = 0
    for (name, dataset, k, repeat), group in groupby(sorted(pending, key=fields), key=fields):
        requested = [records[dataset, row["qid"]] for row in group]
        replacements = evaluate_system(systems[name], requested, k=k, repeat=repeat, concurrency=concurrency)
        quota = False
        for row, record in zip(replacements, requested, strict=True):
            if fields(row) != (name, dataset, k, repeat) or row["qid"] != record.qid:
                raise ValueError("Cached E1 replacement does not match the requested key")
            row["eval"] = "e1"
            error = (row.get("meta") or {}).get("error")
            if row["answer_text"].strip() and "error" not in (row.get("meta") or {}):
                replayed = tuple(hit.chunk_id for hit in rankings[record.question, k])
                if tuple(row["context_ids"]) != replayed:
                    raise ValueError(f"Cached E1 replacement used a different context order: {record.qid}")
                restored += 1
            else:
                failed += 1
                quota |= bool(error and "quota" in error.lower())
        rows = e1_qa._merge_rows(rows, replacements)
        tmp = path.with_suffix(".tmp")
        save_results(rows, tmp)
        tmp.replace(path)
        print(f"[e1-backfill] {name} {dataset} k{k} r{repeat}: restored={restored}, failed={failed}", flush=True)
        if quota:
            break
    e1_qa.summarize_e1(rows)
    return {"requested": len(pending), "restored": restored, "failed": failed,
            "not_attempted": len(pending) - restored - failed}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--concurrency", type=int, default=8)
    args = parser.parse_args()
    if args.concurrency < 1:
        parser.error("--concurrency must be positive")
    print("[e1-backfill]", backfill(CorpusIndex(), concurrency=args.concurrency), flush=True)

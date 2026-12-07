"""E3 — medical multi-hop reasoning on MedHopQA.

Tests multi-hop evidence synthesis. For each MedHopQA question, the answer
requires combining information across the source abstract(s). Measures:
  Answer Accuracy          — correct choice
  Evidence Recall          — fraction of gold evidence chunks retrieved
  Complete Evidence Recall — fraction of questions with ALL gold evidence retrieved

Because MedHopQA questions embed their source abstract in `context` and the
corpus chunks carry doc_id `medhop-{split}-{row}`, gold evidence is derivable.
"""

from __future__ import annotations

import json

from benchmark.medical.data_ops.datasets import load_medhopqa
from benchmark.medical.evals.metrics import complete_evidence_recall, evidence_recall
from benchmark.medical.runner.harness import evaluate_system, save_results, RESULTS
from benchmark.medical.stats import aggregate_repeats, mean_ci

OUT = RESULTS / "e3"


def gold_evidence_for(record) -> set[str]:
    """Gold evidence chunk ids for a MedHopQA record.

    The corpus builder indexed validation row i under doc_id medhop-validation-{i}
    and train row i under medhop-train-{i}. record.qid is like 'MH_dev_0'; the
    row order in load_medhopqa matches corpus construction order, so we key by
    the dataset row index carried in meta when available, else parse qid suffix.
    """
    return set()  # populated via build_gold_map using the index


def build_gold_map(index, split: str = "validation") -> dict[str, set[str]]:
    """Map MedHopQA qid -> set of gold chunk_ids using corpus doc_ids.

    The corpus is built by iterating the parquet in row order; the loader reads
    the same parquet in row order. So row index i aligns. doc_id is
    f"medhop-{split}-{i}".
    """
    records = load_medhopqa(split)
    gold: dict[str, set[str]] = {}
    # group corpus chunks by doc_id
    by_doc: dict[str, set[str]] = {}
    for c in index.chunks:
        by_doc.setdefault(c.doc_id, set()).add(c.chunk_id)
    for i, rec in enumerate(records):
        doc_id = f"medhop-{split}-{i}"
        gold[rec.qid] = by_doc.get(doc_id, set())
    return gold


def run_e3(
    systems: dict,
    index,
    *,
    split: str = "validation",
    ks: tuple[int, ...] = (5,),
    repeats: int = 3,
    concurrency: int = 24,
    max_questions: int | None = None,
) -> dict:
    records = load_medhopqa(split)
    if max_questions:
        records = records[:max_questions]
    gold_map = build_gold_map(index, split)

    merged = _load_e3(OUT / "e3_raw.jsonl")
    for sys_name, system in systems.items():
        print(f"[e3] {sys_name}", flush=True)
        sys_rows: list[dict] = []
        for k in ks:
            for rep in range(repeats):
                rows = evaluate_system(system, records, k=k, repeat=rep, concurrency=concurrency)
                for r in rows:
                    r["eval"] = "e3"
                    gold = gold_map.get(r["qid"], set())
                    retrieved = set(r.get("context_ids", []))
                    r["evidence_recall"] = evidence_recall(list(retrieved), gold)
                    r["complete_evidence_recall"] = complete_evidence_recall(list(retrieved), gold)
                sys_rows.extend(rows)
                print(f"[e3] {sys_name} k{k} r{rep} n={len(rows)}", flush=True)
        merged = _merge_e3(merged, sys_rows)
        save_results(merged, OUT / "e3_raw.jsonl")
        summarize_e3(merged, ks=ks)
    return summarize_e3(merged, ks=ks)


def _load_e3(path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _merge_e3(existing: list[dict], new_rows: list[dict]) -> list[dict]:
    key = ("system", "qid", "k", "repeat")
    merged = {tuple(row.get(part) for part in key): row for row in existing}
    for row in new_rows:
        merged[tuple(row.get(part) for part in key)] = row
    return list(merged.values())


def summarize_e3(rows: list[dict], *, ks=(5,)) -> dict:
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["system"], r["k"], r["repeat"]), []).append(r)
    cell: dict[tuple, dict[int, list[dict]]] = {}
    for (system, k, rep), items in groups.items():
        cell.setdefault((system, k), {})[rep] = items

    summary: dict[str, dict] = {}
    for (system, k), repmap in sorted(cell.items()):
        key = f"{system}|k{k}"
        reps = sorted(repmap)
        acc = [[it["acc"] for it in repmap[r]] for r in reps]
        er = [[it["evidence_recall"] for it in repmap[r]] for r in reps]
        cer = [[it["complete_evidence_recall"] for it in repmap[r]] for r in reps]
        summary[key] = {
            "system": system, "k": k,
            "answer_accuracy": aggregate_repeats(acc),
            "evidence_recall": aggregate_repeats(er),
            "complete_evidence_recall": aggregate_repeats(cer),
            "n_questions": len(repmap.get(reps[0], [])) if reps else 0,
            "n_repeats": len(reps),
        }
    out = {"eval": "e3", "cells": summary}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "e3_summary.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


# --- Self-built multi-hop set (自建医学多跳集) -------------------------------

def run_e3_custom(
    systems: dict,
    index,
    *,
    ks: tuple[int, ...] = (5,),
    repeats: int = 3,
    concurrency: int = 24,
) -> dict:
    """Evaluate multi-hop reasoning on the self-built 2-hop dataset.

    Methodology: the two hop evidence statements for each question are injected
    into a copy of the corpus as retrievable chunks with deterministic IDs
    (``mhchop-{qid}-0/1``). Evidence Recall then measures whether a system's
    retrieval surfaces the gold hop chunks; Complete Evidence Recall requires
    BOTH hops. Answer Accuracy measures whether the system chains both facts.
    This is the correct multi-hop measurement: retrieval must find BOTH pieces
    of evidence, and generation must synthesize them.
    """
    import json as _json
    from benchmark.medical.data_ops.corpus import Chunk
    from benchmark.medical.data_ops.datasets import QARecord
    from benchmark.medical.data_ops.multihop_dataset import load_multihop_custom
    from benchmark.medical.retrievers.base import CorpusIndex

    items = load_multihop_custom()

    # Build a corpus copy with the hop evidence injected as retrievable chunks.
    hop_chunks = []
    gold_map: dict[str, set[str]] = {}
    for it in items:
        gold_ids = set()
        for hi, hop_text in enumerate(it["hops"]):
            cid = f"mhchop-{it['qid']}-{hi}"
            hop_chunks.append(Chunk(
                chunk_id=cid, doc_id=f"mhchop-{it['qid']}", text=hop_text,
                source="multihop_custom", version=1, timestamp="2023-01-01",
            ))
            gold_ids.add(cid)
        gold_map[it["qid"]] = gold_ids

    # Re-point every system at the augmented corpus.
    aug_chunks = list(index.chunks) + hop_chunks
    aug_index = CorpusIndex(aug_chunks, cache_tag="multihop-aug")

    records = [
        QARecord(
            qid=it["qid"], question=it["question"], choices=it["choices"],
            answer=it["answer"], answer_text=it["answer_text"],
            dataset="multihop_custom", meta={"hops": it["hops"], "chain": it["chain"]},
        )
        for it in items
    ]

    all_rows: list[dict] = []
    for sys_name, system in systems.items():
        bound = system.with_index(aug_index) if hasattr(system, "with_index") else system
        for k in ks:
            for rep in range(repeats):
                rows = evaluate_system(bound, records, k=k, repeat=rep, concurrency=concurrency)
                for r in rows:
                    r["eval"] = "e3_custom"
                    gold = gold_map.get(r["qid"], set())
                    retrieved = set(r.get("context_ids", []))
                    r["evidence_recall"] = evidence_recall(list(retrieved), gold)
                    r["complete_evidence_recall"] = complete_evidence_recall(list(retrieved), gold)
                all_rows.extend(rows)
    save_results(all_rows, OUT / "e3_custom_raw.jsonl")

    groups: dict[tuple, list[dict]] = {}
    for r in all_rows:
        groups.setdefault((r["system"], r["k"], r["repeat"]), []).append(r)
    cell: dict[tuple, dict[int, list[dict]]] = {}
    for (system, k, rep), rows in groups.items():
        cell.setdefault((system, k), {})[rep] = rows
    summary: dict[str, dict] = {}
    for (system, k), repmap in sorted(cell.items()):
        key = f"{system}|k{k}"
        reps = sorted(repmap)
        acc = [[it["acc"] for it in repmap[r]] for r in reps]
        er = [[it["evidence_recall"] for it in repmap[r]] for r in reps]
        cer = [[it["complete_evidence_recall"] for it in repmap[r]] for r in reps]
        summary[key] = {
            "system": system, "k": k,
            "answer_accuracy": aggregate_repeats(acc),
            "evidence_recall": aggregate_repeats(er),
            "complete_evidence_recall": aggregate_repeats(cer),
            "n_questions": len(repmap.get(reps[0], [])) if reps else 0,
            "n_repeats": len(reps),
        }
    out = {"eval": "e3_custom", "cells": summary, "dataset": "multihop_custom",
           "n_items": len(items)}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "e3_custom_summary.json").write_text(_json.dumps(out, indent=2), encoding="utf-8")
    return out

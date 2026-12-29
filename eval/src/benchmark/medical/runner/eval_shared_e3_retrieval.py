"""Score E3 evidence retrieval with the completed shared embedding index; no generation."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa
from benchmark.medical.evals.e3_multihop import prepare_custom_multihop
from benchmark.medical.evals.metrics import complete_evidence_recall, evidence_recall
from benchmark.medical.retrievers.shared_api import SharedAPIIndex
from benchmark.medical.stats import mean_ci, paired_bootstrap
from benchmark.medical.systems.agentic import BGRAGSystem, HippoRAG2System, LightRAGSystem
from benchmark.medical.systems.baselines import BM25RAG, DenseRAG
from benchmark.medical.systems.ours import OursPACE

KS = (5, 10, 20)


def _deny_embeddings(_texts):
    raise RuntimeError("network embedding fallback is disabled; all query vectors must be cached")


def _systems(index):
    return {
        "bm25": BM25RAG(index),
        "dense": DenseRAG(index),
        "lightrag": LightRAGSystem(index),
        "hipporag2": HippoRAG2System(index),
        "bgrag": BGRAGSystem(index),
        "ours": OursPACE(index),
    }


def _content_gold_map(chunks, records):
    """Match the corrected E3 content map: chunk prefix occurring in question context."""
    medhop_chunks = [chunk for chunk in chunks if chunk.source == "medhopqa"]
    long_prefixes: dict[str, set[str]] = {}
    short_prefixes: list[tuple[str, str]] = []
    for chunk in medhop_chunks:
        prefix = chunk.text[:80]
        if not prefix:
            continue
        if len(prefix) == 80:
            long_prefixes.setdefault(prefix, set()).add(chunk.chunk_id)
        else:
            short_prefixes.append((chunk.chunk_id, prefix))
    gold = {}
    for record in records:
        context = record.context
        found: set[str] = set()
        for index in range(max(0, len(context) - 79)):
            matches = long_prefixes.get(context[index:index + 80])
            if matches:
                found.update(matches)
        for chunk_id, prefix in short_prefixes:
            if prefix in context:
                found.add(chunk_id)
        gold[record.qid] = found
    return gold


def _prefix_check(systems, records, dataset):
    checked = 0
    mismatches = []
    for record in records[:10]:
        for name, system in systems.items():
            top = [hit.chunk_id for hit in system.retrieve(record.question, max(KS))]
            for k in KS[:-1]:
                live = [hit.chunk_id for hit in system.retrieve(record.question, k)]
                if live != top[:k]:
                    mismatches.append({"dataset": dataset, "system": name, "qid": record.qid, "k": k})
        checked += 1
    return {"questions_checked": checked, "mismatches": mismatches}


def evaluate(output: Path) -> dict:
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base", embedder=_deny_embeddings)
    aug, custom_records, custom_gold = prepare_custom_multihop(base)
    assert isinstance(aug, SharedAPIIndex)
    base_systems = _systems(base)
    aug_systems = _systems(aug)
    medhop_records = load_medhopqa()
    gold_medhop = _content_gold_map(base.chunks, medhop_records)

    # Prefix equality is checked before using the cheaper top-20 prefix scoring.
    checks = [
        _prefix_check(base_systems, medhop_records, "medhopqa"),
        _prefix_check(aug_systems, custom_records, "multihop_custom"),
    ]
    mismatches = [item for check in checks for item in check["mismatches"]]
    if mismatches:
        raise RuntimeError(f"Retrieval cutoffs are not prefix-consistent: {mismatches[:5]}")

    output.parent.mkdir(parents=True, exist_ok=True)
    items_path = output.with_suffix(".items.jsonl")
    cells: dict[str, dict] = {}
    paired: list[dict] = []
    values: dict[tuple[str, str, int, str], list[float]] = {}
    with items_path.open("w", encoding="utf-8") as items:
        for dataset, records, gold_map, systems in (
            ("medhopqa", medhop_records, gold_medhop, base_systems),
            ("multihop_custom", custom_records, custom_gold, aug_systems),
        ):
            for name, system in systems.items():
                print(f"[shared-e3-retrieval] {dataset} {name}", flush=True)
                per_k = {k: {"evidence_recall": [], "complete_evidence_recall": []} for k in KS}
                for record in records:
                    top = [hit.chunk_id for hit in system.retrieve(record.question, max(KS))]
                    gold = gold_map[record.qid]
                    for k in KS:
                        er = evidence_recall(top[:k], gold)
                        cer = complete_evidence_recall(top[:k], gold)
                        per_k[k]["evidence_recall"].append(er)
                        per_k[k]["complete_evidence_recall"].append(cer)
                        items.write(json.dumps({
                            "dataset": dataset, "system": name, "qid": record.qid, "k": k,
                            "evidence_recall": er, "complete_evidence_recall": cer,
                        }, ensure_ascii=False) + "\n")
                for k in KS:
                    cell = {"dataset": dataset, "system": name, "k": k, "n_questions": len(records)}
                    for metric, values_for_metric in per_k[k].items():
                        ci = mean_ci(values_for_metric)
                        cell[metric] = asdict(ci)
                        values[dataset, name, k, metric] = values_for_metric
                    cells[f"{dataset}|{name}|k{k}"] = cell

    for dataset, records in (("medhopqa", medhop_records), ("multihop_custom", custom_records)):
        for k in KS:
            for baseline in ("bm25", "dense", "lightrag", "hipporag2", "bgrag"):
                contrast = {"dataset": dataset, "baseline": baseline, "k": k}
                for metric in ("evidence_recall", "complete_evidence_recall"):
                    ours = values[dataset, "ours", k, metric]
                    other = values[dataset, baseline, k, metric]
                    if len(ours) != len(other):
                        raise ValueError("Unpaired question lists for E3 contrast")
                    contrast[metric] = paired_bootstrap(ours, other)
                paired.append(contrast)

    artifact = {
        "eval": "e3_shared_api_retrieval",
        "embedding_model": "text-embedding-3-large",
        "embedding_dimensions": 3072,
        "generator": None,
        "top_ks": list(KS),
        "bootstrap_unit": "question",
        "corpus_fingerprint": base.corpus_fingerprint,
        "augmented_corpus_fingerprint": aug.corpus_fingerprint,
        "systems": list(base_systems),
        "excluded_systems": {
            "imedrag": "multiple LLM-generated search-term rounds; a single retrieve call would misrepresent the system",
            "hybrid_medrag": "fixed cross-encoder reranker candidate pool depends on k; not part of the E3 task-row baseline list",
            "medcpt": "separate local MedCPT comparator, not shared-embedding control",
        },
        "cutoff_method": "top-20 ranking prefix, verified equal to live retrieve(k) on ten questions per dataset for every included system",
        "prefix_checks": checks,
        "limitations": [
            "Retrieval-only: answer accuracy is not measured and no generation calls were made.",
            "MedHopQA uses the corrected content-based gold map (chunk first-80-character prefix occurring in the question context), matching the corrected E3 retrieval table.",
            "Complete evidence recall is near zero on MedHopQA because the mapped gold sets are large.",
            "Multihop custom has only ten questions; intervals are descriptive.",
        ],
        "missing_gold_questions": {
            "medhopqa": sum(not gold_medhop[record.qid] for record in medhop_records),
            "multihop_custom": sum(not custom_gold[record.qid] for record in custom_records),
        },
        "cells": cells,
        "paired_ours_minus_baseline": paired,
    }
    output.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("eval/src/benchmark/medical/results/e3/shared_retrieval_comparison.json"))
    args = parser.parse_args()
    artifact = evaluate(args.output)
    print(json.dumps({"cells": len(artifact["cells"]), "paired": len(artifact["paired_ours_minus_baseline"]),
                      "output": str(args.output)}, indent=2), flush=True)


if __name__ == "__main__":
    main()

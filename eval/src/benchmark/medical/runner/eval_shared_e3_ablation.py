"""Score Ours module removals on E3 retrieval with the shared embedding cache; no generation."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa
from benchmark.medical.evals.e3_multihop import prepare_custom_multihop
from benchmark.medical.evals.metrics import complete_evidence_recall, evidence_recall
from benchmark.medical.retrievers.shared_api import SharedAPIIndex
from benchmark.medical.runner.eval_shared_e3_retrieval import KS, _content_gold_map, _deny_embeddings, _prefix_check
from benchmark.medical.stats import mean_ci, paired_bootstrap
from benchmark.medical.systems.ours import build_ablations

VARIANTS = ("ours_full", "ours_no_m1", "ours_no_m2", "ours_no_m3", "ours_no_m4")


def evaluate(output: Path) -> dict:
    base = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base", embedder=_deny_embeddings)
    aug, custom_records, custom_gold = prepare_custom_multihop(base)
    assert isinstance(aug, SharedAPIIndex)
    medhop_records = load_medhopqa()
    gold_medhop = _content_gold_map(base.chunks, medhop_records)
    checks = [
        _prefix_check(build_ablations(base), medhop_records, "medhopqa"),
        _prefix_check(build_ablations(aug), custom_records, "multihop_custom"),
    ]
    mismatches = [item for check in checks for item in check["mismatches"]]
    if mismatches:
        raise RuntimeError(f"Ablation cutoffs are not prefix-consistent: {mismatches[:5]}")

    output.parent.mkdir(parents=True, exist_ok=True)
    items_path = output.with_suffix(".items.jsonl")
    cells: dict[str, dict] = {}
    paired: list[dict] = []
    rank_differences: dict[str, Counter] = {dataset: Counter() for dataset in ("medhopqa", "multihop_custom")}
    values: dict[tuple[str, str, int, str], list[float]] = {}
    rankings: dict[tuple[str, str], list[str]] = {}

    with items_path.open("w", encoding="utf-8") as items:
        for dataset, records, gold_map, index in (
            ("medhopqa", medhop_records, gold_medhop, base),
            ("multihop_custom", custom_records, custom_gold, aug),
        ):
            variants = build_ablations(index)
            for name in VARIANTS:
                system = variants[name]
                print(f"[shared-e3-ablation] {dataset} {name}", flush=True)
                per_k = {k: {"evidence_recall": [], "complete_evidence_recall": []} for k in KS}
                qids = []
                for record in records:
                    top = [hit.chunk_id for hit in system.retrieve(record.question, max(KS))]
                    rankings[dataset, f"{name}|{record.qid}"] = top
                    if name == "ours_full":
                        rankings[dataset, f"full|{record.qid}"] = top
                    else:
                        if top != rankings[dataset, f"full|{record.qid}"]:
                            rank_differences[dataset][name] += 1
                    gold = gold_map[record.qid]
                    qids.append(record.qid)
                    for k in KS:
                        er = evidence_recall(top[:k], gold)
                        cer = complete_evidence_recall(top[:k], gold)
                        per_k[k]["evidence_recall"].append(er)
                        per_k[k]["complete_evidence_recall"].append(cer)
                        items.write(json.dumps({
                            "dataset": dataset, "variant": name, "qid": record.qid, "k": k,
                            "evidence_recall": er, "complete_evidence_recall": cer,
                        }, ensure_ascii=False) + "\n")
                for k in KS:
                    cell = {"dataset": dataset, "variant": name, "k": k, "n_questions": len(records)}
                    for metric, metric_values in per_k[k].items():
                        ci = mean_ci(metric_values)
                        cell[metric] = asdict(ci)
                        values[dataset, name, k, metric] = metric_values
                    cells[f"{dataset}|{name}|k{k}"] = cell

    for dataset in ("medhopqa", "multihop_custom"):
        for k in KS:
            for variant in VARIANTS[1:]:
                contrast = {"dataset": dataset, "ablation": variant, "k": k}
                for metric in ("evidence_recall", "complete_evidence_recall"):
                    contrast[metric] = paired_bootstrap(
                        values[dataset, "ours_full", k, metric],
                        values[dataset, variant, k, metric],
                    )
                paired.append(contrast)

    artifact = {
        "eval": "e7_shared_e3_retrieval_ablation",
        "embedding_model": "text-embedding-3-large",
        "embedding_dimensions": 3072,
        "generator": None,
        "top_ks": list(KS),
        "bootstrap_unit": "question",
        "corpus_fingerprint": base.corpus_fingerprint,
        "augmented_corpus_fingerprint": aug.corpus_fingerprint,
        "variants": list(VARIANTS),
        "scope": "Deterministic shared-embedding retrieval; not answer accuracy, freshness or generation.",
        "ranked_id_differences_vs_full": {dataset: dict(counts) for dataset, counts in rank_differences.items()},
        "prefix_checks": checks,
        "cells": cells,
        "paired_full_minus_ablation": paired,
        "limitations": [
            "Retrieval-only; no generation calls.",
            "On MedHopQA, M2 at k=20 leaves all ranked IDs unchanged; on the augmented custom corpus M2 changes tied ordering for 3/10 questions but not ER/CER.",
            "M3 only tags conflict partners and M4 is generation-only; neither changes ranked IDs.",
            "Custom multi-hop has only ten questions.",
        ],
    }
    output.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("eval/src/benchmark/medical/results/e7/shared_e3_retrieval_ablation.json"))
    args = parser.parse_args()
    artifact = evaluate(args.output)
    print(json.dumps({"cells": len(artifact["cells"]), "paired": len(artifact["paired_full_minus_ablation"]),
                      "rank_differences": artifact["ranked_id_differences_vs_full"],
                      "output": str(args.output)}, indent=2), flush=True)


if __name__ == "__main__":
    main()

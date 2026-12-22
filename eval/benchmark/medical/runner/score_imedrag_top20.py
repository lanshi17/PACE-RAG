"""Score the completed repeat-1 i-MedRAG top-20 cell against the seven baselines."""

from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path

from benchmark.medical.runner.harness import RESULTS, _reusable
from benchmark.medical.stats import mean_ci, paired_bootstrap

PROTOCOL = "085c1c56c8d51481d52e75c7c0db6acabb74d7c61a43396c5061df695c6a3843"
ROOT = RESULTS / "shared_api_qa" / PROTOCOL
PANEL = ROOT / "baseline_panel_top20"
IMEDRAG = ROOT / "imedrag_panel_top20"
K = 20


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _cell(rows: list[dict]) -> dict:
    ordered = sorted(rows, key=lambda row: row["qid"])
    return {
        "dataset": "medhopqa", "system": "imedrag", "k": K, "repeats": 1,
        "eval": "e3", "n_questions": len(ordered), "n_valid_attempts": len(ordered),
        "n_abstentions": sum(bool(row.get("abstained")) for row in ordered),
        "accuracy": asdict(mean_ci([float(row["acc"]) for row in ordered])),
        "em": asdict(mean_ci([float(row["em"]) for row in ordered])),
        "f1": asdict(mean_ci([float(row["f1"]) for row in ordered])),
        "answer_coverage": asdict(mean_ci([0.0 if row.get("abstained") else 1.0 for row in ordered])),
        "evidence_recall": asdict(mean_ci([float(row["evidence_recall"]) for row in ordered])),
        "complete_evidence_recall": asdict(mean_ci([float(row["complete_evidence_recall"]) for row in ordered])),
    }


def score() -> tuple[dict, dict]:
    baseline = json.loads((PANEL / "summary.json").read_text(encoding="utf-8"))
    rows = _rows(IMEDRAG / "items.jsonl")
    imedrag = {row["qid"]: row for row in rows}
    qids = sorted(imedrag)
    if len(rows) != len(imedrag) != 342 or not all(_reusable(row) for row in rows):
        raise ValueError("i-MedRAG top-20 cell is not complete")
    if any(row["k"] != K or row["repeat"] != 0 or row["system"] != "imedrag" for row in rows):
        raise ValueError("unexpected i-MedRAG row identity")
    combined_rows = _rows(PANEL / "items.jsonl")
    by_system: dict[str, dict[str, dict]] = {}
    for row in combined_rows:
        if row["k"] == K and row["repeat"] == 0:
            by_system.setdefault(row["system"], {})[row["qid"]] = row
    if len(baseline["cells"]) != 7 or len(by_system) != 7:
        raise ValueError("expected exactly seven completed baseline cells")
    if any(set(by_system[system]) != set(qids) for system in by_system):
        raise ValueError("baseline question sets differ from i-MedRAG")
    cell = _cell(rows)
    paired: dict[str, dict] = {}
    for system in baseline["cells"].keys():
        name = system.split("|")[1]
        other = by_system[name]
        if name == "imedrag":
            continue
        for metric, field in (("acc", "acc"), ("er", "evidence_recall")):
            paired[f"medhopqa|imedrag-{name}|k{K}|r1|{metric}"] = paired_bootstrap(
                [float(imedrag[qid][field]) for qid in qids],
                [float(other[qid][field]) for qid in qids],
            )
    imedrag_summary = {
        "eval": "imedrag_top20_baseline", "top_k": K, "repeats": 1, "protocol": PROTOCOL,
        "cells": {f"medhopqa|imedrag|k{K}|r1": cell},
        "scope": "MedHopQA validation; repeat-1; Ours excluded; i-MedRAG baseline-only cell and paired baseline contrasts",
        "paired_imedrag_minus_baseline": paired,
    }
    eight = dict(baseline)
    eight["cells"] = {**baseline["cells"], **imedrag_summary["cells"]}
    eight["paired_baseline_minus_baseline"] = {**baseline["paired_baseline_minus_baseline"], **paired}
    eight["scope"] = "MedHopQA validation top-20 repeat-1 baseline panel; eight baselines; Ours excluded"
    if len(eight["cells"]) != 8 or len(eight["paired_baseline_minus_baseline"]) != 56:
        raise ValueError("combined top-20 summary cardinality mismatch")
    return imedrag_summary, eight


def main() -> None:
    imedrag, eight = score()
    for path, value in ((IMEDRAG / "summary.json", imedrag), (PANEL / "summary_eight_baselines.json", eight)):
        path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    cell = imedrag["cells"]["medhopqa|imedrag|k20|r1"]
    significant = sum(bool(item["significant"]) for item in imedrag["paired_imedrag_minus_baseline"].values())
    print(json.dumps({
        "accuracy": cell["accuracy"], "evidence_recall": cell["evidence_recall"],
        "n_abstentions": cell["n_abstentions"],
        "paired_contrasts": len(imedrag["paired_imedrag_minus_baseline"]),
        "significant_contrasts": significant,
    }, indent=2))


if __name__ == "__main__":
    main()

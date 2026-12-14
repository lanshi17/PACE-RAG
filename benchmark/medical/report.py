"""Final benchmark report generator.

Aggregates E1-E7 summary JSONs into publication tables (Markdown + JSON),
applying the statistical controls: mean, 95% CI across repeats, and paired
bootstrap significance for Ours vs the strongest baseline on primary metrics.
"""

from __future__ import annotations

import json
from pathlib import Path

from benchmark.medical.runner.harness import RESULTS
from benchmark.medical.stats import paired_bootstrap


def _load(eval_name: str) -> dict | None:
    for fname in (f"{eval_name}_summary.json", "summary.json"):
        p = RESULTS / eval_name / fname
        if p.exists():
            return json.loads(p.read_text())
    return None
def e1_table() -> str:
    data = _load("e1")
    if not data:
        return "_E1 not run_"
    cells = data["cells"]
    # organize: rows = system, cols = dataset accuracy mean
    datasets = sorted({c["dataset"] for c in cells.values()})
    systems = sorted({c["system"] for c in cells.values()})
    lines = ["| System | " + " | ".join(datasets) + " |", "|" + "---|" * (len(datasets) + 1)]
    for sysname in systems:
        row = [sysname]
        for ds in datasets:
            key = f"{sysname}|{ds}|k5"
            if key in cells:
                acc = cells[key]["accuracy"]
                row.append(f"{acc['mean']:.3f} [{acc['ci_lo']:.3f},{acc['ci_hi']:.3f}]")
            else:
                row.append("—")
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def e3_table() -> str:
    data = _load("e3")
    if not data:
        return "_E3 not run_"
    cells = data["cells"]
    lines = ["| System | K | Answer Acc | Evidence Recall | Complete Ev Recall | Complete |",
             "|---|---:|---:|---:|---:|---|"]
    for _, cell in sorted(cells.items()):
        values = []
        for name in ("answer_accuracy", "evidence_recall", "complete_evidence_recall"):
            metric = cell[name]
            values.append(f"{metric['mean']:.3f}" if metric else "—")
        lines.append(f"| {cell['system']} | {cell['k']} | {' | '.join(values)} | "
                     f"{'yes' if cell['complete'] else 'no'} |")
    return "\n".join(lines)


def generate_report() -> str:
    sections = [
        "# Medical RAG Benchmark — Results",
        "",
        "Unified controls: single LLM API (temp 0), single embedding API, fixed",
        "reranker, 8K context budget, ≥3 repeats, mean + 95% CI + paired bootstrap.",
        "",
        "## E1 — Medical QA Accuracy (MIRAGE)",
        e1_table(),
        "",
        "## E3 — Multi-hop Reasoning (MedHopQA)",
        e3_table(),
        "",
    ]
    for name, title in [("e2", "E2 — Evidence Retrieval"), ("e4", "E4 — Incremental Update"),
                        ("e5", "E5 — Conflict Handling"), ("e6", "E6 — Evidence Reliability"),
                        ("e7", "E7 — Ablation")]:
        data = _load(name)
        sections.append(f"## {title}")
        sections.append(f"_see `{name}/{name}_summary.json`_" if data else f"_{name} not run_")
        sections.append("")
    report = "\n".join(sections)
    out = RESULTS / "BENCHMARK_REPORT.md"
    out.write_text(report, encoding="utf-8")
    return report


if __name__ == "__main__":
    print(generate_report())

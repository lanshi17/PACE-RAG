"""Merge E3 per-system generation caches into a unified valid result set.

The full E3 comparison runs each system independently; some systems fail partway
(e.g. relay quota) and are re-run. Because every generation is cached by
(system, qid, k, repeat), the authoritative record is the union of the cache —
not any single run's e3_raw.jsonl. This module rebuilds the merged raw rows and
summary from the cache, dropping error rows, and reports per-system validity.
"""

from __future__ import annotations

import glob
import json
from pathlib import Path

from benchmark.medical.data_ops.datasets import load_medhopqa
from benchmark.medical.evals.e3_multihop import build_gold_map, summarize_e3
from benchmark.medical.evals.metrics import complete_evidence_recall, evidence_recall
from benchmark.medical.runner.harness import RESULTS

OUT = RESULTS / "e3"


def load_valid_e3_rows() -> list[dict]:
    """Load every valid (non-error) MedHopQA generation row from the cache."""
    rows = []
    seen = set()
    for f in glob.glob(str(RESULTS / "_cache" / "gen" / "*" / "*.json")):
        try:
            d = json.loads(open(f).read())
        except Exception:
            continue
        if d.get("dataset") != "medhopqa":
            continue
        if "error" in d.get("meta", {}):
            continue
        if not d.get("answer_text", "").strip():
            continue  # empty = truncated/failed; not a valid generation
        key = (d["system"], d["qid"], d["k"], d["repeat"])
        if key in seen:
            continue
        seen.add(key)
        rows.append(d)
    return rows


def rebuild_e3(index, out_path: Path | None = None) -> dict:
    """Rebuild merged e3 raw rows + summary from valid cached generations."""
    rows = load_valid_e3_rows()
    gold_map = build_gold_map(index, "validation")
    for r in rows:
        gold = gold_map.get(r["qid"], set())
        retrieved = set(r.get("context_ids", []))
        r["evidence_recall"] = evidence_recall(list(retrieved), gold)
        r["complete_evidence_recall"] = complete_evidence_recall(list(retrieved), gold)
        r["eval"] = "e3"
    out_path = out_path or (OUT / "e3_raw.jsonl")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    summary = summarize_e3(rows, ks=(5,))
    # annotate validity
    validity = {}
    for s in sorted({r["system"] for r in rows}):
        sub = [r for r in rows if r["system"] == s]
        validity[s] = len(sub)
    summary["valid_rows_per_system"] = validity
    (OUT / "e3_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    from benchmark.medical.retrievers.base import CorpusIndex
    idx = CorpusIndex()
    s = rebuild_e3(idx)
    print("valid rows per system:", s["valid_rows_per_system"])
    for key, cell in sorted(s["cells"].items()):
        print(f"{key:14s} ans_acc {cell['answer_accuracy']['mean']:.3f} "
              f"ev_recall {cell['evidence_recall']['mean']:.3f} "
              f"n={cell['n_questions']} reps={cell['n_repeats']}")

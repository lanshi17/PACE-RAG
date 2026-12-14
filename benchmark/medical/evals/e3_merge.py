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
    return summarize_e3(rows, question_ids=gold_map.keys())


if __name__ == "__main__":
    from benchmark.medical.retrievers.base import CorpusIndex
    idx = CorpusIndex()
    s = rebuild_e3(idx)
    for key, cell in sorted(s["cells"].items()):
        print(key, "answer accuracy", cell["answer_accuracy"],
              "valid attempts", cell["n_valid_attempts"], "complete", cell["complete"])

"""Post-hoc diagnostic for protected-baseline + corrective-context union.

It consumes only already frozen PRE contexts. The result is a candidate for a
future gold-blind selector, not a production change: this simple diagnostic
does not yet enforce the full token/source selector contract.
"""

from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[2]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import json
import statistics
from pathlib import Path
from typing import Any

from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from prenatal_rag.evidence_store import EvidenceStore

HOLDOUT = Path("docs/archive/2026-11-29/pace-frontier-holdout.json")
DATASET = dataset_path("prenatal-qa-unified62-seed42")
STORE = Path("tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store")
OUT = Path("docs/archive/2026-11-29/pace-frontier-union-candidate.json")


def run(*, out_path: Path = OUT, limits: tuple[int, ...] = (8, 12)) -> dict[str, Any]:
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    frozen = json.loads(HOLDOUT.read_text())
    gold = {str(row["question_id"]): row for row in json.loads(DATASET.read_text())}
    with EvidenceStore(STORE, read_only=True) as store:
        chunks = {int(chunk.anchor_id): chunk for chunk in store.iter_chunks()}
    policies: list[dict[str, Any]] = []
    for limit in limits:
        rows: list[dict[str, Any]] = []
        for item in frozen["rows"]:
            ids = list(dict.fromkeys(item["baseline_anchor_ids"] + item["corrective_anchor_ids"]))[:limit]
            evidence = [{"text": chunks[anchor].text, "source_id": chunks[anchor].source_id} for anchor in ids]
            claims = [str(value) for value in gold[item["question_id"]].get("must_have_statements", []) if str(value).strip()]
            overlap = statistics.fmean(float(lexical_coverage(claim, evidence)["matched_term_ratio"]) for claim in claims) if claims else 0.0
            rows.append({"question_id": item["question_id"], "selected_count": len(ids), "baseline_overlap": item["baseline_overlap"], "union_overlap": overlap, "delta": overlap - item["baseline_overlap"]})
        policies.append({"union_limit": limit, "mean_delta": round(statistics.fmean(row["delta"] for row in rows), 4), "wins_ties_losses": [sum(row["delta"] > 1e-12 for row in rows), sum(abs(row["delta"]) <= 1e-12 for row in rows), sum(row["delta"] < -1e-12 for row in rows)], "rows": rows})
    payload = {"artifact": "pace-frontier-union-candidate", "status": "completed_offline_posthoc", "source_artifact": str(HOLDOUT), "gold_isolation": "Consumes contexts frozen before gold; this diagnostic itself is post-hoc.", "policies": policies, "limitations": ["Union limits are not token/source-budget constrained selection.", "No production behavior changed.", "Must be rerun as a gold-blind candidate selector before promotion."]}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    print(json.dumps(run(out_path=args.out), ensure_ascii=False))

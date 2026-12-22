"""Describe paired development results from two already frozen service replays."""

from __future__ import annotations

import hashlib
import json
import random
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SINGLE = ROOT / "docs/archive/2026-12-02/pace-service-candidate-depth-sweep-current-r6.json"
FACET = ROOT / "docs/archive/2026-12-02/pace-service-facet-bound-replay.json"


def build_report() -> dict:
    single_bytes, facet_bytes = SINGLE.read_bytes(), FACET.read_bytes()
    single, facet = json.loads(single_bytes), json.loads(facet_bytes)
    if single.get("rrf_k") != 60 or single.get("external_requests") != 0 or facet.get("external_requests") != 0:
        raise ValueError("expected offline fixed-RRF replays")
    left = single["summary"]["8"]["rows"]
    right = facet["rows"]
    a = {row["question_id"]: row for row in left}
    b = {row["question_id"]: row for row in right}
    if len(left) != 50 or len(right) != 50 or len(a) != 50 or len(b) != 50 or a.keys() != b.keys():
        raise ValueError("replays must have the same 50 unique questions")
    rows = [{"question_id": qid, "source_recall_delta": b[qid]["gold_source_recall"] - a[qid]["gold_source_recall"], "lexical_overlap_delta": b[qid]["macro_claim_overlap"] - a[qid]["macro_claim_overlap"]} for qid in sorted(a)]
    rng = random.Random(20261203)
    deltas = [row["source_recall_delta"] for row in rows]
    means = sorted(statistics.fmean(rng.choice(deltas) for _ in deltas) for _ in range(10000))
    return {
        "artifact": "pace-facet-single-query-diagnostic-v1",
        "status": "completed_local_offline_posthoc",
        "external_requests": 0,
        "questions": len(rows),
        "source_recall_mean_delta": statistics.fmean(deltas),
        "source_recall_paired_bootstrap_95_ci": [means[250], means[9749]],
        "source_recall_wins_ties_losses": [sum(v > 0 for v in deltas), sum(v == 0 for v in deltas), sum(v < 0 for v in deltas)],
        "changed_source_recall": [row for row in rows if row["source_recall_delta"] != 0],
        "lexical_overlap_mean_delta": statistics.fmean(row["lexical_overlap_delta"] for row in rows),
        "inputs": {str(path.relative_to(ROOT)): hashlib.sha256(content).hexdigest() for path, content in [(SINGLE, single_bytes), (FACET, facet_bytes)]},
        "promotion_allowed": False,
        "limitations": ["Post-hoc development replays; other controls and store identity require verification before causal comparison.", "Source recall and lexical overlap are proxies, not semantic or answer quality.", "Neither replay is an independent holdout or an end-to-end ReMe QA comparison."],
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = build_report()
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

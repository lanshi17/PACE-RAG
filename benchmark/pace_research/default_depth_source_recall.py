"""Report the frozen PACE default-depth source recall without a SOTA claim."""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "docs/archive/2026-12-02/pace-service-candidate-depth-sweep-current-r6.json"


def build_report(source: Path = SOURCE) -> dict[str, Any]:
    content = source.read_bytes()
    sweep = json.loads(content)
    if sweep.get("status") != "completed_no_requests" or sweep.get("external_requests") != 0:
        raise ValueError("source must be a completed offline sweep")
    if sweep.get("rrf_k") != 60 or 8 not in sweep.get("depths", []):
        raise ValueError("source must include depth 8 with RRF k=60")
    rows = sweep["summary"]["8"]["rows"]
    ids = [row["question_id"] for row in rows]
    if len(rows) != 50 or len(set(ids)) != len(ids):
        raise ValueError("expected 50 uniquely identified development questions")
    values = [row["gold_source_recall"] for row in rows]
    if any(not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x) or not 0 <= x <= 1 for x in values):
        raise ValueError("source recall must contain finite values from 0 to 1")
    mean = statistics.fmean(values)
    if round(mean, 4) != sweep["summary"]["8"]["mean_gold_source_recall"]:
        raise ValueError("source summary does not match per-question recall")
    return {
        "artifact": "pace-default-depth-source-recall-v1",
        "status": "completed_local_offline_descriptive",
        "external_requests": 0,
        "candidate_limit": 8,
        "rrf_k": 60,
        "question_count": len(rows),
        "mean_exact_source_recall": round(mean, 4),
        "qa_generation_evaluated": False,
        "reme_context_evaluated": False,
        "cross_framework_superiority_supported": False,
        "production_promotion": False,
        "source": {"path": str(source.relative_to(ROOT)), "sha256": hashlib.sha256(content).hexdigest()},
        "limitations": [
            "Post-hoc development-set diagnostic using whole-question retrieval; no independent holdout.",
            "Source ID overlap does not establish semantic support, answer quality, or safety.",
            "No matched cross-framework or ReMe QA comparison was executed.",
        ],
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

"""Create a corrected view without changing the frozen historical registry."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HISTORICAL = ROOT / "docs/archive/2026-12-03/pace-experiment-frontier-registry-v1.json"
DEFAULT_RECALL = ROOT / "docs/archive/2026-12-03/pace-default-depth-source-recall-v1.json"
CORRECTION = ROOT / "docs/archive/2026-12-03/pace-cross-framework-comparison-correction.md"


def _binding(path: Path) -> dict[str, str]:
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def build_report() -> dict:
    previous = json.loads(HISTORICAL.read_text(encoding="utf-8"))
    recall = json.loads(DEFAULT_RECALL.read_text(encoding="utf-8"))
    if previous.get("artifact") != "pace-experiment-frontier-registry-v1":
        raise ValueError("unexpected historical registry")
    if recall.get("candidate_limit") != 8 or recall.get("rrf_k") != 60:
        raise ValueError("default-depth replay uses unexpected retrieval settings")
    if recall.get("cross_framework_superiority_supported") is not False:
        raise ValueError("default-depth replay must not claim cross-framework superiority")
    return {
        "artifact": "pace-experiment-frontier-corrected-v2",
        "status": "completed_local_offline_correction",
        "external_requests": 0,
        "historical_registry": _binding(HISTORICAL),
        "correction": _binding(CORRECTION),
        "default_depth_replay": _binding(DEFAULT_RECALL),
        "default_depth_source_recall": recall["mean_exact_source_recall"],
        "cross_framework_superiority_supported": False,
        "prior_cross_framework_claim": "withdrawn: different candidate limits and context stages",
        "reme_qa_evaluated": False,
        "independent_holdout_confirmed": False,
        "production_ready": False,
        "retained_policy": {"rrf_k": 60, "candidate_limit": 8, "mandatory_reme": True},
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

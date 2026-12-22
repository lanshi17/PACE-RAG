"""Summarize a locally reproducible partial metric win without SOTA overclaiming."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


SOURCE = Path("docs/archive/2026-12-02/pace-depth16-exact-fragment-paired-posthoc.json")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_report(*, root: Path, source_path: Path = SOURCE) -> dict[str, Any]:
    root = Path(root).resolve()
    source_path = Path(source_path).resolve()
    source = json.loads(source_path.read_text(encoding="utf-8"))
    metrics = source.get("metrics", {})
    recall = metrics.get("gold_source_recall", {})
    lexical = metrics.get("macro_claim_overlap", {})
    if source.get("status") != "completed_local_offline_exploration":
        raise ValueError("source exploration is not a completed local offline artifact")
    if recall.get("superiority_supported") is not True:
        raise ValueError("source does not support the claimed partial recall win")
    report = {
        "artifact": "pace-partial-metric-frontier-v1",
        "status": "completed_local_offline_exploration",
        "external_requests": 0,
        "scope": "partial_proxy_metric_only",
        "reference_label": "PACE whole-context development baseline",
        "cross_framework_sota_claim": False,
        "candidate": "exact_fragment_context",
        "comparisons": {
            "gold_source_recall": {
                "baseline_mean": recall.get("whole_mean"),
                "candidate_mean": recall.get("fragment_mean"),
                "mean_delta": recall.get("mean_delta"),
                "paired_bootstrap_95_ci": recall.get("paired_bootstrap_95_ci"),
                "exceeds_reference": True,
                "superiority_supported_in_source": True,
            },
            "macro_claim_lexical_coverage": {
                "baseline_mean": lexical.get("whole_mean"),
                "candidate_mean": lexical.get("fragment_mean"),
                "mean_delta": lexical.get("mean_delta"),
                "paired_bootstrap_95_ci": lexical.get("paired_bootstrap_95_ci"),
                "exceeds_reference": False,
                "superiority_supported_in_source": False,
            },
        },
        "decision": {
            "partial_metric_win": True,
            "production_promotion": False,
            "independent_holdout_required": True,
            "semantic_and_safety_review_required": True,
        },
        "source": {"path": source_path.relative_to(root).as_posix(), "sha256": _sha(source_path)},
        "limitations": [
            "This is a post-hoc development comparison against a PACE baseline, not a cross-framework SOTA benchmark.",
            "Gold-source recall and lexical overlap are retrieval/context proxies, not answer quality, safety, or clinical outcomes.",
            "The candidate remains blocked by the independent holdout and semantic/safety review gates.",
        ],
    }
    return report


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = args.out.resolve()
    if not output.is_relative_to(args.root.resolve()):
        raise SystemExit("output path must remain inside repository root")
    if output.exists():
        raise FileExistsError(output)
    result = build_report(root=args.root, source_path=args.source)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

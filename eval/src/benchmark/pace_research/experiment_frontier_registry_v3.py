"""Build a current offline frontier snapshot including paired channel evidence."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from benchmark.pace_research.experiment_frontier_registry_v2 import build_registry as build_v2

REPO = Path(__file__).resolve().parents[4]
CHANNEL_COMPARISON = REPO / "docs/archive/2026-12-03/pace-service-facet-channel-comparison-v2.json"
CHANNEL_RUNNER = REPO / "eval/src/benchmark/pace_research/service_facet_channel_comparison.py"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_registry() -> dict[str, Any]:
    result = build_v2()
    comparison = json.loads(CHANNEL_COMPARISON.read_text(encoding="utf-8"))
    if comparison.get("status") != "completed_posthoc_no_requests":
        raise ValueError("channel comparison is not a completed offline replay")
    if comparison.get("external_requests") != 0 or comparison.get("question_count") != 50:
        raise ValueError("channel comparison scope or request count is invalid")
    if comparison.get("input_sha256", {}).get("runner") != _sha(CHANNEL_RUNNER):
        raise ValueError("channel comparison runner hash drift")
    if comparison.get("input_sha256", {}).get("service_replay_runner") != _sha(
        REPO / "eval/src/benchmark/pace_research/service_facet_replay.py"
    ):
        raise ValueError("service replay runner hash drift")

    selected = comparison["summary"]["selected"]
    result["artifact"] = "pace-experiment-frontier-registry-v3"
    result["provenance"]["service_facet_channel_comparison"] = {
        "path": CHANNEL_COMPARISON.relative_to(REPO).as_posix(),
        "sha256": _sha(CHANNEL_COMPARISON),
    }
    result["provenance"]["service_facet_channel_runner"] = {
        "path": CHANNEL_RUNNER.relative_to(REPO).as_posix(),
        "sha256": _sha(CHANNEL_RUNNER),
    }
    result["retrieval_channel_comparison"] = {
        "question_count": comparison["question_count"],
        "selected_claim_overlap": {
            arm: selected["macro_claim_overlap"][arm] for arm in ("bm25", "vector", "rrf")
        },
        "selected_source_recall": {
            arm: selected["gold_source_recall"][arm] for arm in ("bm25", "vector", "rrf")
        },
        "rrf_vs_bm25_claim_overlap_ci": selected["macro_claim_overlap"]["rrf_vs_bm25"]["paired_bootstrap_95_ci"],
        "rrf_vs_vector_claim_overlap_ci": selected["macro_claim_overlap"]["rrf_vs_vector"]["paired_bootstrap_95_ci"],
        "rrf_vs_best_single_claim_overlap_ci": selected["macro_claim_overlap"]["rrf_vs_per_question_best_single"]["paired_bootstrap_95_ci"],
        "rrf_vs_vector_source_recall_ci": selected["gold_source_recall"]["rrf_vs_vector"]["paired_bootstrap_95_ci"],
        "decision": "local_proxy_advantage_over_vector_only; no stable advantage over BM25 or per-question best single; not SOTA evidence",
    }
    result["limitations"].append(
        "The paired channel comparison is a public development-set retrieval proxy; it does not establish framework-level superiority."
    )
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = args.out.resolve()
    if output.exists():
        raise FileExistsError(output)
    payload = build_registry()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"artifact": payload["artifact"], "status": payload["status"]}, ensure_ascii=False))

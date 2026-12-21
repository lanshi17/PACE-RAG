"""Build a read-only decision registry from frozen local experiments.

The registry makes proxy wins, rejected variants, and unchanged production
invariants visible in one small artifact.  It never promotes a candidate and
never calls a model or network service.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
CURRENT_INDEX = REPO / "docs/archive/2026-12-02/pace-current-experiment-index-v134.json"
CURRENT_AUDIT = REPO / "docs/archive/2026-12-02/pace-current-experiment-audit-v124.json"
READINESS = REPO / "docs/archive/2026-12-02/pace-experiment-readiness-summary-v1.json"
SOURCES = {
    "cross_framework_proxy": REPO / "docs/archive/2026-12-03/pace-cross-framework-partial-proxy-v1.json",
    "partial_metric_frontier": REPO / "docs/archive/2026-12-02/pace-partial-metric-frontier-v1.json",
    "candidate_depth_sweep": REPO / "docs/archive/2026-12-02/pace-service-candidate-depth-sweep-current-r6-binding.json",
    "reme_endpoint_reserve": REPO / "docs/archive/2026-12-02/pace-reme-endpoint-reserve-posthoc-audit-v3.json",
    "readiness_summary": READINESS,
    "reme_sdk_runtime_probe": REPO / "docs/archive/2026-12-03/pace-reme-sdk-runtime-probe-v1.json",
    "holdout_candidate_inventory": REPO / "docs/archive/2026-12-03/pace-holdout-candidate-inventory-v1.json",
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected an object: {path}")
    return payload


def _require_offline(payload: dict[str, Any], path: Path) -> None:
    if payload.get("external_requests") != 0:
        raise ValueError(f"external requests recorded in {path}")


def _proxy_frontier(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("decision", {}).get("partial_proxy_frontier") is not True:
        raise ValueError("cross-framework proxy is not a frontier result")
    references = payload["references"]
    best_name, best = max(references.items(), key=lambda item: item[1]["reference_mean"])
    return {
        "candidate_mean": payload["candidate"]["mean"],
        "strongest_reference": best_name,
        "strongest_reference_mean": best["reference_mean"],
        "delta_vs_strongest_reference": best["mean_delta"],
        "ci_vs_strongest_reference": best["paired_bootstrap_95_ci"],
        "proxy_superiority_supported": payload["decision"]["proxy_superiority_supported_against_all"],
        "promotion_allowed": payload["decision"]["production_promotion"],
    }


def _depth_decision(payload: dict[str, Any]) -> dict[str, Any]:
    summary = payload["summary"]
    return {
        "default_candidate_limit": payload["decision"]["default_candidate_limit"],
        "depth16_delta": summary["16"]["vs_top8_claim_overlap"]["mean_delta"],
        "depth16_ci": summary["16"]["vs_top8_claim_overlap"]["paired_bootstrap_95_ci"],
        "depth32_delta": summary["32"]["vs_top8_claim_overlap"]["mean_delta"],
        "depth32_ci": summary["32"]["vs_top8_claim_overlap"]["paired_bootstrap_95_ci"],
        "promotion_allowed": payload["decision"]["promote_candidate_limit"],
    }


def _reserve_decision(payload: dict[str, Any]) -> dict[str, Any]:
    summary = payload["summary"]
    return {
        "best_proxy_variant": "head_and_tail",
        "best_proxy_delta": summary["head_and_tail"]["paired_claim_lexical_coverage"]["mean_delta"],
        "best_proxy_ci": summary["head_and_tail"]["paired_claim_lexical_coverage"]["paired_bootstrap_95_ci"],
        "source_recall_delta": summary["head_and_tail"]["paired_gold_source_recall"]["mean_delta"],
        "promotion_allowed": payload["decision"]["promote_head_and_tail"],
    }


def _readiness_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    blockers = list(payload.get("blockers", []))
    return {
        "ready_for_execution": payload.get("ready_for_execution") is True,
        "ready_for_promotion": payload.get("ready_for_promotion") is True,
        "independent_question_set": {
            "status": "blocked" if "independent_candidate_not_ready" in blockers else "ready",
            "required": True,
        },
        "protocol_lock": {
            "status": "blocked" if "execution_gate_blocked" in blockers else "ready",
            "required": True,
        },
        "scoring_and_safety_review": {
            "status": "required_pending",
            "required": True,
        },
        "blockers": blockers,
    }


def _runtime_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": payload.get("status"),
        "installed_distribution_version": payload.get("installed_distribution_version"),
        "module_importable": payload.get("module_importable") is True,
        "real_reme_integration_executable": payload.get("real_reme_integration_executable") is True,
        "reason": payload.get("reason"),
    }


def _candidate_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "independent_candidate_available": payload.get("independent_candidate_available") is True,
        "candidate_count": len(payload.get("candidates", [])),
        "decision": payload.get("decision"),
    }


def build_registry(*, root: Path = REPO) -> dict[str, Any]:
    root = Path(root).resolve()
    loaded = {name: _load(path) for name, path in SOURCES.items()}
    for name, payload in loaded.items():
        _require_offline(payload, SOURCES[name])
    current_audit = _load(CURRENT_AUDIT)
    if current_audit.get("status") != "passed_local_offline":
        raise ValueError("current experiment audit is not passed_local_offline")
    frontier = _proxy_frontier(loaded["cross_framework_proxy"])
    partial = loaded["partial_metric_frontier"]["comparisons"]
    readiness = _readiness_snapshot(loaded["readiness_summary"])
    runtime = _runtime_snapshot(loaded["reme_sdk_runtime_probe"])
    candidates = _candidate_snapshot(loaded["holdout_candidate_inventory"])
    decisions = {
        "retain_rrf_k": 60,
        "retain_candidate_limit": 8,
        "mandatory_reme": True,
        "all_proxy_promotions_blocked": True,
        "production_ready": False,
        "answer_level_qa_complete": False,
        "real_reme_sdk_verified": runtime["real_reme_integration_executable"],
        "independent_holdout_candidate_available": candidates["independent_candidate_available"],
        "next_required_experiment": "independent_semantic_holdout",
    }
    return {
        "artifact": "pace-experiment-frontier-registry-v1",
        "status": "completed_local_offline_registry",
        "external_requests": 0,
        "current_audit": {
            "status": current_audit["status"],
            "path": CURRENT_AUDIT.relative_to(root).as_posix(),
            "sha256": _sha(CURRENT_AUDIT),
        },
        "frontier": {
            "cross_framework_exact_source_recall": frontier,
            "pace_fragment_context": {
                "source_recall_delta": partial["gold_source_recall"]["mean_delta"],
                "source_recall_ci": partial["gold_source_recall"]["paired_bootstrap_95_ci"],
                "lexical_delta": partial["macro_claim_lexical_coverage"]["mean_delta"],
                "lexical_ci": partial["macro_claim_lexical_coverage"]["paired_bootstrap_95_ci"],
                "promotion_allowed": loaded["partial_metric_frontier"]["decision"]["production_promotion"],
            },
        },
        "rejected_or_retained_variants": {
            "candidate_depth": _depth_decision(loaded["candidate_depth_sweep"]),
            "reme_endpoint_reserve": _reserve_decision(loaded["reme_endpoint_reserve"]),
        },
        "readiness": readiness,
        "reme_sdk_runtime": runtime,
        "holdout_candidates": candidates,
        "decisions": decisions,
        "provenance": {
            name: {"path": path.relative_to(root).as_posix(), "sha256": _sha(path)}
            for name, path in {"source_index": CURRENT_INDEX, "registry_source": Path(__file__).resolve(), **SOURCES}.items()
        },
        "limitations": [
            "The registry summarizes retrieval/context proxies and does not establish answer quality, safety, or clinical benefit.",
            "The cross-framework and fragment results are development or post-hoc artifacts, not independent holdout confirmation.",
            "No candidate is eligible for production until ReMe QA, semantic review, safety review, and independent holdout gates pass.",
        ],
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = args.out.resolve()
    if output.exists():
        raise FileExistsError(output)
    result = build_registry()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"artifact": result["artifact"], "status": result["status"], "decisions": result["decisions"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

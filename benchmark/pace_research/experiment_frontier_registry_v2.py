"""Build the current offline frontier registry without promotion."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
SOURCES = {
    "current_index": REPO / "docs/archive/2026-12-02/pace-current-experiment-index-v144.json",
    "current_audit": REPO / "docs/archive/2026-12-02/pace-current-experiment-audit-v134.json",
    "readiness": REPO / "docs/archive/2026-12-03/pace-experiment-readiness-summary-v3.json",
    "depth_sweep": REPO / "docs/archive/2026-12-03/pace-rrf-depth-sweep-v2.json",
    "facet_reserve": REPO / "docs/archive/2026-12-03/pace-facet-endpoint-reserve-factorial-current-v1.json",
    "facet_reserve_decision": REPO / "docs/archive/2026-12-03/pace-facet-endpoint-reserve-frontier-note-v1.json",
    "holdout_inventory": REPO / "docs/archive/2026-12-03/pace-holdout-candidate-inventory-v1.json",
    "reme_probe": REPO / "docs/archive/2026-12-03/pace-reme-sdk-runtime-probe-v1.json",
    "corrected_frontier": REPO / "docs/archive/2026-12-03/pace-experiment-frontier-corrected-v2.json",
    "retrieval_binding": REPO / "docs/archive/2026-12-03/pace-retrieval-implementation-binding-v1.json",
    "service_facet_replay": REPO / "docs/archive/2026-12-03/pace-service-facet-replay-current-v4.json",
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def build_registry(root: Path = REPO) -> dict[str, Any]:
    root = Path(root).resolve()
    missing = [str(path) for path in SOURCES.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError(", ".join(missing))
    loaded = {name: _load(path) for name, path in SOURCES.items()}
    if any(payload.get("external_requests") != 0 for payload in loaded.values()):
        raise ValueError("frontier inputs must be local-only")
    retrieval = _validate_retrieval_binding(loaded["retrieval_binding"], root)
    audit = loaded["current_audit"]
    if audit.get("status") != "passed_local_offline":
        raise ValueError("current audit is not passed_local_offline")
    depth = loaded["depth_sweep"]["per_depth"]
    reserve = loaded["facet_reserve"]["summary"]
    service_replay = loaded["service_facet_replay"]
    return {
        "artifact": "pace-experiment-frontier-registry-v2",
        "status": "completed_local_offline_registry",
        "external_requests": 0,
        "current": {
            "index": _binding(SOURCES["current_index"], root),
            "audit": _binding(SOURCES["current_audit"], root),
            "production_ready": False,
        },
        "retained_policy": {
            "rrf_k": 60,
            "candidate_limit": 8,
            "mandatory_reme": True,
            "reason": "depth 8 is retained; no candidate variant passed stable proxy gates",
        },
        "depth_frontier": {
            str(key): {
                "source_recall": value["retrieval_means"]["rrf"]["recall_at_k"],
                "claim_overlap": value["selected_context"]["macro_claim_overlap"],
                "mean_tokens": value["selected_context"]["mean_tokens"],
            }
            for key, value in depth.items()
        },
        "real_service_replay": {
            "questions": service_replay["summary"]["questions"],
            "mean_source_recall": service_replay["summary"]["mean_gold_source_recall"],
            "mean_claim_overlap": service_replay["summary"]["mean_macro_claim_overlap"],
            "external_requests": service_replay["external_requests"],
        },
        "rejected_variants": {
            "facet_endpoint_reserve": {
                name: {
                    "claim_overlap_delta": data["macro_claim_overlap"].get("mean_delta"),
                    "claim_overlap_ci": data["macro_claim_overlap"].get("paired_bootstrap_95_ci"),
                    "source_recall_delta": data["gold_source_recall"].get("mean_delta"),
                    "promotion_allowed": False,
                }
                for name, data in reserve.items()
                if name != "baseline"
            },
            "cross_framework_superiority": {
                "supported": False,
                "reason": "candidate depth and context stages were not aligned",
            },
        },
        "readiness": {
            "ready_for_execution": loaded["readiness"].get("ready_for_execution") is True,
            "ready_for_promotion": False,
            "blockers": loaded["readiness"].get("blockers", []),
        },
        "holdout": {
            "independent_candidate_available": loaded["holdout_inventory"].get("independent_candidate_available") is True,
        },
        "reme": {
            "real_integration_executable": loaded["reme_probe"].get("real_reme_integration_executable") is True,
            "reason": loaded["reme_probe"].get("reason"),
        },
        "retrieval_implementation": retrieval,
        "provenance": {name: _binding(path, root) for name, path in SOURCES.items()},
        "limitations": [
            "All candidate results are development or post-hoc retrieval proxies.",
            "No independent holdout, answer-level semantic Judge, or expert safety review is complete.",
            "This registry never authorizes production promotion.",
        ],
    }


def _binding(path: Path, root: Path) -> dict[str, str]:
    return {"path": path.relative_to(root).as_posix(), "sha256": _sha(path)}


def _validate_retrieval_binding(payload: dict[str, Any], root: Path) -> dict[str, Any]:
    required = {"bm25", "bridge", "search", "pipeline", "rrf", "regression_tests", "bridge_tests", "service_facet_replay_runner", "reme_inprocess_client", "http_service"}
    if payload.get("artifact") != "pace-retrieval-implementation-binding-v1":
        raise ValueError("unexpected retrieval binding artifact")
    files = payload.get("files")
    if not isinstance(files, dict) or set(files) != required:
        raise ValueError("retrieval binding does not cover the required implementation files")
    for item in files.values():
        path = root / str(item["path"])
        if not path.is_file() or _sha(path) != item.get("sha256"):
            raise ValueError(f"retrieval binding drift: {path}")
    replay = _load(SOURCES["service_facet_replay"])
    runner = files["service_facet_replay_runner"]
    replay_hash = replay.get("input_sha256", {}).get(str((root / runner["path"]).resolve()))
    if replay_hash != runner["sha256"]:
        raise ValueError("service replay is not bound to the current replay runner")
    return {"status": "verified_local_offline", "files": files}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = args.out.resolve()
    if output.exists():
        raise FileExistsError(output)
    result = build_registry()
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"artifact": result["artifact"], "status": result["status"]}, ensure_ascii=False))

"""Summarize offline experiment readiness and the next safe action."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from benchmark.pace_research.experiment_protocol_audit import audit_path


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summarize(index_path: Path, *, root: Path) -> dict[str, Any]:
    index_path = Path(index_path).resolve()
    root = Path(root).resolve()
    index = json.loads(index_path.read_text(encoding="utf-8"))
    items = index.get("items", {})
    protocol_path = root / items["experiment_protocol"]
    protocol_audit = audit_path(protocol_path, root=root)
    preflight = json.loads((root / items["holdout_registration_preflight"]).read_text(encoding="utf-8"))
    gate = json.loads((root / items["experiment_execution_gate"]).read_text(encoding="utf-8"))
    mutation = json.loads((root / items["experiment_protocol_mutation_audit"]).read_text(encoding="utf-8"))
    blockers: list[str] = []
    if protocol_audit["status"] != "passed_local_offline":
        blockers.append("protocol_audit_failed")
    if preflight.get("candidate_ready_for_protocol_binding") is not True:
        blockers.append("independent_candidate_not_ready")
    if gate.get("status") != "ready_local_offline" or gate.get("execution_ready") is not True:
        blockers.append("execution_gate_blocked")
    if mutation.get("status") != "passed_local_offline" or mutation.get("rejected_count") != mutation.get("mutation_count"):
        blockers.append("protocol_mutation_resistance_incomplete")
    if index.get("review_status", {}).get("completed") != 0:
        blockers.append("semantic_review_state_changed")
    if "production_ready=false." not in " ".join(str(value) for value in index.get("constraints", [])):
        blockers.append("production_ready_policy_changed")
    candidate_errors = [str(error) for error in preflight.get("errors", [])]
    candidate_error_counts = Counter(
        error.split(":", 1)[0] for error in candidate_errors
    )
    return {
        "artifact": "pace-experiment-readiness-summary-v1",
        "status": "passed_local_offline" if protocol_audit["status"] == "passed_local_offline" else "failed_local_offline",
        "external_requests": 0,
        "ready_for_execution": not blockers,
        "ready_for_promotion": False,
        "blockers": blockers,
        "blocker_details": {
            "candidate_preflight_errors": candidate_errors,
            "candidate_preflight_error_counts": dict(sorted(candidate_error_counts.items())),
            "execution_gate_reasons": list(gate.get("reasons", [])),
            "mutation_audit_errors": list(mutation.get("errors", [])),
        },
        "next_action": (
            "Freeze an independent question set, bind its candidate preflight, authorize semantic and safety rubrics, then re-run the execution gate."
            if "independent_candidate_not_ready" in blockers
            else "Keep the experiment in the current fail-closed state until every listed blocker is cleared."
        ),
        "required_inputs": [
            {
                "id": "independent_question_set",
                "required_when": "independent_candidate_not_ready" in blockers,
                "requirements": [
                    "at least 50 questions",
                    "split=independent_holdout",
                    "no historical question ID reuse",
                    "no normalized/NFKC question text reuse",
                    "candidate preflight status=passed_local_offline",
                ],
            },
            {
                "id": "protocol_lock",
                "required_when": "execution_gate_blocked" in blockers,
                "requirements": ["pre_registered state", "protocol lock path and SHA-256", "results_seen_before_registration=false"],
            },
            {
                "id": "scoring_and_safety_review",
                "required_when": True,
                "requirements": ["frozen semantic rubric", "frozen safety rubric", "authorized semantic review", "independent safety evaluator"],
            },
        ],
        "inputs": {
            "protocol": {"path": protocol_path.relative_to(root).as_posix(), "sha256": _sha(protocol_path)},
            "holdout_preflight": {"path": items["holdout_registration_preflight"], "sha256": _sha(root / items["holdout_registration_preflight"])},
            "execution_gate": {"path": items["experiment_execution_gate"], "sha256": _sha(root / items["experiment_execution_gate"])},
            "mutation_audit": {"path": items["experiment_protocol_mutation_audit"], "sha256": _sha(root / items["experiment_protocol_mutation_audit"])},
        },
        "checks": {
            "protocol_contract": protocol_audit["status"] == "passed_local_offline",
            "candidate_preflight": preflight.get("candidate_ready_for_protocol_binding") is True,
            "execution_gate": gate.get("execution_ready") is True,
            "mutation_resistance": mutation.get("rejected_count") == mutation.get("mutation_count") and mutation.get("status") == "passed_local_offline",
            "semantic_review_pending": index.get("review_status", {}).get("completed") == 0,
            "production_ready_false": "production_ready=false." in " ".join(str(value) for value in index.get("constraints", [])),
        },
        "limitations": [
            "This is an offline readiness summary, not semantic evidence or a clinical quality result.",
            "A ready execution plan would still not authorize production promotion without semantic and safety review.",
        ],
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = summarize(args.index, root=args.root)
    if args.out is not None:
        output = args.out.resolve()
        if not output.is_relative_to(args.root.resolve()):
            raise SystemExit("output path must remain inside repository root")
        if output.exists():
            raise FileExistsError(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "passed_local_offline" else 1


if __name__ == "__main__":
    raise SystemExit(main())

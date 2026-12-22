"""Mutation-test the experiment protocol contract without network or execution."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Callable

from benchmark.pace_research.experiment_protocol_audit import audit_protocol


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _mutations(payload: dict[str, Any]) -> list[tuple[str, Callable[[dict[str, Any]], None]]]:
    draft_index = next(
        index
        for index, item in enumerate(payload["experiments"])
        if item.get("id") == "independent_semantic_holdout"
    )
    historical_index = next(
        index
        for index, item in enumerate(payload["experiments"])
        if item.get("registration", {}).get("state") == "historical_posthoc"
    )

    def mutate(path: tuple[Any, ...], value: Any) -> Callable[[dict[str, Any]], None]:
        def apply(candidate: dict[str, Any]) -> None:
            current: Any = candidate
            for key in path[:-1]:
                current = current[key]
            current[path[-1]] = value

        return apply

    return [
        ("fixed_rrf_k", mutate(("experiments", historical_index, "fixed_policy", "rrf_k"), 61)),
        ("fixed_candidate_limit", mutate(("experiments", historical_index, "fixed_policy", "candidate_limit"), 7)),
        ("mandatory_reme", mutate(("experiments", historical_index, "fixed_policy", "mandatory_reme"), False)),
        ("production_ready", mutate(("experiments", historical_index, "fixed_policy", "production_ready"), True)),
        ("external_requests", mutate(("external_requests",), 1)),
        ("historical_promotion", mutate(("experiments", historical_index, "promotion_allowed"), True)),
        ("draft_execution_allowed", mutate(("experiments", draft_index, "execution_allowed"), True)),
        ("draft_result_binding", mutate(("experiments", draft_index, "result"), {})),
        ("draft_reuse_for_tuning", mutate(("experiments", draft_index, "data", "reused_for_tuning"), True)),
        ("draft_question_count", mutate(("experiments", draft_index, "data", "question_count"), 50)),
        ("draft_preflight_path", mutate(("experiments", draft_index, "candidate_preflight", "path"), "docs/archive/2026-12-02/pace-experiment-protocol-contract-v1.json")),
        ("draft_preflight_binding_removed", mutate(("experiments", draft_index, "candidate_preflight"), {})),
        ("draft_results_seen", mutate(("experiments", draft_index, "registration", "results_not_collected"), False)),
        ("draft_review_completed_without_evidence", mutate(("experiments", draft_index, "semantic_review", "state"), "completed")),
        ("draft_split_missing", mutate(("experiments", draft_index, "data", "split"), "")),
        ("historical_results_seen", mutate(("experiments", historical_index, "registration", "results_seen_before_registration"), False)),
        ("historical_holdout_relabel", mutate(("experiments", historical_index, "data", "status"), "independent_holdout")),
        ("duplicate_experiment_id", mutate(("experiments", draft_index, "id"), payload["experiments"][historical_index]["id"])),
    ]


def audit_mutations(protocol_path: Path, *, root: Path) -> dict[str, Any]:
    protocol_path = Path(protocol_path).resolve()
    root = Path(root).resolve()
    payload = json.loads(protocol_path.read_text(encoding="utf-8"))
    baseline = audit_protocol(payload, root=root)
    rows: list[dict[str, Any]] = []
    for name, mutation in _mutations(payload):
        candidate = copy.deepcopy(payload)
        mutation(candidate)
        result = audit_protocol(candidate, root=root)
        rows.append({"mutation": name, "status": result["status"], "errors": result["errors"]})
    rejected = sum(row["status"] == "failed_local_offline" for row in rows)
    errors: list[str] = []
    if baseline["status"] != "passed_local_offline":
        errors.append("baseline_protocol_failed")
    if rejected != len(rows):
        errors.append("mutation_not_fail_closed")
    return {
        "artifact": "pace-experiment-protocol-mutation-audit-v1",
        "status": "passed_local_offline" if not errors else "failed_local_offline",
        "external_requests": 0,
        "protocol": {"path": protocol_path.relative_to(root).as_posix(), "sha256": _sha(protocol_path)},
        "mutation_count": len(rows),
        "rejected_count": rejected,
        "errors": errors,
        "rows": rows,
        "policy": "Mutations are audited in memory; no model, network, command, or result execution occurs.",
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = audit_mutations(args.protocol, root=args.root)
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

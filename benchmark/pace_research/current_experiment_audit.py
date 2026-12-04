"""Read-only audit for the current PACE experiment index.

The audit checks the hash-bound index, its validation artifact, the semantic
review gate and the state document references.  It deliberately does not
rewrite the index or infer semantic quality from proxy metrics.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

EXPECTED_UNBOUND_ITEMS = frozenset(
    {"current_state", "goal_audit_validation", "current_experiment_audit"}
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _repo_path(repo: Path, value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"indexed path must remain in repository: {value}")
    resolved = (repo / path).resolve()
    if not resolved.is_relative_to(repo.resolve()):
        raise ValueError(f"indexed path escapes repository: {value}")
    return resolved


def _binding_consistency(index: dict[str, Any], validation: dict[str, Any]) -> list[str]:
    """Return structural inconsistencies between an index and its validator."""
    items = index.get("items")
    hashes = index.get("sha256")
    review = index.get("review_status")
    errors: list[str] = []
    if not isinstance(items, dict) or not isinstance(hashes, dict):
        return ["index_items_or_hashes_invalid"]
    if not isinstance(review, dict):
        return ["index_review_status_invalid"]

    item_keys = set(items)
    hash_keys = set(hashes)
    actual_unbound = item_keys - hash_keys
    if hash_keys - item_keys:
        errors.append("hash_keys_without_index_items")
    if actual_unbound != EXPECTED_UNBOUND_ITEMS:
        errors.append("unbound_index_items_do_not_match_policy")
    reported_unbound = validation.get("unbound_items")
    if not isinstance(reported_unbound, list) or set(reported_unbound) != actual_unbound:
        errors.append("validation_unbound_items_mismatch")

    def is_count(value: Any) -> bool:
        return type(value) is int and value >= 0

    if not is_count(validation.get("indexed_items")) or validation["indexed_items"] != len(item_keys):
        errors.append("validation_indexed_items_mismatch")
    if not is_count(validation.get("hash_bound_items")) or validation["hash_bound_items"] != len(hash_keys):
        errors.append("validation_hash_bound_items_mismatch")

    slots = review.get("review_slots")
    completed = review.get("completed")
    if not is_count(slots) or not is_count(completed) or completed > slots:
        errors.append("index_review_counts_invalid")
    else:
        if validation.get("review_slots") != slots:
            errors.append("validation_review_slots_mismatch")
        if validation.get("completed_reviews") != completed:
            errors.append("validation_completed_reviews_mismatch")
    if validation.get("semantic_promotion_gate") != review.get("semantic_promotion_gate"):
        errors.append("validation_semantic_gate_mismatch")
    if validation.get("blind_unblind_fail_closed") != (review.get("blind_unblind_fail_closed") is True):
        errors.append("validation_blind_review_gate_mismatch")
    if validation.get("supplement_version") != review.get("supplement_version"):
        errors.append("validation_supplement_version_mismatch")
    if validation.get("status") != "passed_local_offline":
        errors.append("validation_status_not_passed")
    for field in ("missing", "drift", "blind_review_drift"):
        value = validation.get(field)
        if not isinstance(value, list) or value:
            errors.append(f"validation_{field}_not_empty")
    return errors


def _goal_audit_evidence(
    index: dict[str, Any], *, repo: Path, current_index_name: str
) -> dict[str, Any]:
    """Recompute the goal audit's declared evidence without following cycles."""

    items = index.get("items")
    if not isinstance(items, dict):
        return {"ok": False, "missing": ["index_items"], "drift": [], "errors": []}
    goal_value = items.get("goal_audit")
    if not isinstance(goal_value, str):
        return {"ok": False, "missing": ["goal_audit"], "drift": [], "errors": []}
    try:
        goal_path = _repo_path(repo, goal_value)
    except ValueError:
        return {"ok": False, "missing": ["goal_audit"], "drift": [], "errors": ["goal_path_invalid"]}
    if not goal_path.is_file():
        return {"ok": False, "missing": ["goal_audit"], "drift": [], "errors": []}
    try:
        goal = json.loads(goal_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"ok": False, "missing": ["goal_audit"], "drift": [], "errors": ["goal_audit_invalid_json"]}
    paths = goal.get("evidence_paths")
    hashes = goal.get("evidence_sha256")
    if not isinstance(paths, dict) or not isinstance(hashes, dict):
        return {"ok": False, "missing": [], "drift": [], "errors": ["goal_evidence_declarations_invalid"]}
    missing: list[str] = []
    drift: list[dict[str, str]] = []
    errors: list[str] = []
    if set(hashes) - set(paths):
        errors.append("goal_evidence_hash_without_path")
    for key, expected in hashes.items():
        if key.startswith("index_"):
            continue
        value = paths.get(key)
        if not isinstance(value, str):
            missing.append(key)
            continue
        try:
            path = _repo_path(repo, value)
        except ValueError:
            missing.append(key)
            continue
        if Path(value).name == current_index_name:
            errors.append("goal_audit_recurses_current_index")
        if not path.is_file():
            missing.append(key)
            continue
        actual = _sha(path)
        if actual != expected:
            drift.append({"key": key, "path": value, "expected": expected, "actual": actual})
    return {"ok": not missing and not drift and not errors, "missing": sorted(set(missing)), "drift": drift, "errors": errors}


def _provenance_consistency(
    index: dict[str, Any], *, repo: Path, current_index_name: str
) -> dict[str, Any]:
    """Validate the reproducibility metadata without hashing generated outputs."""

    provenance = index.get("provenance")
    items = index.get("items")
    supersedes = index.get("supersedes")
    errors: list[str] = []
    drift: list[dict[str, str]] = []
    missing: list[str] = []
    # Current experiment generations after the execution-gate rollout must
    # carry all three lifecycle artifacts.  Older historical indexes remain
    # auditable without retroactively inventing those records.
    artifact = str(index.get("artifact", ""))
    version_match = re.fullmatch(r"pace-current-experiment-index-v(\d+)", artifact)
    if version_match is not None and int(version_match.group(1)) >= 90:
        required_lifecycle = {
            "experiment_protocol": "experiment_protocol",
            "holdout_registration_preflight": "holdout_registration_preflight",
            "experiment_execution_gate": "experiment_execution_gate",
        }
        for provenance_key, item_key in required_lifecycle.items():
            if not isinstance(provenance.get(provenance_key), dict):
                errors.append(f"provenance_{provenance_key}_missing")
            if not isinstance(items, dict) or not isinstance(items.get(item_key), str):
                errors.append(f"provenance_{item_key}_index_item_missing")
        if int(version_match.group(1)) >= 106:
            if not isinstance(provenance.get("experiment_protocol_mutation_audit"), dict):
                errors.append("provenance_experiment_protocol_mutation_audit_missing")
            if not isinstance(items, dict) or not isinstance(items.get("experiment_protocol_mutation_audit"), str):
                errors.append("provenance_experiment_protocol_mutation_audit_index_item_missing")
        if int(version_match.group(1)) >= 114:
            if not isinstance(provenance.get("experiment_readiness_summary"), dict):
                errors.append("provenance_experiment_readiness_summary_missing")
            if not isinstance(items, dict) or not isinstance(items.get("experiment_readiness_summary"), str):
                errors.append("provenance_experiment_readiness_summary_index_item_missing")
        if int(version_match.group(1)) >= 130:
            if not isinstance(provenance.get("partial_metric_frontier"), dict):
                errors.append("provenance_partial_metric_frontier_missing")
            if not isinstance(items, dict) or not isinstance(items.get("partial_metric_frontier"), str):
                errors.append("provenance_partial_metric_frontier_index_item_missing")
        if int(version_match.group(1)) >= 135:
            if not isinstance(provenance.get("experiment_frontier_registry"), dict):
                errors.append("provenance_experiment_frontier_registry_missing")
            if not isinstance(items, dict) or not isinstance(items.get("experiment_frontier_registry"), str):
                errors.append("provenance_experiment_frontier_registry_index_item_missing")
    if not isinstance(provenance, dict):
        return {"ok": False, "missing": [], "drift": [], "errors": ["provenance_missing"]}
    if provenance.get("offline") is not True:
        errors.append("provenance_not_offline")
    if provenance.get("external_requests") != 0:
        errors.append("provenance_external_requests_nonzero")
    commands = provenance.get("validation_commands")
    if not isinstance(commands, list) or not commands or any(not isinstance(value, str) or not value.strip() for value in commands):
        errors.append("provenance_validation_commands_invalid")
    else:
        allowed = re.compile(r"^uv run (pytest|ruff|python -m compileall)\b")
        forbidden = re.compile(r"(?:https?://|curl\b|wget\b|litellm\b|openai\b|httpx\b|requests\b)", re.IGNORECASE)
        if any(not allowed.match(value) for value in commands):
            errors.append("provenance_validation_command_not_local")
        if any(forbidden.search(value) for value in commands):
            errors.append("provenance_validation_command_may_access_network")
    if current_index_name in json.dumps(provenance, ensure_ascii=False):
        errors.append("provenance_recurses_current_index")

    def check_entry(name: str, entry: Any) -> Path | None:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or not isinstance(entry.get("sha256"), str):
            errors.append(f"provenance_{name}_invalid")
            return None
        if name == "source_index" and Path(entry["path"]).name == current_index_name:
            errors.append("provenance_recurses_current_index")
        try:
            path = _repo_path(repo, entry["path"])
        except ValueError:
            errors.append(f"provenance_{name}_path_invalid")
            return None
        if not path.is_file():
            missing.append(name)
            return None
        actual = _sha(path)
        if actual != entry["sha256"]:
            drift.append({"key": f"provenance.{name}", "path": entry["path"], "expected": entry["sha256"], "actual": actual})
        return path

    source_index = check_entry("source_index", provenance.get("source_index"))
    check_entry("source_goal_audit", provenance.get("source_goal_audit"))
    experiment_inputs = provenance.get("experiment_inputs")
    if not isinstance(experiment_inputs, dict) or not experiment_inputs:
        errors.append("provenance_experiment_inputs_invalid")
        experiment_inputs = {}
    for key, entry in experiment_inputs.items():
        input_path = check_entry(f"experiment_inputs.{key}", entry)
        if input_path is not None and isinstance(items, dict):
            expected_path = entry.get("path") if isinstance(entry, dict) else None
            if items.get(key) != expected_path:
                errors.append(f"provenance_experiment_input_not_index_item:{key}")
    if isinstance(supersedes, dict) and source_index is not None:
        if supersedes.get("path") != provenance.get("source_index", {}).get("path"):
            errors.append("provenance_source_index_path_not_supersedes")
        if supersedes.get("sha256") != provenance.get("source_index", {}).get("sha256"):
            errors.append("provenance_source_index_hash_not_supersedes")
    if source_index is not None and isinstance(items, dict) and isinstance(items.get("goal_audit"), str):
        try:
            previous = json.loads(source_index.read_text(encoding="utf-8"))
            previous_goal = previous.get("items", {}).get("goal_audit")
            if previous_goal != provenance.get("source_goal_audit", {}).get("path"):
                errors.append("provenance_source_goal_not_previous_index_goal")
        except (OSError, json.JSONDecodeError):
            errors.append("provenance_source_index_invalid_json")

    supplement = provenance.get("source_supplement")
    if supplement is not None:
        supplement_path = check_entry("source_supplement", supplement)
        if supplement_path is not None and isinstance(items, dict) and items.get("supplement") != supplement.get("path"):
            errors.append("provenance_supplement_not_index_item")
        validation_path_value = supplement.get("validation_path") if isinstance(supplement, dict) else None
        validation_hash = supplement.get("validation_sha256") if isinstance(supplement, dict) else None
        if not isinstance(validation_path_value, str) or not isinstance(validation_hash, str):
            errors.append("provenance_supplement_validation_invalid")
        else:
            try:
                validation_path = _repo_path(repo, validation_path_value)
            except ValueError:
                errors.append("provenance_supplement_validation_path_invalid")
            else:
                if not validation_path.is_file():
                    missing.append("source_supplement_validation")
                elif _sha(validation_path) != validation_hash:
                    drift.append({"key": "provenance.source_supplement.validation", "path": validation_path_value, "expected": validation_hash, "actual": _sha(validation_path)})
    validation_run = provenance.get("validation_run")
    if validation_run is not None:
        run_path = check_entry("validation_run", validation_run)
        if run_path is not None:
            try:
                run = json.loads(run_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                errors.append("provenance_validation_run_invalid_json")
            else:
                if run.get("status") != "passed_local_offline" or run.get("external_requests") != 0:
                    errors.append("provenance_validation_run_not_passed_offline")
                commands = run.get("commands")
                if not isinstance(commands, list) or not commands:
                    errors.append("provenance_validation_run_commands_invalid")
                    commands = []
                if run.get("command_count") != len(commands) or run.get("completed_count") != len(commands):
                    errors.append("provenance_validation_run_counts_mismatch")
                if any(
                    not isinstance(row, dict)
                    or row.get("returncode") != 0
                    or not isinstance(row.get("command"), str)
                    or not re.fullmatch(r"[0-9a-f]{64}", str(row.get("stdout_sha256", "")))
                    or not re.fullmatch(r"[0-9a-f]{64}", str(row.get("stderr_sha256", "")))
                    or not isinstance(row.get("duration_seconds"), (int, float))
                    or row.get("duration_seconds") < 0
                    for row in commands
                ):
                    errors.append("provenance_validation_run_command_failed")
                if not isinstance(run.get("policy"), str) or "local" not in run["policy"].lower() or "network" not in run["policy"].lower():
                    errors.append("provenance_validation_run_policy_invalid")
                declared_commands = provenance.get("validation_commands")
                actual_commands = [row.get("command") for row in commands] if isinstance(commands, list) else []
                if actual_commands != declared_commands:
                    errors.append("provenance_validation_run_commands_mismatch")
    experiment_protocol = provenance.get("experiment_protocol")
    protocol_result: dict[str, Any] | None = None
    if experiment_protocol is not None:
        protocol_path = check_entry("experiment_protocol", experiment_protocol)
        if isinstance(items, dict) and items.get("experiment_protocol") != experiment_protocol.get("path"):
            errors.append("provenance_experiment_protocol_not_index_item")
        if protocol_path is not None:
            try:
                from benchmark.pace_research.experiment_protocol_audit import audit_protocol

                protocol_result = audit_protocol(json.loads(protocol_path.read_text(encoding="utf-8")), root=repo)
            except (OSError, json.JSONDecodeError):
                errors.append("provenance_experiment_protocol_invalid_json")
            else:
                if protocol_result["status"] != "passed_local_offline":
                    errors.append("provenance_experiment_protocol_failed")
    holdout_preflight = provenance.get("holdout_registration_preflight")
    if holdout_preflight is not None:
        preflight_path = check_entry("holdout_registration_preflight", holdout_preflight)
        if isinstance(items, dict) and items.get("holdout_registration_preflight") != holdout_preflight.get("path"):
            errors.append("provenance_holdout_preflight_not_index_item")
        if preflight_path is not None:
            try:
                preflight_result = json.loads(preflight_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                errors.append("provenance_holdout_preflight_invalid_json")
            else:
                if preflight_result.get("artifact") != "pace-independent-holdout-preflight-v1":
                    errors.append("provenance_holdout_preflight_artifact_invalid")
                if preflight_result.get("status") not in {"passed_local_offline", "blocked_local_offline"}:
                    errors.append("provenance_holdout_preflight_status_invalid")
                if preflight_result.get("external_requests") != 0:
                    errors.append("provenance_holdout_preflight_external_requests_nonzero")
                if preflight_result.get("execution_ready") is not False:
                    errors.append("provenance_holdout_preflight_execution_not_closed")
    execution_gate = provenance.get("experiment_execution_gate")
    if execution_gate is not None:
        gate_path = check_entry("experiment_execution_gate", execution_gate)
        if isinstance(items, dict) and items.get("experiment_execution_gate") != execution_gate.get("path"):
            errors.append("provenance_execution_gate_not_index_item")
        if gate_path is not None:
            try:
                gate_result = json.loads(gate_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                errors.append("provenance_execution_gate_invalid_json")
            else:
                if gate_result.get("artifact") != "pace-experiment-execution-gate-v1":
                    errors.append("provenance_execution_gate_artifact_invalid")
                if gate_result.get("status") != "blocked_local_offline":
                    errors.append("provenance_execution_gate_not_blocked")
                if gate_result.get("external_requests") != 0:
                    errors.append("provenance_execution_gate_external_requests_nonzero")
                if gate_result.get("executed") is not False or gate_result.get("execution_ready") is not False:
                    errors.append("provenance_execution_gate_not_fail_closed")
                selected_protocol = provenance.get("experiment_protocol")
                gate_protocol = gate_result.get("protocol")
                if (
                    not isinstance(selected_protocol, dict)
                    or not isinstance(gate_protocol, dict)
                    or gate_protocol.get("path") != selected_protocol.get("path")
                    or gate_protocol.get("sha256") != selected_protocol.get("sha256")
                ):
                    errors.append("provenance_execution_gate_protocol_mismatch")
                gate_protocol_audit = gate_result.get("protocol_audit")
                if (
                    not isinstance(protocol_result, dict)
                    or not isinstance(gate_protocol_audit, dict)
                    or gate_protocol_audit.get("status") != protocol_result.get("status")
                    or gate_protocol_audit.get("execution_ready") != protocol_result.get("execution_ready")
                    or gate_protocol_audit.get("errors") != protocol_result.get("errors")
                ):
                    errors.append("provenance_execution_gate_protocol_audit_mismatch")
                if protocol_path is not None:
                    try:
                        protocol_payload = json.loads(protocol_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        protocol_payload = {}
                    target = next(
                        (
                            item
                            for item in protocol_payload.get("experiments", [])
                            if isinstance(item, dict) and item.get("id") == gate_result.get("experiment_id")
                        ),
                        None,
                    )
                    if target is None:
                        errors.append("provenance_execution_gate_experiment_missing")
                    elif (
                        target.get("registration", {}).get("state") != "draft_preregistration"
                        or target.get("execution_allowed") is not False
                        or target.get("data", {}).get("status") != "planned_independent_holdout"
                    ):
                        errors.append("provenance_execution_gate_target_not_closed")
    mutation_audit_entry = provenance.get("experiment_protocol_mutation_audit")
    if mutation_audit_entry is not None:
        mutation_path = check_entry("experiment_protocol_mutation_audit", mutation_audit_entry)
        if isinstance(items, dict) and items.get("experiment_protocol_mutation_audit") != mutation_audit_entry.get("path"):
            errors.append("provenance_protocol_mutation_audit_not_index_item")
        if mutation_path is not None:
            try:
                mutation_result = json.loads(mutation_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                errors.append("provenance_protocol_mutation_audit_invalid_json")
            else:
                if mutation_result.get("artifact") != "pace-experiment-protocol-mutation-audit-v1":
                    errors.append("provenance_protocol_mutation_audit_artifact_invalid")
                if mutation_result.get("status") != "passed_local_offline" or mutation_result.get("external_requests") != 0:
                    errors.append("provenance_protocol_mutation_audit_not_passed_offline")
                if mutation_result.get("rejected_count") != mutation_result.get("mutation_count"):
                    errors.append("provenance_protocol_mutation_audit_incomplete")
                selected_protocol = provenance.get("experiment_protocol")
                if (
                    not isinstance(selected_protocol, dict)
                    or mutation_result.get("protocol", {}).get("path") != selected_protocol.get("path")
                    or mutation_result.get("protocol", {}).get("sha256") != selected_protocol.get("sha256")
                ):
                    errors.append("provenance_protocol_mutation_audit_protocol_mismatch")
    readiness_entry = provenance.get("experiment_readiness_summary")
    if readiness_entry is not None:
        readiness_path = check_entry("experiment_readiness_summary", readiness_entry)
        if isinstance(items, dict) and items.get("experiment_readiness_summary") != readiness_entry.get("path"):
            errors.append("provenance_readiness_summary_not_index_item")
        if readiness_path is not None:
            try:
                readiness = json.loads(readiness_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                errors.append("provenance_readiness_summary_invalid_json")
            else:
                if readiness.get("artifact") != "pace-experiment-readiness-summary-v1":
                    errors.append("provenance_readiness_summary_artifact_invalid")
                if readiness.get("status") != "passed_local_offline" or readiness.get("external_requests") != 0:
                    errors.append("provenance_readiness_summary_not_passed_offline")
                if readiness.get("ready_for_execution") is not False or readiness.get("ready_for_promotion") is not False:
                    errors.append("provenance_readiness_summary_not_fail_closed")
                expected_input_map = {
                    "protocol": provenance.get("experiment_protocol"),
                    "holdout_preflight": provenance.get("holdout_registration_preflight"),
                    "execution_gate": provenance.get("experiment_execution_gate"),
                    "mutation_audit": provenance.get("experiment_protocol_mutation_audit"),
                }
                summary_inputs = readiness.get("inputs")
                if not isinstance(summary_inputs, dict):
                    errors.append("provenance_readiness_summary_inputs_missing")
                else:
                    for key, expected in expected_input_map.items():
                        if (
                            not isinstance(expected, dict)
                            or summary_inputs.get(key, {}).get("path") != expected.get("path")
                            or summary_inputs.get(key, {}).get("sha256") != expected.get("sha256")
                        ):
                            errors.append(f"provenance_readiness_summary_input_mismatch:{key}")
    frontier_entry = provenance.get("partial_metric_frontier")
    if frontier_entry is not None:
        frontier_path = check_entry("partial_metric_frontier", frontier_entry)
        if isinstance(items, dict) and items.get("partial_metric_frontier") != frontier_entry.get("path"):
            errors.append("provenance_partial_metric_frontier_not_index_item")
        if frontier_path is not None:
            try:
                frontier = json.loads(frontier_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                errors.append("provenance_partial_metric_frontier_invalid_json")
            else:
                if frontier.get("artifact") != "pace-partial-metric-frontier-v1":
                    errors.append("provenance_partial_metric_frontier_artifact_invalid")
                if frontier.get("status") != "completed_local_offline_exploration" or frontier.get("external_requests") != 0:
                    errors.append("provenance_partial_metric_frontier_not_offline")
                if frontier.get("cross_framework_sota_claim") is not False or frontier.get("decision", {}).get("production_promotion") is not False:
                    errors.append("provenance_partial_metric_frontier_scope_invalid")
    registry_entry = provenance.get("experiment_frontier_registry")
    if registry_entry is not None:
        registry_path = check_entry("experiment_frontier_registry", registry_entry)
        if isinstance(items, dict) and items.get("experiment_frontier_registry") != registry_entry.get("path"):
            errors.append("provenance_experiment_frontier_registry_not_index_item")
        if registry_path is not None:
            try:
                registry = json.loads(registry_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                errors.append("provenance_experiment_frontier_registry_invalid_json")
            else:
                if registry.get("artifact") not in {
                    "pace-experiment-frontier-registry-v1",
                    "pace-experiment-frontier-registry-v2",
                    "pace-experiment-frontier-registry-v3",
                    "pace-experiment-frontier-registry-v4",
                    "pace-experiment-frontier-registry-v5",
                    "pace-experiment-frontier-registry-v6",
                    "pace-experiment-frontier-registry-v7",
                    "pace-experiment-frontier-registry-v8",
                    "pace-experiment-frontier-registry-v9",
                    "pace-experiment-frontier-registry-v10",
                }:
                    errors.append("provenance_experiment_frontier_registry_artifact_invalid")
                if registry.get("status") != "completed_local_offline_registry" or registry.get("external_requests") != 0:
                    errors.append("provenance_experiment_frontier_registry_not_offline")
                decisions = registry.get("decisions", {})
                production_ready = registry.get("current", {}).get(
                    "production_ready", decisions.get("production_ready")
                )
                promotions_blocked = decisions.get(
                    "all_proxy_promotions_blocked", True
                )
                if production_ready is not False or promotions_blocked is not True:
                    errors.append("provenance_experiment_frontier_registry_scope_invalid")
    return {"ok": not missing and not drift and not errors, "missing": sorted(set(missing)), "drift": drift, "errors": errors}


def audit(
    index_path: Path,
    *,
    state_path: Path | None = None,
    repo: Path | None = None,
) -> dict[str, Any]:
    """Audit one index without changing any input artifact."""
    index_path = Path(index_path)
    repo = Path(repo or index_path.resolve().parents[2]).resolve()
    index = json.loads(index_path.read_text(encoding="utf-8"))
    index_hash = _sha(index_path)
    items = index.get("items")
    declared = index.get("sha256")
    if not isinstance(items, dict) or not isinstance(declared, dict):
        raise ValueError("index must contain items and sha256 objects")

    missing: list[str] = []
    drift: list[dict[str, str]] = []
    for key, expected in declared.items():
        value = items.get(key)
        if not isinstance(value, str):
            missing.append(key)
            continue
        try:
            path = _repo_path(repo, value)
        except ValueError:
            missing.append(key)
            continue
        if not path.is_file():
            missing.append(key)
            continue
        actual = _sha(path)
        if actual != expected:
            drift.append({"key": key, "path": value, "expected": expected, "actual": actual})

    structural: dict[str, Any] = {
        "indexed_items_matches": index.get("indexed_items") in (None, len(items)),
        "hash_bound_items_matches": index.get("hash_bound_items") in (None, len(declared)),
        "declared_items": len(items),
        "declared_hashes": len(declared),
    }

    validation: dict[str, Any] = {"present": False, "index_sha256_matches": False}
    validation_payload: dict[str, Any] = {}
    validation_value = items.get("goal_audit_validation")
    if isinstance(validation_value, str):
        validation_path = _repo_path(repo, validation_value)
        if validation_path.is_file():
            validation_payload = json.loads(validation_path.read_text(encoding="utf-8"))
            validation = {
                "present": True,
                "path": validation_value,
                "status": validation_payload.get("status"),
                "index_sha256": validation_payload.get("index_sha256"),
                "index_sha256_matches": validation_payload.get("index_sha256") == index_hash,
                "missing": validation_payload.get("missing", []),
                "drift": validation_payload.get("drift", []),
                "blind_review_drift": validation_payload.get("blind_review_drift", []),
                "indexed_items": validation_payload.get("indexed_items"),
                "hash_bound_items": validation_payload.get("hash_bound_items"),
                "review_slots": validation_payload.get("review_slots"),
                "completed_reviews": validation_payload.get("completed_reviews"),
                "unbound_items": validation_payload.get("unbound_items"),
                "semantic_promotion_gate": validation_payload.get("semantic_promotion_gate"),
                "blind_unblind_fail_closed": validation_payload.get("blind_unblind_fail_closed"),
                "supplement_version": validation_payload.get("supplement_version"),
            }
        else:
            missing.append("goal_audit_validation")

    review_status = index.get("review_status") or {}
    review_gate = {
        "packet_pending": review_status.get("three_arm_packet") == "pending_review",
        "slots": review_status.get("review_slots"),
        "completed": review_status.get("completed"),
        "blind_unblind_fail_closed": review_status.get("blind_unblind_fail_closed") is True,
        "promotion_gate": review_status.get("semantic_promotion_gate"),
        "blocked": review_status.get("semantic_promotion_gate")
        == "blocked_until_external_or_authorized_manual_review",
    }

    state_value = state_path or items.get("current_state")
    state = {"present": False, "references_index": False, "references_goal_audit": False}
    if isinstance(state_value, (str, Path)):
        if isinstance(state_value, Path) and state_value.is_absolute():
            try:
                state_rel = state_value.resolve().relative_to(repo).as_posix()
            except ValueError as exc:
                raise ValueError(f"state path must remain in repository: {state_value}") from exc
        else:
            state_rel = str(state_value)
        state_file = _repo_path(repo, state_rel)
        if state_file.is_file():
            text = state_file.read_text(encoding="utf-8")
            try:
                index_rel = index_path.resolve().relative_to(repo).as_posix()
            except ValueError:
                index_rel = index_path.name
            state = {
                "present": True,
                "path": state_rel,
                "references_index": index_rel in text or Path(index_rel).name in text,
                "references_goal_audit": Path(str(items.get("goal_audit", ""))).name in text,
            }
        else:
            missing.append("current_state")

    production_ready_false = "production_ready=false." in " ".join(
        str(value) for value in index.get("constraints", [])
    )
    binding_errors = _binding_consistency(index, validation_payload) if validation_payload else [
        "validation_artifact_unavailable"
    ]
    goal_evidence = _goal_audit_evidence(
        index,
        repo=repo,
        current_index_name=index_path.name,
    )
    provenance = _provenance_consistency(
        index,
        repo=repo,
        current_index_name=index_path.name,
    )
    checks = {
        **structural,
        "hashes_match": not missing and not drift,
        "validation_ok": validation["present"]
        and validation["index_sha256_matches"]
        and validation.get("status") == "passed_local_offline"
        and not validation.get("missing")
        and not validation.get("drift")
        and not validation.get("blind_review_drift"),
        "binding_consistency_ok": not binding_errors,
        "goal_audit_evidence_ok": goal_evidence["ok"],
        "provenance_ok": provenance["ok"],
        "review_gate_ok": all(
            (
                review_gate["packet_pending"],
                review_gate["blind_unblind_fail_closed"],
                review_gate["blocked"],
                isinstance(review_gate["slots"], int) and review_gate["slots"] > 0,
                review_gate["completed"] == 0,
            )
        ),
        "state_references_ok": state["present"]
        and state["references_index"]
        and state["references_goal_audit"],
        "production_ready_false": production_ready_false,
    }
    ok = all(checks.values())
    return {
        "artifact": "pace-current-experiment-audit",
        "status": "passed_local_offline" if ok else "failed_local_offline",
        "external_requests": 0,
        "index": str(index_path),
        "index_sha256": index_hash,
        "missing": sorted(set(missing)),
        "drift": drift,
        "validation": validation,
        "binding_errors": binding_errors,
        "goal_audit_evidence": goal_evidence,
        "provenance": provenance,
        "review_gate": review_gate,
        "state": state,
        "checks": checks,
        "limitations": [
            "Read-only repository consistency audit; it does not establish semantic evidence quality.",
            "A passing audit does not authorize candidate promotion or production release.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = audit(args.index, state_path=args.state)
    if args.out is not None:
        if args.out.exists():
            raise FileExistsError(args.out)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "passed_local_offline" else 1


if __name__ == "__main__":
    raise SystemExit(main())

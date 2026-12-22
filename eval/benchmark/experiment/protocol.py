"""Validate experiment design contracts before local results enter the ledger."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from benchmark.datasets import DatasetRegistry, DatasetRegistryError
from benchmark.experiment.policy import LEGACY_V1_POLICY, REQUIRED_FIXED_POLICY
ALLOWED_METRIC_CLASSES = {"proxy", "semantic", "safety", "clinical"}
ALLOWED_REVIEW_STATES = {"pending", "blocked", "completed"}
ALLOWED_DATA_STATUSES = {"independent_holdout", "planned_independent_holdout", "development_reuse", "historical_replay", "synthetic_contract"}
ALLOWED_REGISTRATION_STATES = {"historical_posthoc", "draft_preregistration", "pre_registered"}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _local_file(root: Path, value: Any) -> Path | None:
    """Resolve a repository-relative file reference, rejecting absolute/traversal paths."""

    if not isinstance(value, str) or not value.strip():
        return None
    candidate = Path(value)
    if candidate.is_absolute() or ".." in candidate.parts:
        return None
    resolved = (root / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()) or not resolved.is_file():
        return None
    return resolved


def _bound_local_json(value: Any, *, root: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Load a path/hash-bound local JSON object without following external refs."""

    if not isinstance(value, dict) or not isinstance(value.get("path"), str) or not isinstance(value.get("sha256"), str):
        return None, "binding_invalid"
    path = _local_file(root, value["path"])
    if path is None:
        return None, "binding_unavailable"
    if _sha(path) != value["sha256"]:
        return None, "binding_hash_drift"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None, "binding_json_invalid"
    if not isinstance(payload, dict):
        return None, "binding_json_invalid"
    return payload, None


def _dataset_spec_from_id(
    dataset_id: Any, *, prefix: str, root: Path, errors: list[str]
) -> dict[str, Any] | None:
    """Resolve a dataset_id through the immutable registry (no raw path)."""
    if not isinstance(dataset_id, str) or not dataset_id.strip():
        errors.append(f"{prefix}_dataset_id_invalid")
        return None
    try:
        registry = DatasetRegistry(root=root)
        loaded = registry.load(dataset_id.strip())
    except DatasetRegistryError as exc:
        message = str(exc)
        if "unknown dataset_id" in message:
            errors.append(f"{prefix}_dataset_id_unknown")
        else:
            errors.append(f"{prefix}_dataset_id_invalid:{type(exc).__name__}")
        return None
    spec = loaded.spec
    return {
        "dataset_id": spec.dataset_id,
        "version": spec.version,
        "path": spec.path,
        "sha256": spec.sha256,
        "question_count": spec.question_count,
        "question_ids_sha256": spec.question_ids_sha256,
        "question_texts_sha256": spec.question_texts_sha256,
        "split": spec.split,
        "holdout_status": spec.holdout_status,
        "reused_for_tuning": spec.reused_for_tuning,
    }


def _validate_dataset_id_binding(
    data: dict[str, Any],
    *,
    prefix: str,
    root: Path,
    errors: list[str],
) -> dict[str, Any] | None:
    """Validate protocol data whose source is a registered dataset_id."""
    if "dataset_id" not in data:
        return None
    spec = _dataset_spec_from_id(
        data.get("dataset_id"), prefix=prefix, root=root, errors=errors
    )
    if spec is None:
        return None
    if data.get("status") == "planned_independent_holdout":
        errors.append(f"{prefix}_planned_holdout_must_not_bind_dataset")
        return spec
    question_count = data.get("question_count")
    if question_count != spec["question_count"]:
        errors.append(f"{prefix}_dataset_question_count_mismatch")
    for key in ("question_ids_sha256", "question_texts_sha256"):
        if key in data and data.get(key) != spec[key]:
            errors.append(f"{prefix}_dataset_{key}_mismatch")
    if data.get("reused_for_tuning") is not spec["reused_for_tuning"]:
        errors.append(f"{prefix}_dataset_reuse_mismatch")
    if data.get("status") == "independent_holdout":
        if spec["holdout_status"] != "independent_holdout":
            errors.append(f"{prefix}_dataset_not_independent_holdout")
        if spec["reused_for_tuning"] is not False:
            errors.append(f"{prefix}_holdout_reuse_invalid")
    elif spec["holdout_status"] == "independent_holdout" and data.get("status") != "independent_holdout":
        errors.append(f"{prefix}_dataset_holdout_status_mismatch")
    legacy_binding = data.get("dataset_binding")
    if isinstance(legacy_binding, dict):
        if legacy_binding.get("path") != spec["path"] or legacy_binding.get("sha256") != spec["sha256"]:
            errors.append(f"{prefix}_dataset_binding_mismatch")
    return spec


def audit_protocol(payload: dict[str, Any], *, root: Path) -> dict[str, Any]:
    """Audit one protocol contract and its result bindings without network access."""

    errors: list[str] = []
    policy = LEGACY_V1_POLICY if payload.get("artifact") == "pace-experiment-protocol-contract-v1" else REQUIRED_FIXED_POLICY
    experiments = payload.get("experiments")
    if payload.get("external_requests") != 0:
        errors.append("external_requests_nonzero")
    if payload.get("status") != "protocol_contract_local_offline":
        errors.append("status_invalid")
    if not isinstance(experiments, list) or not experiments:
        errors.append("experiments_missing")
        experiments = []

    seen: set[str] = set()
    execution_candidates: list[bool] = []
    for index, experiment in enumerate(experiments):
        prefix = f"experiments[{index}]"
        if not isinstance(experiment, dict):
            errors.append(f"{prefix}_invalid")
            continue
        experiment_id = experiment.get("id")
        if not _text(experiment_id):
            errors.append(f"{prefix}_id_missing")
        elif experiment_id in seen:
            errors.append(f"{prefix}_id_duplicate")
        else:
            seen.add(experiment_id)
        for field in ("hypothesis", "control", "stopping_rule", "promotion_rule"):
            if not _text(experiment.get(field)):
                errors.append(f"{prefix}_{field}_missing")
        registration = experiment.get("registration")
        registered_candidate_ready = False
        if not isinstance(registration, dict) or registration.get("state") not in ALLOWED_REGISTRATION_STATES:
            errors.append(f"{prefix}_registration_state_invalid")
            registration_state = None
        else:
            registration_state = registration["state"]
            if registration_state == "historical_posthoc":
                if (
                    registration.get("results_seen_before_registration") is not True
                    or experiment.get("promotion_allowed") is not False
                    or experiment.get("execution_allowed") is True
                ):
                    errors.append(f"{prefix}_historical_registration_misrepresented")
            elif registration_state == "draft_preregistration":
                execution_candidates.append(False)
                blockers = experiment.get("execution_blockers")
                if experiment.get("execution_allowed") is not False or experiment.get("result") is not None:
                    errors.append(f"{prefix}_draft_execution_not_closed")
                if registration.get("results_not_collected") is not True:
                    errors.append(f"{prefix}_draft_results_state_invalid")
                if not isinstance(blockers, list) or not blockers or any(not _text(blocker) for blocker in blockers):
                    errors.append(f"{prefix}_draft_blockers_missing")
                if experiment.get("promotion_allowed") is not False:
                    errors.append(f"{prefix}_draft_promotion_not_closed")
            elif registration_state == "pre_registered":
                registered_candidate_ready = True
                protocol_lock = registration.get("protocol_lock")
                if not isinstance(protocol_lock, dict) or not isinstance(protocol_lock.get("path"), str) or not isinstance(protocol_lock.get("sha256"), str):
                    errors.append(f"{prefix}_protocol_lock_missing")
                    registered_candidate_ready = False
                else:
                    lock_path = _local_file(root, protocol_lock["path"])
                    if lock_path is None:
                        errors.append(f"{prefix}_protocol_lock_unavailable")
                        registered_candidate_ready = False
                    elif _sha(lock_path) != protocol_lock["sha256"]:
                        errors.append(f"{prefix}_protocol_lock_hash_drift")
                        registered_candidate_ready = False
                if registration.get("results_seen_before_registration") is not False:
                    errors.append(f"{prefix}_preregistration_temporal_order_invalid")
                    registered_candidate_ready = False
                if experiment.get("execution_allowed") is not True:
                    errors.append(f"{prefix}_preregistered_execution_not_authorized")
                    registered_candidate_ready = False
        data = experiment.get("data")
        dataset_spec: dict[str, Any] | None = None
        if not isinstance(data, dict) or data.get("status") not in ALLOWED_DATA_STATUSES:
            errors.append(f"{prefix}_data_status_invalid")
        else:
            dataset_spec = _validate_dataset_id_binding(
                data, prefix=prefix, root=root, errors=errors
            )
            if data.get("status") in {"planned_independent_holdout", "independent_holdout"}:
                candidate_preflight, preflight_error = _bound_local_json(
                    experiment.get("candidate_preflight"), root=root
                )
                if preflight_error is not None:
                    errors.append(f"{prefix}_candidate_preflight_{preflight_error}")
                    registered_candidate_ready = False
                elif candidate_preflight is None:
                    errors.append(f"{prefix}_candidate_preflight_binding_invalid")
                    registered_candidate_ready = False
                else:
                    if candidate_preflight.get("external_requests") != 0:
                        errors.append(f"{prefix}_candidate_preflight_external_requests")
                        registered_candidate_ready = False
                    if candidate_preflight.get("status") not in {"passed_local_offline", "blocked_local_offline"}:
                        errors.append(f"{prefix}_candidate_preflight_status_invalid")
                        registered_candidate_ready = False
                    if data.get("status") == "independent_holdout" and (
                        candidate_preflight.get("status") != "passed_local_offline"
                        or candidate_preflight.get("candidate_ready_for_protocol_binding") is not True
                    ):
                        errors.append(f"{prefix}_candidate_preflight_not_ready")
                        registered_candidate_ready = False
                    if data.get("status") == "independent_holdout":
                        dataset_binding = data.get("dataset_binding")
                        if dataset_binding is None and dataset_spec is not None:
                            dataset_binding = dataset_spec
                        candidate_binding = candidate_preflight.get("candidate")
                        if (
                            not isinstance(dataset_binding, dict)
                            or not isinstance(candidate_binding, dict)
                            or candidate_binding.get("path") != dataset_binding.get("path")
                            or candidate_binding.get("sha256") != dataset_binding.get("sha256")
                            or candidate_binding.get("question_count") != data.get("question_count")
                            or candidate_binding.get("question_ids_sha256") != dataset_binding.get("question_ids_sha256")
                            or candidate_binding.get("question_texts_sha256") != dataset_binding.get("question_texts_sha256")
                        ):
                            errors.append(f"{prefix}_candidate_preflight_dataset_mismatch")
                            registered_candidate_ready = False
                        if (
                            dataset_spec is not None
                            and isinstance(candidate_binding, dict)
                            and "dataset_id" in candidate_binding
                            and candidate_binding.get("dataset_id") != dataset_spec.get("dataset_id")
                        ):
                            errors.append(f"{prefix}_candidate_preflight_dataset_id_mismatch")
                            registered_candidate_ready = False
            if data.get("status") == "planned_independent_holdout":
                if registration_state != "draft_preregistration":
                    errors.append(f"{prefix}_planned_holdout_must_be_draft")
                if data.get("question_count") is not None or not _text(data.get("sample_size_plan")):
                    errors.append(f"{prefix}_planned_holdout_sample_plan_invalid")
                if data.get("reused_for_tuning") is not False:
                    errors.append(f"{prefix}_planned_holdout_not_independent")
            elif not isinstance(data.get("question_count"), int) or data["question_count"] <= 0:
                errors.append(f"{prefix}_data_question_count_invalid")
                registered_candidate_ready = False
            if not _text(data.get("split")):
                errors.append(f"{prefix}_data_split_missing")
            if data.get("status") in {"independent_holdout", "planned_independent_holdout"} and data.get("reused_for_tuning") is not False:
                errors.append(f"{prefix}_holdout_reuse_invalid")
                registered_candidate_ready = False
            if data.get("status") not in {"independent_holdout", "planned_independent_holdout"} and experiment.get("promotion_allowed") is not False:
                errors.append(f"{prefix}_promotion_on_nonindependent_data")
            if data.get("status") == "independent_holdout":
                if not _text(data.get("independent_source")):
                    errors.append(f"{prefix}_holdout_source_missing")
                    registered_candidate_ready = False
                binding = data.get("dataset_binding")
                if binding is None and dataset_spec is not None:
                    binding = dataset_spec
                if not isinstance(binding, dict) or not isinstance(binding.get("path"), str) or not isinstance(binding.get("sha256"), str):
                    errors.append(f"{prefix}_holdout_dataset_binding_invalid")
                    registered_candidate_ready = False
                else:
                    if dataset_spec is None:
                        dataset_path = _local_file(root, binding["path"])
                        if dataset_path is None:
                            errors.append(f"{prefix}_holdout_dataset_unavailable")
                            registered_candidate_ready = False
                        elif _sha(dataset_path) != binding["sha256"]:
                            errors.append(f"{prefix}_holdout_dataset_hash_drift")
                            registered_candidate_ready = False
                    if (
                        type(binding.get("question_count")) is not int
                        or binding.get("question_count") != data.get("question_count")
                        or not isinstance(binding.get("question_ids_sha256"), str)
                        or re.fullmatch(r"[0-9a-f]{64}", binding["question_ids_sha256"]) is None
                        or not isinstance(binding.get("question_texts_sha256"), str)
                        or re.fullmatch(r"[0-9a-f]{64}", binding["question_texts_sha256"]) is None
                    ):
                        errors.append(f"{prefix}_holdout_question_manifest_invalid")
                        registered_candidate_ready = False
        arms = experiment.get("arms")
        if not isinstance(arms, list) or len(arms) < 2 or any(not _text(arm) for arm in arms):
            errors.append(f"{prefix}_arms_invalid")
        fixed = experiment.get("fixed_policy")
        if not isinstance(fixed, dict):
            errors.append(f"{prefix}_fixed_policy_missing")
        else:
            for key, expected in policy.items():
                if type(fixed.get(key)) is not type(expected) or fixed.get(key) != expected:
                    errors.append(f"{prefix}_fixed_policy_{key}_invalid")
        metrics = experiment.get("metrics")
        if not isinstance(metrics, list) or not metrics:
            errors.append(f"{prefix}_metrics_missing")
        else:
            for metric_index, metric in enumerate(metrics):
                if not isinstance(metric, dict) or not _text(metric.get("name")):
                    errors.append(f"{prefix}_metric_{metric_index}_invalid")
                    continue
                if metric.get("class") not in ALLOWED_METRIC_CLASSES:
                    errors.append(f"{prefix}_metric_{metric_index}_class_invalid")
                if metric.get("class") == "proxy" and not _text(metric.get("limitation")):
                    errors.append(f"{prefix}_metric_{metric_index}_proxy_limitation_missing")
                if metric.get("class") in {"semantic", "safety", "clinical"} and registration_state != "draft_preregistration":
                    scoring = metric.get("scoring")
                    rubric = scoring.get("rubric") if isinstance(scoring, dict) else None
                    if not isinstance(scoring, dict) or not _text(scoring.get("method")) or not isinstance(rubric, dict) or not isinstance(rubric.get("path"), str) or not isinstance(rubric.get("sha256"), str):
                        errors.append(f"{prefix}_metric_{metric_index}_scoring_binding_invalid")
                        registered_candidate_ready = False
                    else:
                        rubric_path = _local_file(root, rubric["path"])
                        if rubric_path is None:
                            errors.append(f"{prefix}_metric_{metric_index}_rubric_unavailable")
                            registered_candidate_ready = False
                        elif _sha(rubric_path) != rubric["sha256"]:
                            errors.append(f"{prefix}_metric_{metric_index}_rubric_hash_drift")
                            registered_candidate_ready = False
        if experiment.get("promotion_allowed") is True:
            metric_classes = {metric.get("class") for metric in metrics if isinstance(metric, dict)} if isinstance(metrics, list) else set()
            if not {"semantic", "safety"}.issubset(metric_classes):
                errors.append(f"{prefix}_promotion_metrics_incomplete")
            if registration_state != "pre_registered":
                errors.append(f"{prefix}_promotion_requires_preregistration")
        review = experiment.get("semantic_review")
        if not isinstance(review, dict) or review.get("state") not in ALLOWED_REVIEW_STATES:
            errors.append(f"{prefix}_semantic_review_invalid")
        elif review.get("state") != "completed" and experiment.get("promotion_allowed") is not False:
            errors.append(f"{prefix}_promotion_not_closed_before_review")
        elif review.get("state") == "completed":
            evidence = review.get("evidence")
            if not isinstance(evidence, dict) or not isinstance(evidence.get("path"), str) or not isinstance(evidence.get("sha256"), str):
                errors.append(f"{prefix}_semantic_review_evidence_missing")
            else:
                evidence_path = _local_file(root, evidence["path"])
                if evidence_path is None:
                    errors.append(f"{prefix}_semantic_review_evidence_unavailable")
                elif _sha(evidence_path) != evidence["sha256"]:
                    errors.append(f"{prefix}_semantic_review_evidence_hash_drift")
        if experiment.get("promotion_allowed") is True and (not isinstance(review, dict) or review.get("state") != "completed"):
            errors.append(f"{prefix}_promotion_review_evidence_missing")
        result = experiment.get("result")
        if registration_state == "draft_preregistration":
            if result is not None:
                errors.append(f"{prefix}_draft_result_must_be_absent")
        elif registration_state == "pre_registered" and result is None:
            if experiment.get("promotion_allowed") is True:
                errors.append(f"{prefix}_promotion_result_binding_missing")
                registered_candidate_ready = False
        elif not isinstance(result, dict) or not isinstance(result.get("path"), str) or not isinstance(result.get("sha256"), str):
            errors.append(f"{prefix}_result_binding_invalid")
        else:
            path = _local_file(root, result["path"])
            if path is None:
                errors.append(f"{prefix}_result_missing")
            elif _sha(path) != result["sha256"]:
                errors.append(f"{prefix}_result_hash_drift")
            if registration_state == "pre_registered" and isinstance(data, dict) and data.get("status") == "independent_holdout":
                binding = data.get("dataset_binding")
                if binding is None and dataset_spec is not None:
                    binding = dataset_spec
                if (
                    not isinstance(binding, dict)
                    or type(result.get("question_count")) is not int
                    or result.get("question_count") != data.get("question_count")
                    or result.get("question_ids_sha256") != binding.get("question_ids_sha256")
                    or result.get("question_texts_sha256") != binding.get("question_texts_sha256")
                ):
                    errors.append(f"{prefix}_result_holdout_manifest_mismatch")
                    registered_candidate_ready = False
        if registration_state == "pre_registered":
            execution_candidates.append(registered_candidate_ready)
    return {
        "artifact": "pace-experiment-protocol-audit",
        "status": "passed_local_offline" if not errors else "failed_local_offline",
        "external_requests": 0,
        "experiment_count": len(experiments),
        "execution_candidate_count": len(execution_candidates),
        "execution_ready": any(execution_candidates) and not errors,
        "errors": errors,
        "checks": {
            "design_fields": not any("missing" in error or "invalid" in error for error in errors),
            "fixed_policy": not any("fixed_policy" in error for error in errors),
            "metric_boundaries": not any("metric" in error for error in errors),
            "promotion_closed": not any("promotion" in error for error in errors),
            "result_bindings": not any("result_" in error for error in errors),
            "drafts_fail_closed": not any("draft_" in error or "planned_holdout" in error for error in errors),
            "holdout_bindings": not any(
                "holdout_" in error or "rubric_" in error or "scoring_binding" in error
                for error in errors
            ),
        },
    }


def audit_path(path: Path, *, root: Path | None = None) -> dict[str, Any]:
    path = Path(path).resolve()
    root = Path(root or path.parents[2]).resolve()
    payload = json.loads(path.read_text(encoding="utf-8"))
    result = audit_protocol(payload, root=root)
    result["path"] = str(path)
    result["sha256"] = _sha(path)
    return result

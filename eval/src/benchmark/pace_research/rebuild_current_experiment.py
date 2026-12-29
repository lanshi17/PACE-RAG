"""Rebuild the current offline experiment ledger without network access.

The current experiment is represented by a goal audit, a source supplement,
an index, their validation records, and a read-only index audit.  This module
keeps generation order and the acyclic hash policy in one place so source
changes can be re-bound reproducibly instead of being repaired by hand.

The interface is intentionally small:

``build_plan``
    Read the previous current index and return the next artifacts in memory.
``write_rebuild``
    Persist a plan and run the read-only audit over the resulting files.

No network or model client is imported.  Existing output files are never
overwritten unless ``force=True`` is explicitly supplied by a caller.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from benchmark.pace_research.current_experiment_audit import audit
from benchmark.pace_research.eval05_preflight import validate_supplement


ROOT = Path(__file__).resolve().parents[4]
UNBOUND_ITEMS = frozenset(
    {"current_state", "goal_audit_validation", "current_experiment_audit"}
)


def _sha_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha(path: Path) -> str:
    return _sha_bytes(path.read_bytes())


def _dump(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _relative(root: Path, value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"path must stay inside repository: {value}")
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"path escapes repository: {value}")
    return resolved


def _version(path: str, stem: str) -> int:
    match = re.search(rf"{re.escape(stem)}-v(\d+)\.json$", Path(path).name)
    if match is None:
        raise ValueError(f"cannot read version from {path}")
    return int(match.group(1))


DEFAULT_VALIDATION_COMMANDS = (
    "uv run pytest -q tests/test_current_experiment_audit.py tests/test_current_goal_binding.py tests/test_goal_audit_evidence_hashes.py tests/test_current_state_references.py tests/test_rebuild_current_experiment.py tests/test_experiment_protocol_audit.py tests/test_experiment_protocol_mutation_audit.py tests/test_experiment_readiness_summary.py tests/test_experiment_frontier_registry.py tests/test_reme_sdk_runtime_probe.py tests/test_holdout_candidate_inventory.py tests/test_partial_metric_frontier.py tests/test_experiment_execution_gate.py tests/test_holdout_registration_preflight.py tests/test_eval05_current_source_manifest.py tests/test_eval05_supplement.py",
    "uv run ruff check eval/src/benchmark/pace_research/experiment_protocol_audit.py eval/src/benchmark/pace_research/experiment_protocol_mutation_audit.py eval/src/benchmark/pace_research/experiment_readiness_summary.py eval/src/benchmark/pace_research/experiment_frontier_registry.py eval/src/benchmark/pace_research/reme_sdk_runtime_probe.py eval/src/benchmark/pace_research/holdout_candidate_inventory.py eval/src/benchmark/pace_research/partial_metric_frontier.py eval/src/benchmark/pace_research/experiment_execution_gate.py eval/src/benchmark/pace_research/holdout_registration_preflight.py eval/src/benchmark/pace_research/current_experiment_audit.py eval/src/benchmark/pace_research/rebuild_current_experiment.py tests/test_experiment_protocol_audit.py tests/test_experiment_protocol_mutation_audit.py tests/test_experiment_readiness_summary.py tests/test_experiment_frontier_registry.py tests/test_reme_sdk_runtime_probe.py tests/test_holdout_candidate_inventory.py tests/test_partial_metric_frontier.py tests/test_experiment_execution_gate.py tests/test_holdout_registration_preflight.py tests/test_current_experiment_audit.py tests/test_rebuild_current_experiment.py tests/test_goal_audit_evidence_hashes.py",
    "uv run python -m compileall -q eval/src/benchmark/pace_research/experiment_protocol_audit.py eval/src/benchmark/pace_research/experiment_protocol_mutation_audit.py eval/src/benchmark/pace_research/experiment_readiness_summary.py eval/src/benchmark/pace_research/experiment_frontier_registry.py eval/src/benchmark/pace_research/reme_sdk_runtime_probe.py eval/src/benchmark/pace_research/holdout_candidate_inventory.py eval/src/benchmark/pace_research/partial_metric_frontier.py eval/src/benchmark/pace_research/experiment_execution_gate.py eval/src/benchmark/pace_research/holdout_registration_preflight.py eval/src/benchmark/pace_research/current_experiment_audit.py eval/src/benchmark/pace_research/rebuild_current_experiment.py pace_runtime prenatal_rag",
    "uv run pytest -q tests/test_reme_runtime_label_probe.py tests/test_reme_qa_runtime_contract_probe.py tests/test_reme_fail_closed_probe.py tests/test_reme_compaction_fail_closed_probe.py tests/test_reme_dropped_citation_probe.py tests/test_reme_http_roundtrip_probe.py tests/test_reme_http_comparison_gate_probe.py tests/test_reme_context_binding_audit.py tests/test_reme_endpoint_reserve_current_preflight.py tests/test_reme_endpoint_reserve_posthoc_audit.py tests/test_bm25_vector_rrf_contract.py tests/test_service_boundary.py tests/test_application_workflow.py tests/test_claim_guard.py tests/test_publication_gate_matrix.py tests/test_version_mixed_comparison_probe.py",
)


def _validate_local_command(command: str) -> list[str]:
    if not isinstance(command, str) or not command.strip():
        raise ValueError("validation command must be non-empty text")
    allowed = re.compile(r"^uv run (pytest|ruff|python -m compileall)\b")
    forbidden = re.compile(r"(?:https?://|curl\b|wget\b|litellm\b|openai\b|httpx\b|requests\b|[;&|`$<>\\])", re.IGNORECASE)
    if any(ord(char) < 32 or ord(char) == 127 for char in command):
        raise ValueError("validation command contains control characters")
    if not allowed.match(command) or forbidden.search(command):
        raise ValueError(f"validation command is not an approved local command: {command}")
    argv = shlex.split(command, posix=True)
    if len(argv) < 3 or argv[0:2] != ["uv", "run"]:
        raise ValueError(f"validation command is not an approved local command: {command}")
    runner = argv[2]
    if runner not in {"pytest", "ruff", "python"}:
        raise ValueError(f"validation runner is not approved: {runner}")
    if runner == "python" and argv[2:5] != ["python", "-m", "compileall"]:
        raise ValueError("only python -m compileall is approved")
    return argv


def run_validation_commands(
    *,
    root: Path,
    output_path: Path,
    commands: tuple[str, ...] = DEFAULT_VALIDATION_COMMANDS,
    timeout_seconds: int = 300,
) -> dict[str, Any]:
    """Execute the approved local validation commands and write a hash ledger."""

    root = Path(root).resolve()
    output_path = Path(output_path).resolve()
    if output_path.exists():
        raise FileExistsError(f"refusing to overwrite: {output_path}")
    rows: list[dict[str, Any]] = []
    overall_start = time.monotonic()
    for command in commands:
        argv = _validate_local_command(command)
        started = time.monotonic()
        completed = subprocess.run(
            argv,
            cwd=root,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        stdout = completed.stdout.encode("utf-8", errors="replace")
        stderr = completed.stderr.encode("utf-8", errors="replace")
        rows.append(
            {
                "command": command,
                "returncode": completed.returncode,
                "stdout_sha256": _sha_bytes(stdout),
                "stderr_sha256": _sha_bytes(stderr),
                "duration_seconds": round(time.monotonic() - started, 6),
            }
        )
        if completed.returncode != 0:
            break
    payload = {
        "artifact": "pace-local-validation-run",
        "status": "passed_local_offline" if len(rows) == len(commands) and all(row["returncode"] == 0 for row in rows) else "failed_local_offline",
        "external_requests": 0,
        "commands": rows,
        "command_count": len(commands),
        "completed_count": len(rows),
        "duration_seconds": round(time.monotonic() - overall_start, 6),
        "policy": "Only approved local uv run commands are executed; no network/model client is invoked.",
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(_dump(payload))
    if payload["status"] != "passed_local_offline":
        raise RuntimeError(json.dumps(payload, ensure_ascii=False))
    return payload


def rebind_supplement(
    source_path: Path,
    output_path: Path,
    *,
    manifest_path: Path,
    extra_paths: tuple[str, ...] = (),
    root: Path | None = None,
) -> dict[str, Any]:
    """Create a new supplement with current local file hashes.

    Existing entries are retained even when a file is unavailable, preserving
    fail-closed behaviour.  ``extra_paths`` is the explicit list of files that
    became part of the current-source experiment since the prior supplement.
    """

    source_path = Path(source_path).resolve()
    output_path = Path(output_path).resolve()
    manifest_path = Path(manifest_path).resolve()
    root = Path(root or source_path.parents[3]).resolve()
    if not source_path.is_file() or not manifest_path.is_file():
        raise ValueError("supplement and manifest must exist")
    if output_path.exists():
        raise FileExistsError(f"refusing to overwrite: {output_path}")
    validation_path = output_path.with_name(f"{output_path.stem}-validation.json")
    if validation_path.exists():
        raise FileExistsError(f"refusing to overwrite: {validation_path}")
    payload = json.loads(source_path.read_text(encoding="utf-8"))
    files = payload.get("files_sha256")
    if not isinstance(files, dict) or not files:
        raise ValueError("source supplement has no files_sha256 map")
    updated = dict(files)
    for name in tuple(updated):
        path = _relative(root, str(name))
        if path.is_file():
            updated[str(name)] = _sha(path)
    for name in extra_paths:
        path = _relative(root, str(name))
        if not path.is_file():
            raise ValueError(f"additional supplement path is missing: {name}")
        updated[str(name)] = _sha(path)
    payload["files_sha256"] = dict(sorted(updated.items()))
    payload["manifest_path"] = manifest_path.relative_to(root).as_posix()
    payload["manifest_sha256"] = _sha(manifest_path)
    previous_revision = payload.get("artifact_revision", "v0")
    previous_match = re.fullmatch(r"v(\d+)", str(previous_revision))
    output_match = re.search(r"-v(\d+)\.json$", output_path.name)
    if previous_match is None or output_match is None:
        raise ValueError("source supplement artifact_revision must be vN")
    revision = int(output_match.group(1))
    if revision <= int(previous_match.group(1)):
        raise ValueError("output supplement revision must advance source revision")
    payload["artifact_revision"] = f"v{revision}"
    payload["supersedes"] = {
        "path": source_path.relative_to(root).as_posix(),
        "sha256": _sha(source_path),
        "artifact_revision": previous_revision,
    }
    supplement_bytes = _dump(payload)
    # Validate the in-memory bytes first so a rejected rebind leaves no partial
    # output behind.
    checked = validate_supplement(
        supplement_bytes,
        expected_sha256=_sha_bytes(supplement_bytes),
        inputs_bytes=manifest_path.read_bytes(),
        root=root,
    )
    validation = {
        "artifact": f"{output_path.stem}-validation",
        "status": "passed_local_offline",
        "external_requests": 0,
        "supplement_path": output_path.relative_to(root).as_posix(),
        "supplement_sha256": _sha_bytes(supplement_bytes),
        "manifest_path": manifest_path.relative_to(root).as_posix(),
        "manifest_sha256": _sha(manifest_path),
        "checked_files": checked["checked"],
        "missing": [],
        "drift": [],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(supplement_bytes)
    validation_path.write_bytes(_dump(validation))
    return {
        "artifact": "pace_current_source_supplement_rebind",
        "status": "passed_local_offline",
        "external_requests": 0,
        "output": str(output_path),
        "artifact_revision": payload["artifact_revision"],
        "checked": checked["checked"],
        "sha256": _sha_bytes(supplement_bytes),
        "validation_path": str(validation_path),
        "validation_sha256": _sha(validation_path),
        "supersedes": payload["supersedes"],
    }


def _default_state_update(
    text: str,
    *,
    index_name: str,
    validation_name: str,
    audit_name: str,
    goal_name: str,
    old_index_name: str,
    old_goal_name: str,
) -> str:
    """Update current artifact references without leaving an older index first."""

    text = text.replace(old_index_name, index_name).replace(old_goal_name, goal_name)
    old_validation = old_index_name.removesuffix(".json") + "-validation.json"
    new_validation = index_name.removesuffix(".json") + "-validation.json"
    text = text.replace(old_validation, new_validation)
    lines = text.splitlines()
    index_line = next((i for i, line in enumerate(lines) if "当前实验索引：" in line), None)
    if index_line is None:
        raise ValueError("state document has no current-index sentence")
    prefix = lines[index_line].split("当前实验索引：", 1)[0]
    lines[index_line] = (
        f"{prefix}当前实验索引：`{index_name}` 汇总最新清单、验证、回归、片段实验、三方案审阅包和盲化审阅工具。"
        f"当前索引验证为 `{validation_name}`，只读一致性审计为 `{audit_name}`；两者均为 `passed_local_offline`。"
    )

    goal_line = next((i for i, line in enumerate(lines) if "目标审计更新为" in line), None)
    if goal_line is None:
        raise ValueError("state document has no goal-audit sentence")
    line = lines[goal_line]
    line = re.sub(r"目标审计更新为 `[^`]+`", f"目标审计更新为 `{goal_name}`", line)
    line = re.sub(r"当前索引验证与只读审计以 v\d+ 产物为准", f"当前索引验证与只读审计以 v{_version(index_name, 'pace-current-experiment-index')} 产物为准", line)
    lines[goal_line] = line
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class RebuildPlan:
    root: Path
    source_index_path: Path
    index_path: Path
    goal_path: Path
    supplement_path: Path | None
    supplement_validation_path: Path | None
    validation_path: Path
    audit_path: Path
    state_path: Path
    goal_bytes: bytes
    index_bytes: bytes
    validation_bytes: bytes
    state_text: str

    @property
    def artifacts(self) -> tuple[Path, ...]:
        return (
            self.goal_path,
            self.index_path,
            self.validation_path,
            self.audit_path,
            self.state_path,
        )

    @property
    def generated_artifacts(self) -> tuple[Path, ...]:
        """Files written by ``write_rebuild``; excludes its state-file edit."""
        return (self.goal_path, self.index_path, self.validation_path, self.audit_path)


def build_plan(
    source_index_path: Path,
    *,
    goal_version: int,
    index_version: int,
    audit_version: int,
    root: Path | None = None,
    state_path: Path | None = None,
    supplement_path: Path | None = None,
    validation_run_path: Path | None = None,
    experiment_protocol_path: Path | None = None,
    holdout_preflight_path: Path | None = None,
    execution_gate_path: Path | None = None,
    protocol_mutation_audit_path: Path | None = None,
    readiness_summary_path: Path | None = None,
    partial_metric_frontier_path: Path | None = None,
    experiment_frontier_registry_path: Path | None = None,
) -> RebuildPlan:
    """Build the next artifact set in memory, without writing anything."""

    source_index_path = Path(source_index_path).resolve()
    root = Path(root or source_index_path.parents[3]).resolve()
    source_index = json.loads(source_index_path.read_text(encoding="utf-8"))
    source_items = source_index.get("items")
    if not isinstance(source_items, dict):
        raise ValueError("source index has no items object")
    source_goal_rel = source_items.get("goal_audit")
    if not isinstance(source_goal_rel, str):
        raise ValueError("source index has no goal_audit path")
    source_goal_path = _relative(root, source_goal_rel)
    source_goal = json.loads(source_goal_path.read_text(encoding="utf-8"))

    if index_version <= _version(source_index_path.name, "pace-current-experiment-index"):
        raise ValueError("index_version must advance the source index")
    if goal_version <= _version(source_goal_path.name, "pace-goal-audit"):
        raise ValueError("goal_version must advance the source goal audit")
    if audit_version <= 0:
        raise ValueError("audit_version must be positive")
    old_audit_rel = source_items.get("current_experiment_audit")
    if not isinstance(old_audit_rel, str) or audit_version <= _version(old_audit_rel, "pace-current-experiment-audit"):
        raise ValueError("audit_version must advance the source audit")

    state_path = Path(state_path or root / source_items.get("current_state", ""))
    state_path = state_path.resolve()
    if not state_path.is_file():
        raise ValueError(f"missing state document: {state_path}")

    goal = json.loads(json.dumps(source_goal, ensure_ascii=False))
    goal["artifact"] = f"pace-goal-audit-v{goal_version}"
    paths = dict(goal.get("evidence_paths") or {})
    if not paths:
        raise ValueError("source goal audit must declare evidence_paths")
    # These two paths make the rebuild procedure itself part of the evidence
    # ledger.  They are source files, never generated artifacts, so no cycle is
    # introduced.
    paths["rebuild_tool"] = "eval/src/benchmark/pace_research/rebuild_current_experiment.py"
    paths["rebuild_tool_test"] = "tests/test_rebuild_current_experiment.py"
    paths["current_experiment_audit_source"] = "eval/src/benchmark/pace_research/current_experiment_audit.py"
    paths["current_experiment_audit_test"] = "tests/test_current_experiment_audit.py"
    paths["experiment_execution_gate_source"] = "eval/src/benchmark/pace_research/experiment_execution_gate.py"
    paths["experiment_execution_gate_test"] = "tests/test_experiment_execution_gate.py"
    for key, value in paths.items():
        path = _relative(root, value)
        if not path.is_file():
            raise ValueError(f"evidence path is missing: {key}={value}")
    goal["evidence_paths"] = paths

    index = json.loads(json.dumps(source_index, ensure_ascii=False))
    index["artifact"] = f"pace-current-experiment-index-v{index_version}"
    index["items"]["goal_audit"] = f"docs/archive/2026-12-02/pace-goal-audit-v{goal_version}.json"
    index["items"]["goal_audit_validation"] = f"docs/archive/2026-12-02/pace-current-experiment-index-v{index_version}-validation.json"
    index["items"]["current_experiment_audit"] = f"docs/archive/2026-12-02/pace-current-experiment-audit-v{audit_version}.json"
    index["items"]["rebuild_tool"] = "eval/src/benchmark/pace_research/rebuild_current_experiment.py"
    index["items"]["rebuild_tool_test"] = "tests/test_rebuild_current_experiment.py"
    index["items"]["experiment_execution_gate_source"] = "eval/src/benchmark/pace_research/experiment_execution_gate.py"
    index["items"]["experiment_execution_gate_test"] = "tests/test_experiment_execution_gate.py"
    if experiment_protocol_path is not None:
        experiment_protocol_path = Path(experiment_protocol_path).resolve()
        if not experiment_protocol_path.is_file():
            raise ValueError(f"missing experiment protocol: {experiment_protocol_path}")
        index["items"]["experiment_protocol"] = experiment_protocol_path.relative_to(root).as_posix()
        protocol_payload = json.loads(experiment_protocol_path.read_text(encoding="utf-8"))
        from benchmark.pace_research.experiment_protocol_audit import audit_protocol

        protocol_audit = audit_protocol(protocol_payload, root=root)
        if protocol_audit["status"] != "passed_local_offline":
            raise ValueError("experiment protocol contract failed")
        protocol_provenance = {
            "path": experiment_protocol_path.relative_to(root).as_posix(),
            "sha256": _sha(experiment_protocol_path),
            "audit": protocol_audit,
        }
        paths["experiment_protocol"] = experiment_protocol_path.relative_to(root).as_posix()
    if holdout_preflight_path is not None:
        holdout_preflight_path = Path(holdout_preflight_path).resolve()
        if not holdout_preflight_path.is_file() or not holdout_preflight_path.is_relative_to(root):
            raise ValueError(f"missing or out-of-repository holdout preflight: {holdout_preflight_path}")
        preflight = json.loads(holdout_preflight_path.read_text(encoding="utf-8"))
        if (
            preflight.get("artifact") != "pace-independent-holdout-preflight-v1"
            or preflight.get("status") not in {"passed_local_offline", "blocked_local_offline"}
            or preflight.get("external_requests") != 0
            or preflight.get("execution_ready") is not False
        ):
            raise ValueError("holdout preflight is not a valid offline candidate-only artifact")
        holdout_preflight_rel = holdout_preflight_path.relative_to(root).as_posix()
        index["items"]["holdout_registration_preflight"] = holdout_preflight_rel
        paths["holdout_registration_preflight"] = holdout_preflight_rel
    if execution_gate_path is not None:
        execution_gate_path = Path(execution_gate_path).resolve()
        if not execution_gate_path.is_file() or not execution_gate_path.is_relative_to(root):
            raise ValueError(f"missing or out-of-repository execution gate: {execution_gate_path}")
        execution_gate = json.loads(execution_gate_path.read_text(encoding="utf-8"))
        if (
            execution_gate.get("artifact") != "pace-experiment-execution-gate-v1"
            or execution_gate.get("status") not in {"ready_local_offline", "blocked_local_offline"}
            or execution_gate.get("external_requests") != 0
            or execution_gate.get("executed") is not False
        ):
            raise ValueError("execution gate is not a valid planning-only local artifact")
        bound_protocol_rel = (
            experiment_protocol_path.relative_to(root).as_posix()
            if experiment_protocol_path is not None
            else index["items"].get("experiment_protocol")
        )
        if not isinstance(bound_protocol_rel, str):
            raise ValueError("execution gate requires a bound experiment protocol")
        bound_protocol = _relative(root, bound_protocol_rel)
        if (
            execution_gate.get("protocol", {}).get("path") != bound_protocol_rel
            or execution_gate.get("protocol", {}).get("sha256") != _sha(bound_protocol)
        ):
            raise ValueError("execution gate protocol binding differs from the selected protocol")
        execution_gate_rel = execution_gate_path.relative_to(root).as_posix()
        index["items"]["experiment_execution_gate"] = execution_gate_rel
        paths["experiment_execution_gate"] = execution_gate_rel
    if protocol_mutation_audit_path is not None:
        protocol_mutation_audit_path = Path(protocol_mutation_audit_path).resolve()
        if not protocol_mutation_audit_path.is_file() or not protocol_mutation_audit_path.is_relative_to(root):
            raise ValueError(f"missing or out-of-repository mutation audit: {protocol_mutation_audit_path}")
        mutation_audit = json.loads(protocol_mutation_audit_path.read_text(encoding="utf-8"))
        selected_protocol_rel = experiment_protocol_path.relative_to(root).as_posix() if experiment_protocol_path is not None else index["items"].get("experiment_protocol")
        selected_protocol_hash = _sha(_relative(root, selected_protocol_rel)) if isinstance(selected_protocol_rel, str) else None
        if (
            mutation_audit.get("artifact") != "pace-experiment-protocol-mutation-audit-v1"
            or mutation_audit.get("status") != "passed_local_offline"
            or mutation_audit.get("external_requests") != 0
            or mutation_audit.get("rejected_count") != mutation_audit.get("mutation_count")
            or mutation_audit.get("protocol", {}).get("path") != selected_protocol_rel
            or mutation_audit.get("protocol", {}).get("sha256") != selected_protocol_hash
        ):
            raise ValueError("protocol mutation audit is not a passed audit of the selected protocol")
        mutation_audit_rel = protocol_mutation_audit_path.relative_to(root).as_posix()
        index["items"]["experiment_protocol_mutation_audit"] = mutation_audit_rel
        paths["experiment_protocol_mutation_audit"] = mutation_audit_rel
    if readiness_summary_path is not None:
        readiness_summary_path = Path(readiness_summary_path).resolve()
        if not readiness_summary_path.is_file() or not readiness_summary_path.is_relative_to(root):
            raise ValueError(f"missing or out-of-repository readiness summary: {readiness_summary_path}")
        readiness = json.loads(readiness_summary_path.read_text(encoding="utf-8"))
        if (
            readiness.get("artifact") != "pace-experiment-readiness-summary-v1"
            or readiness.get("status") != "passed_local_offline"
            or readiness.get("external_requests") != 0
            or readiness.get("ready_for_execution") is not False
            or readiness.get("ready_for_promotion") is not False
        ):
            raise ValueError("readiness summary is not a passed fail-closed summary")
        readiness_rel = readiness_summary_path.relative_to(root).as_posix()
        index["items"]["experiment_readiness_summary"] = readiness_rel
        paths["experiment_readiness_summary"] = readiness_rel
    if partial_metric_frontier_path is not None:
        partial_metric_frontier_path = Path(partial_metric_frontier_path).resolve()
        if not partial_metric_frontier_path.is_file() or not partial_metric_frontier_path.is_relative_to(root):
            raise ValueError(f"missing or out-of-repository partial metric frontier: {partial_metric_frontier_path}")
        frontier = json.loads(partial_metric_frontier_path.read_text(encoding="utf-8"))
        if (
            frontier.get("artifact") != "pace-partial-metric-frontier-v1"
            or frontier.get("status") != "completed_local_offline_exploration"
            or frontier.get("external_requests") != 0
            or frontier.get("cross_framework_sota_claim") is not False
            or frontier.get("decision", {}).get("production_promotion") is not False
        ):
            raise ValueError("partial metric frontier is not a bounded offline proxy report")
        frontier_rel = partial_metric_frontier_path.relative_to(root).as_posix()
        index["items"]["partial_metric_frontier"] = frontier_rel
        paths["partial_metric_frontier"] = frontier_rel
    if experiment_frontier_registry_path is not None:
        experiment_frontier_registry_path = Path(experiment_frontier_registry_path).resolve()
        if not experiment_frontier_registry_path.is_file() or not experiment_frontier_registry_path.is_relative_to(root):
            raise ValueError(f"missing or out-of-repository frontier registry: {experiment_frontier_registry_path}")
        registry = json.loads(experiment_frontier_registry_path.read_text(encoding="utf-8"))
        if (
            registry.get("artifact") not in {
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
            }
            or registry.get("status") != "completed_local_offline_registry"
            or registry.get("external_requests") != 0
            or registry.get("current", {}).get("production_ready", registry.get("decisions", {}).get("production_ready")) is not False
        ):
            raise ValueError("experiment frontier registry is not a closed offline artifact")
        registry_rel = experiment_frontier_registry_path.relative_to(root).as_posix()
        index["items"]["experiment_frontier_registry"] = registry_rel
        paths["experiment_frontier_registry"] = registry_rel
        paths["experiment_frontier_registry_source"] = "eval/src/benchmark/pace_research/experiment_frontier_registry.py"
        paths["experiment_frontier_registry_test"] = "tests/test_experiment_frontier_registry.py"
    index["provenance"] = {
        "policy": "This record binds input snapshots and validation commands; it never hashes the generated current index or audit.",
        "offline": True,
        "external_requests": 0,
        "source_index": {
            "path": source_index_path.relative_to(root).as_posix(),
            "sha256": _sha(source_index_path),
        },
        "source_goal_audit": {
            "path": source_goal_path.relative_to(root).as_posix(),
            "sha256": _sha(source_goal_path),
        },
        "validation_commands": [
            *DEFAULT_VALIDATION_COMMANDS,
        ],
    }
    if experiment_protocol_path is not None:
        index["provenance"]["experiment_protocol"] = protocol_provenance
    if holdout_preflight_path is not None:
        index["provenance"]["holdout_registration_preflight"] = {
            "path": holdout_preflight_rel,
            "sha256": _sha(holdout_preflight_path),
        }
    if execution_gate_path is not None:
        index["provenance"]["experiment_execution_gate"] = {
            "path": execution_gate_rel,
            "sha256": _sha(execution_gate_path),
        }
    if protocol_mutation_audit_path is not None:
        index["provenance"]["experiment_protocol_mutation_audit"] = {
            "path": mutation_audit_rel,
            "sha256": _sha(protocol_mutation_audit_path),
        }
    if readiness_summary_path is not None:
        index["provenance"]["experiment_readiness_summary"] = {
            "path": readiness_rel,
            "sha256": _sha(readiness_summary_path),
        }
    if partial_metric_frontier_path is not None:
        index["provenance"]["partial_metric_frontier"] = {
            "path": frontier_rel,
            "sha256": _sha(partial_metric_frontier_path),
        }
    if experiment_frontier_registry_path is not None:
        index["provenance"]["experiment_frontier_registry"] = {
            "path": registry_rel,
            "sha256": _sha(experiment_frontier_registry_path),
        }
    if validation_run_path is not None:
        validation_run_path = Path(validation_run_path).resolve()
        if not validation_run_path.is_file():
            raise ValueError(f"missing validation run: {validation_run_path}")
        validation_run = json.loads(validation_run_path.read_text(encoding="utf-8"))
        if validation_run.get("status") != "passed_local_offline" or validation_run.get("external_requests") != 0:
            raise ValueError("validation run is not a passed local offline run")
        index["items"]["validation_run"] = validation_run_path.relative_to(root).as_posix()
        index["provenance"]["validation_run"] = {
            "path": validation_run_path.relative_to(root).as_posix(),
            "sha256": _sha(validation_run_path),
        }
    if supplement_path is not None:
        supplement_rel = Path(supplement_path).resolve().relative_to(root).as_posix()
        supplement_validation = Path(supplement_path).resolve().with_name(
            f"{Path(supplement_path).stem}-validation.json"
        )
        if not supplement_validation.is_file():
            raise ValueError(f"missing supplement validation: {supplement_validation}")
        supplement_payload = json.loads(Path(supplement_path).read_text(encoding="utf-8"))
        supplement_validation_payload = json.loads(supplement_validation.read_text(encoding="utf-8"))
        if (
            supplement_validation_payload.get("status") != "passed_local_offline"
            or supplement_validation_payload.get("supplement_sha256") != _sha(Path(supplement_path))
        ):
            raise ValueError("supplement validation does not bind the selected supplement")
        index["items"]["supplement"] = supplement_rel
        index["items"]["supplement_current"] = supplement_rel
        validation_rel_for_supplement = supplement_validation.relative_to(root).as_posix()
        index["items"]["current_supplement_validation"] = validation_rel_for_supplement
        index["provenance"]["source_supplement"] = {
            "path": supplement_rel,
            "sha256": _sha(Path(supplement_path)),
            "validation_path": validation_rel_for_supplement,
            "validation_sha256": _sha(supplement_validation),
        }
        supplement_revision = re.search(r"-v(\d+)\.json$", Path(supplement_rel).name)
        if supplement_revision is None:
            raise ValueError("supplement path must end in -vN.json")
        index["review_status"]["supplement_version"] = f"v{supplement_revision.group(1)}"
        previous_supplement_rel = source_items.get("supplement")
        previous_supplement_version = _version(previous_supplement_rel, "pace-eval05-r6-http-line-current-supplement")
        paths["supplement"] = supplement_rel
        paths[f"supplement_v{previous_supplement_version}"] = previous_supplement_rel
        paths[f"supplement_v{supplement_revision.group(1)}"] = supplement_rel
        paths["current_supplement_validation"] = validation_rel_for_supplement
        for item in goal["items"]:
            if isinstance(item, dict):
                if item.get("id") == "current_source_supplement_integrity":
                    item["requirement"] = re.sub(r"v\d+ supplement", f"v{supplement_revision.group(1)} supplement", item.get("requirement", ""))
                if item.get("id") == "current_source_lineage_r9":
                    item["requirement"] = re.sub(r"v\d+ supplement", f"v{supplement_revision.group(1)} supplement", item.get("requirement", ""))
                evidence = item.get("evidence")
                if isinstance(evidence, list):
                    item["evidence"] = [
                        (
                            f"supplement_v{supplement_revision.group(1)}"
                            if value == f"supplement_v{previous_supplement_version}"
                            else value
                        )
                        for value in evidence
                    ]
        for item in goal["items"]:
            if isinstance(item, dict) and item.get("id") == "current_source_supplement_integrity":
                item["evidence"] = list(dict.fromkeys(item.get("evidence", []) + [
                    f"supplement_v{supplement_revision.group(1)}", "current_supplement_validation"
                ]))
        goal["current_source_supplement_validation"] = {
            "status": supplement_payload.get("status"),
            "validation_status": supplement_validation_payload.get("status"),
            "checked_files": supplement_validation_payload.get("checked_files"),
        }
    trace_keys = (
        "manifest",
        "supplement",
        "current_supplement_validation",
        "full_validation",
        "regression",
        "review_packet",
        "frontier_answer_verify",
        "publication_gate_matrix",
        "holdout_registration_preflight",
        "experiment_execution_gate",
        "experiment_protocol_mutation_audit",
        "experiment_readiness_summary",
        "partial_metric_frontier",
        "experiment_frontier_registry",
    )
    index["provenance"]["experiment_inputs"] = {}
    for key in trace_keys:
        value = index["items"].get(key)
        if not isinstance(value, str):
            continue
        path = _relative(root, value)
        if path.is_file():
            index["provenance"]["experiment_inputs"][key] = {
                "path": value,
                "sha256": _sha(path),
            }
    goal["evidence_paths"] = paths
    goal["evidence_sha256"] = {key: _sha(_relative(root, value)) for key, value in paths.items()}
    goal["supersedes"] = {
        "path": source_goal_path.relative_to(root).as_posix(),
        "sha256": _sha(source_goal_path),
    }
    goal_bytes = _dump(goal)
    index["sha256"] = {}
    for key, value in index["items"].items():
        if key in UNBOUND_ITEMS:
            continue
        if key == "goal_audit":
            index["sha256"][key] = _sha_bytes(goal_bytes)
        elif supplement_path is not None and value == Path(supplement_path).resolve().relative_to(root).as_posix():
            index["sha256"][key] = _sha(Path(supplement_path))
        elif supplement_path is not None and key == "current_supplement_validation":
            index["sha256"][key] = _sha(Path(supplement_path).resolve().with_name(f"{Path(supplement_path).stem}-validation.json"))
        else:
            path = _relative(root, value)
            if not path.is_file():
                raise ValueError(f"indexed path is missing: {key}={value}")
            index["sha256"][key] = _sha(path)
    index["supersedes"] = {
        "path": source_index_path.relative_to(root).as_posix(),
        "sha256": _sha(source_index_path),
    }
    index["next_experiment"] = (
        "Current artifacts are reproducibly rebuilt from explicit evidence paths and current source hashes; "
        "continue local offline diagnostics without promotion; retain RRF(k=60), candidate_limit=8, "
        "mandatory ReMe and production_ready=false."
    )
    index_bytes = _dump(index)
    index_rel = f"docs/archive/2026-12-02/pace-current-experiment-index-v{index_version}.json"
    validation_rel = f"docs/archive/2026-12-02/pace-current-experiment-index-v{index_version}-validation.json"
    validation = {
        "artifact": f"pace-current-experiment-index-v{index_version}-validation",
        "status": "passed_local_offline",
        "external_requests": 0,
        "index_sha256": _sha_bytes(index_bytes),
        "indexed_items": len(index["items"]),
        "hash_bound_items": len(index["sha256"]),
        "missing": [],
        "drift": [],
        "blind_review_drift": [],
        "supplement_version": index["review_status"].get("supplement_version"),
        "blind_unblind_fail_closed": index["review_status"].get("blind_unblind_fail_closed") is True,
        "review_slots": index["review_status"].get("review_slots"),
        "completed_reviews": index["review_status"].get("completed"),
        "semantic_promotion_gate": index["review_status"].get("semantic_promotion_gate"),
        "unbound_items": sorted(UNBOUND_ITEMS),
        "policy": "Hash direction is acyclic: current index binds goal audit; goal audit does not hash current index.",
    }
    validation_bytes = _dump(validation)
    state_rel = source_items.get("current_state")
    if not isinstance(state_rel, str):
        raise ValueError("source index has no current_state path")
    state_text = _default_state_update(
        state_path.read_text(encoding="utf-8"),
        index_name=Path(index_rel).name,
        validation_name=Path(validation_rel).name,
        audit_name=f"pace-current-experiment-audit-v{audit_version}.json",
        goal_name=Path(index["items"]["goal_audit"]).name,
        old_index_name=source_index_path.name,
        old_goal_name=Path(source_items["goal_audit"]).name,
    )
    return RebuildPlan(
        root=root,
        source_index_path=source_index_path,
        index_path=_relative(root, index_rel),
        goal_path=_relative(root, index["items"]["goal_audit"]),
        supplement_path=Path(supplement_path).resolve() if supplement_path else None,
        supplement_validation_path=(
            Path(supplement_path).resolve().with_name(f"{Path(supplement_path).stem}-validation.json")
            if supplement_path
            else None
        ),
        validation_path=_relative(root, validation_rel),
        audit_path=_relative(root, index["items"]["current_experiment_audit"]),
        state_path=state_path,
        goal_bytes=goal_bytes,
        index_bytes=index_bytes,
        validation_bytes=validation_bytes,
        state_text=state_text,
    )


def write_rebuild(plan: RebuildPlan, *, force: bool = False) -> dict[str, Any]:
    """Persist a plan and return the resulting read-only audit."""

    if not force:
        existing = [path for path in plan.generated_artifacts if path.exists()]
        if existing:
            raise FileExistsError("refusing to overwrite: " + ", ".join(str(p) for p in existing))
    targets = (*plan.generated_artifacts, plan.state_path)
    backups = {path: path.read_bytes() if path.is_file() else None for path in targets}
    try:
        plan.goal_path.write_bytes(plan.goal_bytes)
        plan.index_path.write_bytes(plan.index_bytes)
        plan.validation_path.write_bytes(plan.validation_bytes)
        plan.state_path.write_text(plan.state_text, encoding="utf-8")
        result = audit(plan.index_path, state_path=plan.state_path, repo=plan.root)
        if result["status"] != "passed_local_offline":
            raise RuntimeError(json.dumps(result, ensure_ascii=False))
        plan.audit_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return result
    except Exception:
        for path, content in backups.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(content)
        raise


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-index", type=Path, required=True)
    parser.add_argument("--goal-version", type=int, required=True)
    parser.add_argument("--index-version", type=int, required=True)
    parser.add_argument("--audit-version", type=int, required=True)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--supplement", type=Path, help="bind a newly rebuilt current-source supplement")
    parser.add_argument("--experiment-protocol", type=Path, help="bind and audit the experiment protocol contract in the rebuilt index")
    parser.add_argument("--validation-run", type=Path, help="bind a completed local validation run")
    parser.add_argument("--holdout-preflight", type=Path, help="bind a local holdout candidate preflight artifact")
    parser.add_argument("--execution-gate", type=Path, help="bind a planning-only experiment execution gate artifact")
    parser.add_argument("--protocol-mutation-audit", type=Path, help="bind a passed offline protocol mutation audit artifact")
    parser.add_argument("--readiness-summary", type=Path, help="bind a passed fail-closed readiness summary artifact")
    parser.add_argument("--partial-metric-frontier", type=Path, help="bind a bounded partial proxy metric report")
    parser.add_argument("--experiment-frontier-registry", type=Path, help="bind a closed offline experiment frontier registry")
    parser.add_argument(
        "--refresh-supplement",
        action="store_true",
        help="rebind the current supplement from local source hashes before rebuilding (requires --write)",
    )
    parser.add_argument("--write", action="store_true", help="persist the plan; default is a read-only preview")
    parser.add_argument("--force", action="store_true", help="allow overwriting generated artifacts")
    return parser


def main() -> int:
    args = _parser().parse_args()
    if args.refresh_supplement and not args.write:
        raise SystemExit("--refresh-supplement requires --write; use --supplement for a read-only preview")
    supplement_path = args.supplement
    created_supplement: Path | None = None
    if args.refresh_supplement:
        source_index_path = Path(args.source_index).resolve()
        source_index = json.loads(source_index_path.read_text(encoding="utf-8"))
        items = source_index.get("items", {})
        root = Path(args.root).resolve()
        source_supplement = _relative(root, items["supplement"])
        manifest_path = _relative(root, items["manifest"])
        revision = re.search(r"-v(\d+)\.json$", source_supplement.name)
        if revision is None:
            raise ValueError("source supplement path must end in -vN.json")
        next_version = int(revision.group(1)) + 1
        created_supplement = (
            Path(args.supplement).resolve()
            if args.supplement is not None
            else source_supplement.with_name(
                re.sub(r"-v\d+\.json$", f"-v{next_version}.json", source_supplement.name)
            )
        )
        rebind_supplement(
            source_supplement,
            created_supplement,
            manifest_path=manifest_path,
            extra_paths=(
                "eval/src/benchmark/pace_research/rebuild_current_experiment.py",
                "eval/src/benchmark/pace_research/current_experiment_audit.py",
                "eval/src/benchmark/pace_research/experiment_protocol_audit.py",
                "eval/src/benchmark/pace_research/experiment_execution_gate.py",
                "eval/src/benchmark/pace_research/eval05_preflight.py",
                "tests/test_rebuild_current_experiment.py",
                "tests/test_current_experiment_audit.py",
                "tests/test_experiment_protocol_audit.py",
                "tests/test_experiment_execution_gate.py",
                "tests/test_eval05_current_source_manifest.py",
                "tests/test_goal_audit_evidence_hashes.py",
                "tests/test_current_goal_binding.py",
                "docs/archive/2026-12-02/pace-experiment-protocol-contract-v1.json",
                "eval/src/benchmark/pace_research/experiment_frontier_registry.py",
                "tests/test_experiment_frontier_registry.py",
                "docs/archive/2026-12-03/pace-experiment-frontier-registry-v1.json",
                "eval/src/benchmark/pace_research/reme_sdk_runtime_probe.py",
                "tests/test_reme_sdk_runtime_probe.py",
                "docs/archive/2026-12-03/pace-reme-sdk-runtime-probe-v1.json",
                "eval/src/benchmark/pace_research/holdout_candidate_inventory.py",
                "tests/test_holdout_candidate_inventory.py",
                "docs/archive/2026-12-03/pace-holdout-candidate-inventory-v1.json",
            ),
            root=root,
        )
        supplement_path = created_supplement
    try:
        plan = build_plan(
            args.source_index,
            goal_version=args.goal_version,
            index_version=args.index_version,
            audit_version=args.audit_version,
            root=args.root,
            state_path=args.state,
            supplement_path=supplement_path,
            validation_run_path=args.validation_run,
            experiment_protocol_path=args.experiment_protocol,
            holdout_preflight_path=args.holdout_preflight,
            execution_gate_path=args.execution_gate,
            protocol_mutation_audit_path=args.protocol_mutation_audit,
            readiness_summary_path=args.readiness_summary,
            partial_metric_frontier_path=args.partial_metric_frontier,
            experiment_frontier_registry_path=args.experiment_frontier_registry,
        )
        if args.write:
            result = write_rebuild(plan, force=args.force)
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(json.dumps({"status": "planned_local_offline", "artifacts": [str(p) for p in plan.artifacts]}, ensure_ascii=False))
    except Exception:
        if created_supplement is not None:
            created_supplement.unlink(missing_ok=True)
            created_supplement.with_name(f"{created_supplement.stem}-validation.json").unlink(missing_ok=True)
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

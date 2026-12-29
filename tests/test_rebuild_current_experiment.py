from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from benchmark.pace_research.rebuild_current_experiment import (
    build_plan,
    rebind_supplement,
    run_validation_commands,
)


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs/archive/2026-12-02"
STATE = DOCS / "pace-current-experiment-state.md"
CURRENT_MATCH = re.search(r"pace-current-experiment-index-v(\d+)\.json", STATE.read_text(encoding="utf-8"))
assert CURRENT_MATCH is not None
CURRENT_VERSION = int(CURRENT_MATCH.group(1))
CURRENT = DOCS / f"pace-current-experiment-index-v{CURRENT_VERSION}.json"


def test_rebuild_plan_is_explicit_hash_bound_and_acyclic() -> None:
    plan = build_plan(
        CURRENT,
        goal_version=CURRENT_VERSION + 1,
        index_version=CURRENT_VERSION + 1,
        audit_version=CURRENT_VERSION - 9,
        root=ROOT,
    )
    goal = json.loads(plan.goal_bytes)
    index = json.loads(plan.index_bytes)
    validation = json.loads(plan.validation_bytes)

    assert goal["artifact"] == f"pace-goal-audit-v{CURRENT_VERSION + 1}"
    assert index["artifact"] == f"pace-current-experiment-index-v{CURRENT_VERSION + 1}"
    assert index["items"]["goal_audit"] == f"docs/archive/2026-12-02/pace-goal-audit-v{CURRENT_VERSION + 1}.json"
    assert index["items"]["current_experiment_audit"] == (
        f"docs/archive/2026-12-02/pace-current-experiment-audit-v{CURRENT_VERSION - 9}.json"
    )
    assert f"pace-current-experiment-index-v{CURRENT_VERSION + 1}.json" not in goal["evidence_sha256"]
    assert "rebuild_tool" in goal["evidence_paths"]
    assert "rebuild_tool_test" in goal["evidence_paths"]
    assert "experiment_execution_gate_source" in goal["evidence_paths"]
    assert "experiment_execution_gate_test" in goal["evidence_paths"]

    for key, path in goal["evidence_paths"].items():
        expected = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
        assert goal["evidence_sha256"][key] == expected

    assert set(index["items"]) - set(index["sha256"]) == {
        "current_state",
        "goal_audit_validation",
        "current_experiment_audit",
    }
    assert validation["index_sha256"] == hashlib.sha256(plan.index_bytes).hexdigest()
    assert validation["status"] == "passed_local_offline"
    assert index["provenance"]["offline"] is True
    assert index["provenance"]["external_requests"] == 0
    assert index["provenance"]["source_index"]["path"] == CURRENT.relative_to(ROOT).as_posix()
    assert index["provenance"]["source_index"]["sha256"] == hashlib.sha256(CURRENT.read_bytes()).hexdigest()
    assert len(index["provenance"]["validation_commands"]) == 4
    assert f"pace-current-experiment-index-v{CURRENT_VERSION + 1}.json" not in json.dumps(index["provenance"])
    assert index["provenance"]["experiment_inputs"]["manifest"]["path"] == index["items"]["manifest"]
    assert index["provenance"]["experiment_inputs"]["regression"]["sha256"] == hashlib.sha256(
        (ROOT / index["items"]["regression"]).read_bytes()
    ).hexdigest()
    assert "production_ready=false." in " ".join(index["constraints"])
    assert index["review_status"]["completed"] == 0


def test_rebuild_plan_binds_experiment_protocol_contract() -> None:
    plan = build_plan(
        CURRENT,
        goal_version=CURRENT_VERSION + 1,
        index_version=CURRENT_VERSION + 1,
        audit_version=CURRENT_VERSION - 9,
        root=ROOT,
        experiment_protocol_path=ROOT / "docs/archive/2026-12-02/pace-experiment-protocol-contract-v1.json",
    )
    index = json.loads(plan.index_bytes)
    assert index["items"]["experiment_protocol"] == "docs/archive/2026-12-02/pace-experiment-protocol-contract-v1.json"
    assert index["provenance"]["experiment_protocol"]["audit"]["status"] == "passed_local_offline"


def test_rebuild_plan_includes_execution_gate_in_validation_policy() -> None:
    plan = build_plan(
        CURRENT,
        goal_version=CURRENT_VERSION + 1,
        index_version=CURRENT_VERSION + 1,
        audit_version=CURRENT_VERSION - 9,
        root=ROOT,
    )
    index = json.loads(plan.index_bytes)
    assert "experiment_execution_gate.py" in json.dumps(index["provenance"]["validation_commands"])


def test_rebuild_plan_binds_holdout_candidate_preflight() -> None:
    plan = build_plan(
        CURRENT,
        goal_version=CURRENT_VERSION + 1,
        index_version=CURRENT_VERSION + 1,
        audit_version=CURRENT_VERSION - 9,
        root=ROOT,
        holdout_preflight_path=ROOT / "docs/archive/2026-12-02/pace-independent-holdout-preflight-sample-v1.json",
    )
    index = json.loads(plan.index_bytes)
    goal = json.loads(plan.goal_bytes)
    item_path = "docs/archive/2026-12-02/pace-independent-holdout-preflight-sample-v1.json"
    item_hash = hashlib.sha256((ROOT / item_path).read_bytes()).hexdigest()
    assert index["items"]["holdout_registration_preflight"] == item_path
    assert index["provenance"]["experiment_inputs"]["holdout_registration_preflight"] == {
        "path": item_path,
        "sha256": item_hash,
    }
    assert goal["evidence_paths"]["holdout_registration_preflight"] == item_path
    assert goal["evidence_sha256"]["holdout_registration_preflight"] == item_hash


def test_rebuild_plan_binds_execution_gate() -> None:
    plan = build_plan(
        CURRENT,
        goal_version=CURRENT_VERSION + 1,
        index_version=CURRENT_VERSION + 1,
        audit_version=CURRENT_VERSION - 9,
        root=ROOT,
        experiment_protocol_path=ROOT / "docs/archive/2026-12-02/pace-experiment-protocol-contract-v1.json",
        execution_gate_path=ROOT / "docs/archive/2026-12-02/pace-experiment-execution-gate-independent-semantic-holdout-v1.json",
    )
    index = json.loads(plan.index_bytes)
    gate = "docs/archive/2026-12-02/pace-experiment-execution-gate-independent-semantic-holdout-v1.json"
    assert index["items"]["experiment_execution_gate"] == gate
    assert index["provenance"]["experiment_execution_gate"]["sha256"] == hashlib.sha256((ROOT / gate).read_bytes()).hexdigest()


def test_rebuild_plan_binds_protocol_mutation_audit() -> None:
    plan = build_plan(
        CURRENT,
        goal_version=CURRENT_VERSION + 1,
        index_version=CURRENT_VERSION + 1,
        audit_version=CURRENT_VERSION - 9,
        root=ROOT,
        experiment_protocol_path=ROOT / "docs/archive/2026-12-02/pace-experiment-protocol-contract-v1.json",
        protocol_mutation_audit_path=ROOT / "docs/archive/2026-12-02/pace-experiment-protocol-mutation-audit-v1.json",
    )
    index = json.loads(plan.index_bytes)
    path = "docs/archive/2026-12-02/pace-experiment-protocol-mutation-audit-v1.json"
    assert index["items"]["experiment_protocol_mutation_audit"] == path
    assert index["provenance"]["experiment_protocol_mutation_audit"]["sha256"] == hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def test_rebuild_plan_binds_readiness_summary() -> None:
    plan = build_plan(
        CURRENT,
        goal_version=CURRENT_VERSION + 1,
        index_version=CURRENT_VERSION + 1,
        audit_version=CURRENT_VERSION - 9,
        root=ROOT,
        readiness_summary_path=ROOT / "docs/archive/2026-12-02/pace-experiment-readiness-summary-v1.json",
    )
    index = json.loads(plan.index_bytes)
    path = "docs/archive/2026-12-02/pace-experiment-readiness-summary-v1.json"
    assert index["items"]["experiment_readiness_summary"] == path
    assert index["provenance"]["experiment_readiness_summary"]["sha256"] == hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def test_rebuild_plan_binds_partial_metric_frontier() -> None:
    plan = build_plan(
        CURRENT,
        goal_version=CURRENT_VERSION + 1,
        index_version=CURRENT_VERSION + 1,
        audit_version=CURRENT_VERSION - 9,
        root=ROOT,
        partial_metric_frontier_path=ROOT / "docs/archive/2026-12-02/pace-partial-metric-frontier-v1.json",
    )
    index = json.loads(plan.index_bytes)
    path = "docs/archive/2026-12-02/pace-partial-metric-frontier-v1.json"
    assert index["items"]["partial_metric_frontier"] == path
    assert index["provenance"]["partial_metric_frontier"]["sha256"] == hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def test_rebuild_plan_binds_experiment_frontier_registry() -> None:
    plan = build_plan(
        CURRENT,
        goal_version=CURRENT_VERSION + 1,
        index_version=CURRENT_VERSION + 1,
        audit_version=CURRENT_VERSION - 9,
        root=ROOT,
        experiment_frontier_registry_path=ROOT / "docs/archive/2026-12-03/pace-experiment-frontier-registry-v1.json",
    )
    index = json.loads(plan.index_bytes)
    goal = json.loads(plan.goal_bytes)
    path = "docs/archive/2026-12-03/pace-experiment-frontier-registry-v1.json"
    digest = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
    assert index["items"]["experiment_frontier_registry"] == path
    assert index["provenance"]["experiment_frontier_registry"] == {"path": path, "sha256": digest}
    assert goal["evidence_paths"]["experiment_frontier_registry"] == path
    assert goal["evidence_sha256"]["experiment_frontier_registry"] == digest


def test_rebuild_plan_is_read_only_and_updates_only_current_state_references() -> None:
    before = (ROOT / "docs/archive/2026-12-02/pace-current-experiment-state.md").read_bytes()
    plan = build_plan(
        CURRENT,
        goal_version=CURRENT_VERSION + 1,
        index_version=CURRENT_VERSION + 1,
        audit_version=CURRENT_VERSION - 9,
        root=ROOT,
    )
    after = (ROOT / "docs/archive/2026-12-02/pace-current-experiment-state.md").read_bytes()
    assert before == after
    assert f"pace-current-experiment-index-v{CURRENT_VERSION + 1}.json" in plan.state_text
    assert f"pace-current-experiment-index-v{CURRENT_VERSION + 1}-validation.json" in plan.state_text
    assert f"pace-current-experiment-audit-v{CURRENT_VERSION - 9}.json" in plan.state_text
    assert f"pace-goal-audit-v{CURRENT_VERSION + 1}.json" in plan.state_text


def test_supplement_rebind_pins_current_files_and_writes_validation(tmp_path: Path) -> None:
    import hashlib

    tracked = tmp_path / "tracked.py"
    tracked.write_text("before = True\n", encoding="utf-8")
    added = tmp_path / "added.py"
    added.write_text("after = True\n", encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}\n", encoding="utf-8")
    source = tmp_path / "supplement-v1.json"
    source.write_text(
        json.dumps(
            {
                "artifact": "pace-eval05-safety-contract-supplement",
                "status": "recorded_local_offline",
                "manifest_path": "manifest.json",
                "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
                "files_sha256": {
                    "tracked.py": hashlib.sha256(tracked.read_bytes()).hexdigest()
                },
                "artifact_revision": "v1",
            }
        ),
        encoding="utf-8",
    )
    tracked.write_text("before = False\n", encoding="utf-8")
    output = tmp_path / "supplement-v2.json"

    result = rebind_supplement(
        source,
        tmp_path / "supplement-v2.json",
        manifest_path=manifest,
        extra_paths=("added.py",),
        root=tmp_path,
    )

    output = tmp_path / "supplement-v2.json"
    payload = json.loads(output.read_text(encoding="utf-8"))
    validation = json.loads(Path(result["validation_path"]).read_text(encoding="utf-8"))
    assert result["status"] == "passed_local_offline"
    assert payload["artifact_revision"] == "v2"
    assert payload["files_sha256"]["tracked.py"] == hashlib.sha256(tracked.read_bytes()).hexdigest()
    assert payload["files_sha256"]["added.py"] == hashlib.sha256(added.read_bytes()).hexdigest()
    assert validation["supplement_sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()
    assert validation["checked_files"] == 2


def test_rebuild_plan_is_network_free(monkeypatch) -> None:
    import socket

    def reject_socket(*args, **kwargs):
        raise AssertionError(f"network access attempted: {args!r} {kwargs!r}")

    monkeypatch.setattr(socket, "socket", reject_socket)
    plan = build_plan(
        CURRENT,
        goal_version=CURRENT_VERSION + 1,
        index_version=CURRENT_VERSION + 1,
        audit_version=CURRENT_VERSION - 9,
        root=ROOT,
    )
    assert plan.index_path.name == f"pace-current-experiment-index-v{CURRENT_VERSION + 1}.json"
    assert plan.state_text


def test_validation_run_records_success_and_output_hashes(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "uv-cache"))
    output = tmp_path / "validation-run.json"
    result = run_validation_commands(
        root=ROOT,
        output_path=output,
        commands=("uv run python -m compileall -q eval/src/benchmark/pace_research/current_experiment_audit.py",),
    )
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "passed_local_offline"
    assert payload["external_requests"] == 0
    assert payload["completed_count"] == 1
    assert payload["commands"][0]["returncode"] == 0
    assert len(payload["commands"][0]["stdout_sha256"]) == 64
    assert len(payload["commands"][0]["stderr_sha256"]) == 64


def test_validation_run_rejects_network_or_shell_commands(tmp_path: Path) -> None:
    import pytest

    with pytest.raises(ValueError, match="approved local command"):
        run_validation_commands(
            root=ROOT,
            output_path=tmp_path / "blocked.json",
            commands=("curl https://example.invalid/check",),
        )
    with pytest.raises(ValueError, match="approved local command"):
        run_validation_commands(
            root=ROOT,
            output_path=tmp_path / "blocked-shell.json",
            commands=("uv run pytest -q tests/example.py; echo escaped",),
        )
    with pytest.raises(ValueError, match="control characters"):
        run_validation_commands(
            root=ROOT,
            output_path=tmp_path / "blocked-newline.json",
            commands=("uv run pytest -q tests/example.py\necho escaped",),
        )

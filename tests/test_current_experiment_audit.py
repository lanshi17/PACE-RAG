from __future__ import annotations

import json
import hashlib
import re
from pathlib import Path

from benchmark.pace_research.current_experiment_audit import audit, _binding_consistency


ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "docs/archive/2026-12-02/pace-current-experiment-state.md"
INDEX_VERSION = re.search(
    r"pace-current-experiment-index-v(\d+)\.json", STATE.read_text(encoding="utf-8")
)
assert INDEX_VERSION is not None
INDEX = ROOT / f"docs/archive/2026-12-02/pace-current-experiment-index-v{INDEX_VERSION.group(1)}.json"
INDEX_VALIDATION = INDEX.with_name(f"{INDEX.stem}-validation.json")


def test_current_index_audit_passes_without_external_requests() -> None:
    result = audit(INDEX, repo=ROOT)
    assert result["status"] == "passed_local_offline"
    assert result["external_requests"] == 0
    assert result["missing"] == []
    assert result["drift"] == []
    assert result["checks"]["validation_ok"] is True
    assert result["checks"]["review_gate_ok"] is True


def test_current_index_audit_detects_hash_drift(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    target = tmp_path / "artifact.txt"
    target.write_text("changed", encoding="utf-8")
    index["items"] = {"artifact": "artifact.txt"}
    index["sha256"] = {"artifact": "0" * 64}
    path = tmp_path / "index.json"
    path.write_text(json.dumps(index), encoding="utf-8")
    result = audit(path, repo=tmp_path)
    assert result["status"] == "failed_local_offline"
    assert result["drift"][0]["key"] == "artifact"


def test_current_index_audit_accepts_absolute_state_path_inside_repo() -> None:
    result = audit(INDEX, state_path=STATE, repo=ROOT)
    assert result["status"] == "passed_local_offline"
    assert result["state"]["present"] is True
    assert result["state"]["references_index"] is True
    assert result["checks"]["goal_audit_evidence_ok"] is True
    assert result["checks"]["provenance_ok"] is True


def test_current_index_audit_rejects_provenance_source_hash_drift(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    index["provenance"]["experiment_inputs"] = {
        "manifest": {
            "path": index["items"]["manifest"],
            "sha256": hashlib.sha256((ROOT / index["items"]["manifest"]).read_bytes()).hexdigest(),
        }
    }
    index["provenance"]["source_index"]["sha256"] = "0" * 64
    payload = tmp_path / "index.json"
    payload.write_text(json.dumps(index), encoding="utf-8")
    result = audit(payload, repo=ROOT)
    assert result["checks"]["provenance_ok"] is False
    assert result["provenance"]["drift"][0]["key"] == "provenance.source_index"


def test_current_index_audit_rejects_provenance_cycle(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    index["provenance"]["experiment_inputs"] = {
        "manifest": {
            "path": index["items"]["manifest"],
            "sha256": hashlib.sha256((ROOT / index["items"]["manifest"]).read_bytes()).hexdigest(),
        }
    }
    index["provenance"]["source_index"]["path"] = "index.json"
    payload = tmp_path / "index.json"
    payload.write_text(json.dumps(index), encoding="utf-8")
    result = audit(payload, repo=ROOT)
    assert result["checks"]["provenance_ok"] is False
    assert "provenance_recurses_current_index" in result["provenance"]["errors"]


def test_current_index_audit_rejects_non_local_provenance_command(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    index["provenance"]["validation_commands"] = ["curl https://example.invalid/check"]
    payload = tmp_path / "index.json"
    payload.write_text(json.dumps(index), encoding="utf-8")
    result = audit(payload, repo=ROOT)
    assert result["checks"]["provenance_ok"] is False
    assert "provenance_validation_command_not_local" in result["provenance"]["errors"]
    assert "provenance_validation_command_may_access_network" in result["provenance"]["errors"]


def test_current_index_audit_rejects_semantically_wrong_holdout_preflight(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    protocol_path = index["items"]["experiment_protocol"]
    protocol_hash = hashlib.sha256((ROOT / protocol_path).read_bytes()).hexdigest()
    index["items"]["holdout_registration_preflight"] = protocol_path
    index["sha256"]["holdout_registration_preflight"] = protocol_hash
    index["provenance"]["holdout_registration_preflight"] = {"path": protocol_path, "sha256": protocol_hash}
    payload = tmp_path / "index.json"
    payload.write_text(json.dumps(index), encoding="utf-8")
    result = audit(payload, repo=ROOT)
    assert result["checks"]["provenance_ok"] is False
    assert "provenance_holdout_preflight_artifact_invalid" in result["provenance"]["errors"]


def test_current_index_audit_rejects_semantically_open_execution_gate(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    protocol_path = index["items"]["experiment_protocol"]
    protocol_hash = hashlib.sha256((ROOT / protocol_path).read_bytes()).hexdigest()
    index["items"]["experiment_execution_gate"] = protocol_path
    index["sha256"]["experiment_execution_gate"] = protocol_hash
    index["provenance"]["experiment_execution_gate"] = {"path": protocol_path, "sha256": protocol_hash}
    payload = tmp_path / "index.json"
    payload.write_text(json.dumps(index), encoding="utf-8")
    result = audit(payload, repo=ROOT)
    assert result["checks"]["provenance_ok"] is False
    assert "provenance_execution_gate_artifact_invalid" in result["provenance"]["errors"]


def test_current_index_audit_rejects_missing_lifecycle_binding(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    index["provenance"].pop("experiment_execution_gate", None)
    index["items"].pop("experiment_execution_gate", None)
    index["sha256"].pop("experiment_execution_gate", None)
    payload = tmp_path / "index.json"
    payload.write_text(json.dumps(index), encoding="utf-8")
    result = audit(payload, repo=ROOT)
    assert result["checks"]["provenance_ok"] is False
    assert "provenance_experiment_execution_gate_missing" in result["provenance"]["errors"]
    assert "provenance_experiment_execution_gate_index_item_missing" in result["provenance"]["errors"]


def test_current_index_audit_rejects_execution_gate_target_mismatch(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    gate_path = ROOT / index["items"]["experiment_execution_gate"]
    gate = json.loads(gate_path.read_text(encoding="utf-8"))
    gate["experiment_id"] = "endpoint_reserve"
    replacement = ROOT / "tmp" / "test-execution-gate-target-mismatch.json"
    replacement.parent.mkdir(parents=True, exist_ok=True)
    replacement.write_text(json.dumps(gate), encoding="utf-8")
    try:
        relative = replacement.relative_to(ROOT).as_posix()
        digest = hashlib.sha256(replacement.read_bytes()).hexdigest()
        index["items"]["experiment_execution_gate"] = relative
        index["sha256"]["experiment_execution_gate"] = digest
        index["provenance"]["experiment_execution_gate"] = {"path": relative, "sha256": digest}
        index["provenance"]["experiment_inputs"]["experiment_execution_gate"] = {"path": relative, "sha256": digest}
        payload = tmp_path / "index.json"
        payload.write_text(json.dumps(index), encoding="utf-8")
        result = audit(payload, repo=ROOT)
        assert result["checks"]["provenance_ok"] is False
        assert "provenance_execution_gate_target_not_closed" in result["provenance"]["errors"]
    finally:
        replacement.unlink(missing_ok=True)


def test_current_index_audit_rejects_incomplete_protocol_mutation_audit(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    mutation_path = ROOT / index["items"]["experiment_protocol_mutation_audit"] if "experiment_protocol_mutation_audit" in index["items"] else ROOT / "docs/archive/2026-12-02/pace-experiment-protocol-mutation-audit-v1.json"
    mutation = json.loads(mutation_path.read_text(encoding="utf-8"))
    mutation["rejected_count"] = 0
    replacement = ROOT / "tmp" / "test-incomplete-protocol-mutation-audit.json"
    replacement.parent.mkdir(parents=True, exist_ok=True)
    replacement.write_text(json.dumps(mutation), encoding="utf-8")
    try:
        relative = replacement.relative_to(ROOT).as_posix()
        digest = hashlib.sha256(replacement.read_bytes()).hexdigest()
        index["items"]["experiment_protocol_mutation_audit"] = relative
        index["sha256"]["experiment_protocol_mutation_audit"] = digest
        index["provenance"]["experiment_protocol_mutation_audit"] = {"path": relative, "sha256": digest}
        index["provenance"]["experiment_inputs"]["experiment_protocol_mutation_audit"] = {"path": relative, "sha256": digest}
        payload = tmp_path / "index.json"
        payload.write_text(json.dumps(index), encoding="utf-8")
        result = audit(payload, repo=ROOT)
        assert result["checks"]["provenance_ok"] is False
        assert "provenance_protocol_mutation_audit_incomplete" in result["provenance"]["errors"]
    finally:
        replacement.unlink(missing_ok=True)


def test_current_index_audit_rejects_stale_execution_gate_protocol_summary(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    gate_path = ROOT / index["items"]["experiment_execution_gate"]
    gate = json.loads(gate_path.read_text(encoding="utf-8"))
    gate["protocol_audit"]["errors"] = ["fabricated"]
    replacement = ROOT / "tmp" / "test-stale-execution-gate-summary.json"
    replacement.parent.mkdir(parents=True, exist_ok=True)
    replacement.write_text(json.dumps(gate), encoding="utf-8")
    try:
        relative = replacement.relative_to(ROOT).as_posix()
        digest = hashlib.sha256(replacement.read_bytes()).hexdigest()
        index["items"]["experiment_execution_gate"] = relative
        index["sha256"]["experiment_execution_gate"] = digest
        index["provenance"]["experiment_execution_gate"] = {"path": relative, "sha256": digest}
        index["provenance"]["experiment_inputs"]["experiment_execution_gate"] = {"path": relative, "sha256": digest}
        payload = tmp_path / "index.json"
        payload.write_text(json.dumps(index), encoding="utf-8")
        result = audit(payload, repo=ROOT)
        assert result["checks"]["provenance_ok"] is False
        assert "provenance_execution_gate_protocol_audit_mismatch" in result["provenance"]["errors"]
    finally:
        replacement.unlink(missing_ok=True)


def test_current_index_audit_rejects_open_readiness_summary(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    summary_path = ROOT / "docs/archive/2026-12-02/pace-experiment-readiness-summary-v1.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["ready_for_execution"] = True
    replacement = ROOT / "tmp" / "test-open-readiness-summary.json"
    replacement.parent.mkdir(parents=True, exist_ok=True)
    replacement.write_text(json.dumps(summary), encoding="utf-8")
    try:
        relative = replacement.relative_to(ROOT).as_posix()
        digest = hashlib.sha256(replacement.read_bytes()).hexdigest()
        index["items"]["experiment_readiness_summary"] = relative
        index["sha256"]["experiment_readiness_summary"] = digest
        index["provenance"]["experiment_readiness_summary"] = {"path": relative, "sha256": digest}
        index["provenance"]["experiment_inputs"]["experiment_readiness_summary"] = {"path": relative, "sha256": digest}
        payload = tmp_path / "index.json"
        payload.write_text(json.dumps(index), encoding="utf-8")
        result = audit(payload, repo=ROOT)
        assert result["checks"]["provenance_ok"] is False
        assert "provenance_readiness_summary_not_fail_closed" in result["provenance"]["errors"]
    finally:
        replacement.unlink(missing_ok=True)


def test_current_index_audit_rejects_readiness_summary_input_mismatch(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    summary_path = ROOT / index["items"]["experiment_readiness_summary"]
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["inputs"]["protocol"]["sha256"] = "0" * 64
    replacement = ROOT / "tmp" / "test-readiness-input-mismatch.json"
    replacement.parent.mkdir(parents=True, exist_ok=True)
    replacement.write_text(json.dumps(summary), encoding="utf-8")
    try:
        relative = replacement.relative_to(ROOT).as_posix()
        digest = hashlib.sha256(replacement.read_bytes()).hexdigest()
        index["items"]["experiment_readiness_summary"] = relative
        index["sha256"]["experiment_readiness_summary"] = digest
        index["provenance"]["experiment_readiness_summary"] = {"path": relative, "sha256": digest}
        index["provenance"]["experiment_inputs"]["experiment_readiness_summary"] = {"path": relative, "sha256": digest}
        payload = tmp_path / "index.json"
        payload.write_text(json.dumps(index), encoding="utf-8")
        result = audit(payload, repo=ROOT)
        assert result["checks"]["provenance_ok"] is False
        assert "provenance_readiness_summary_input_mismatch:protocol" in result["provenance"]["errors"]
    finally:
        replacement.unlink(missing_ok=True)

def test_current_index_audit_rejects_malformed_validation_run(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    run_path = tmp_path / "run.json"
    run_path.write_text(
        json.dumps(
            {
                "status": "passed_local_offline",
                "external_requests": 0,
                "command_count": 1,
                "completed_count": 1,
                "commands": [
                    {
                        "command": "uv run pytest -q tests/example.py",
                        "returncode": 0,
                        "stdout_sha256": "bad",
                        "stderr_sha256": "0" * 64,
                        "duration_seconds": -1,
                    }
                ],
                "policy": "Only approved local uv run commands are executed; no network/model client is invoked.",
            }
        ),
        encoding="utf-8",
    )
    index["provenance"]["validation_run"] = {
        "path": "run.json",
        "sha256": hashlib.sha256(run_path.read_bytes()).hexdigest(),
    }
    payload = tmp_path / "index.json"
    payload.write_text(json.dumps(index), encoding="utf-8")
    result = audit(payload, repo=tmp_path)
    assert result["checks"]["provenance_ok"] is False
    assert "provenance_validation_run_command_failed" in result["provenance"]["errors"]


def test_current_index_audit_rejects_goal_evidence_drift(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    goal = json.loads((ROOT / index["items"]["goal_audit"]).read_text(encoding="utf-8"))
    target = tmp_path / "evidence.txt"
    target.write_text("changed", encoding="utf-8")
    goal["evidence_paths"] = {"fixture": "evidence.txt"}
    goal["evidence_sha256"] = {"fixture": "0" * 64}
    goal_path = tmp_path / "goal.json"
    goal_path.write_text(json.dumps(goal), encoding="utf-8")
    index["items"]["goal_audit"] = "goal.json"
    index["sha256"]["goal_audit"] = __import__("hashlib").sha256(goal_path.read_bytes()).hexdigest()
    index["items"]["current_state"] = "state.md"
    (tmp_path / "state.md").write_text("pace-current-experiment-index-v1.json pace-goal-audit-v1.json", encoding="utf-8")
    index["items"]["goal_audit_validation"] = "validation.json"
    index["items"]["current_experiment_audit"] = "audit.json"
    index["sha256"] = {"goal_audit": index["sha256"]["goal_audit"]}
    payload = tmp_path / "index.json"
    payload.write_text(json.dumps(index), encoding="utf-8")
    result = audit(payload, repo=tmp_path)
    assert result["status"] == "failed_local_offline"
    assert result["checks"]["goal_audit_evidence_ok"] is False
    assert result["goal_audit_evidence"]["drift"][0]["key"] == "fixture"


def test_current_index_audit_rejects_goal_audit_cycle(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    goal = json.loads((ROOT / index["items"]["goal_audit"]).read_text(encoding="utf-8"))
    goal["evidence_paths"] = {"index": "index.json"}
    goal["evidence_sha256"] = {"index": "0" * 64}
    goal_path = tmp_path / "goal.json"
    goal_path.write_text(json.dumps(goal), encoding="utf-8")
    index["items"]["goal_audit"] = "goal.json"
    index["sha256"] = {"goal_audit": __import__("hashlib").sha256(goal_path.read_bytes()).hexdigest()}
    index["items"]["current_state"] = "state.md"
    (tmp_path / "state.md").write_text("pace-current-experiment-index-v1.json pace-goal-audit-v1.json", encoding="utf-8")
    index["items"]["goal_audit_validation"] = "validation.json"
    index["items"]["current_experiment_audit"] = "audit.json"
    payload = tmp_path / "index.json"
    payload.write_text(json.dumps(index), encoding="utf-8")
    result = audit(payload, repo=tmp_path)
    assert result["checks"]["goal_audit_evidence_ok"] is False
    assert "goal_audit_recurses_current_index" in result["goal_audit_evidence"]["errors"]


def test_current_index_audit_rejects_completed_review_gate(tmp_path: Path) -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    index["items"] = {}
    index["sha256"] = {}
    index["review_status"]["completed"] = 1
    index["review_status"]["semantic_promotion_gate"] = "open"
    path = tmp_path / "index.json"
    path.write_text(json.dumps(index), encoding="utf-8")
    result = audit(path, repo=tmp_path)
    assert result["status"] == "failed_local_offline"
    assert result["checks"]["review_gate_ok"] is False


def test_binding_consistency_rejects_silently_unhashed_item() -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    validation = json.loads(
        INDEX_VALIDATION.read_text(encoding="utf-8")
    )
    index["sha256"].pop("regression")
    validation["hash_bound_items"] = len(index["sha256"])
    validation["unbound_items"].append("regression")
    assert "unbound_index_items_do_not_match_policy" in _binding_consistency(index, validation)


def test_binding_consistency_requires_review_counts_to_match() -> None:
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    validation = json.loads(
        INDEX_VALIDATION.read_text(encoding="utf-8")
    )
    validation["completed_reviews"] = 1
    assert "validation_completed_reviews_mismatch" in _binding_consistency(index, validation)

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from benchmark.pace_research.rebind_preflight_inputs import RebindError, rebind_inputs, validate_rebound_manifest


def test_rebind_updates_present_files_and_preserves_missing_lineage(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    present = root / "current.py"
    present.write_text("current", encoding="utf-8")
    source = tmp_path / "r4.json"
    source.write_text(
        json.dumps(
            {
                "task_id": "R4",
                "frozen_inputs": {
                    "current.py": hashlib.sha256(b"old").hexdigest(),
                    "missing.bin": "a" * 64,
                },
                "immutable_runtime_sha256": {"current.py": "b" * 64},
                "rebind_revision": 1,
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "r5.json"
    result = rebind_inputs(source, output, task_id="R5", root=root)
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "written"
    assert payload["task_id"] == "R5"
    assert payload["frozen_inputs"]["current.py"] == hashlib.sha256(b"current").hexdigest()
    assert payload["frozen_inputs"]["missing.bin"] == "a" * 64
    assert payload["immutable_runtime_sha256"]["current.py"] == hashlib.sha256(b"current").hexdigest()
    assert payload["supersedes"]["task_id"] == "R4"
    assert payload["supersedes"]["rebind_revision"] == 1
    assert payload["rebind_revision"] == 2
    assert source.read_text(encoding="utf-8") != output.read_text(encoding="utf-8")
    validation = validate_rebound_manifest(output, source, root=root)
    assert validation["ok"] is True
    assert validation["status"] == "verified_with_unavailable_sources"
    assert "missing.bin" in validation["unavailable_sources"]


def test_rebind_refuses_overwrite(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"frozen_inputs": {}, "immutable_runtime_sha256": {}}), encoding="utf-8")
    output = tmp_path / "output.json"
    output.write_text("existing", encoding="utf-8")
    with pytest.raises(RebindError, match="refusing overwrite"):
        rebind_inputs(source, output, task_id="R2", root=tmp_path)


def test_real_r4_rebind_is_a_new_manifest_with_immutable_lineage(tmp_path: Path) -> None:
    source = Path("docs/archive/2026-11-07/pace-eval05-preflight-r4-inputs.json")
    output = tmp_path / "r5-candidate.json"
    result = rebind_inputs(
        source,
        output,
        task_id="PACE-EVAL-05-PREFLIGHT-R5-CANDIDATE",
    )
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "written"
    assert len(payload["frozen_inputs"]) == 2034
    assert len(payload["immutable_runtime_sha256"]) == 54
    assert payload["supersedes"]["task_id"] == "PACE-EVAL-05-PREFLIGHT-R4"
    assert payload["supersedes"]["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert payload["rebound_files"]
    assert source.read_bytes() != output.read_bytes()
    validation = validate_rebound_manifest(output, source)
    assert validation["ok"] is True
    assert validation["status"] == "verified_with_unavailable_sources"


def test_explicit_drop_unavailable_creates_current_source_candidate(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    present = root / "current.py"
    present.write_text("current", encoding="utf-8")
    source = tmp_path / "r4.json"
    source.write_text(json.dumps({
        "task_id": "R4",
        "frozen_inputs": {"current.py": "0" * 64, "gone.pyc": "1" * 64},
        "immutable_runtime_sha256": {"gone.pyc": "2" * 64},
        "rebind_revision": 1,
    }), encoding="utf-8")
    output = tmp_path / "r5.json"
    result = rebind_inputs(source, output, task_id="R5-CURRENT", root=root, drop_unavailable=True)
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert result["drop_unavailable"] is True
    assert payload["frozen_inputs"] == {"current.py": hashlib.sha256(b"current").hexdigest()}
    assert payload["immutable_runtime_sha256"] == {}
    assert {(x["map"], x["path"]) for x in payload["removed_unavailable_inputs"]} == {
        ("frozen_inputs", "gone.pyc"), ("immutable_runtime_sha256", "gone.pyc")
    }
    validation = validate_rebound_manifest(output, source, root=root)
    assert validation["ok"] is True
    assert validation["removed_unavailable_inputs"] == payload["removed_unavailable_inputs"]


@pytest.mark.parametrize("mutation", ["omitted", "added", "removed_hash", "revision", "rebound"])
def test_validator_rejects_incomplete_or_forged_lineage(tmp_path: Path, mutation: str) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "present").write_text("new", encoding="utf-8")
    source = tmp_path / "source.json"
    source.write_text(json.dumps({
        "task_id": "R4", "rebind_revision": 1,
        "frozen_inputs": {"present": "0" * 64, "missing": "1" * 64},
        "immutable_runtime_sha256": {},
    }), encoding="utf-8")
    output = tmp_path / "candidate.json"
    rebind_inputs(source, output, task_id="R5", root=root, drop_unavailable=True)
    data = json.loads(output.read_text(encoding="utf-8"))
    if mutation == "omitted":
        data["frozen_inputs"].pop("present")
        data["frozen_input_count"] -= 1
        data["rebound_files"] = []
    elif mutation == "added":
        data["frozen_inputs"]["invented"] = "2" * 64
        data["frozen_input_count"] += 1
    elif mutation == "removed_hash":
        data["removed_unavailable_inputs"][0]["sha256"] = "2" * 64
    elif mutation == "revision":
        data["rebind_revision"] = 9
    else:
        data["rebound_files"] = []
    output.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(RebindError):
        validate_rebound_manifest(output, source, root=root)


def test_rebound_validator_rejects_current_hash_tampering(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    current = root / "current.py"
    current.write_text("current", encoding="utf-8")
    source = tmp_path / "source.json"
    source.write_text(
        json.dumps({"task_id": "R4", "frozen_inputs": {"current.py": "0" * 64}, "immutable_runtime_sha256": {}}),
        encoding="utf-8",
    )
    output = tmp_path / "r5.json"
    rebind_inputs(source, output, task_id="R5", root=root)
    payload = json.loads(output.read_text(encoding="utf-8"))
    payload["frozen_inputs"]["current.py"] = "1" * 64
    output.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(RebindError, match="current files do not match"):
        validate_rebound_manifest(output, source, root=root)


@pytest.mark.parametrize("mutation", ["count", "revision", "unknown_rebound"])
def test_rebound_validator_rejects_structural_tampering(tmp_path: Path, mutation: str) -> None:
    root = tmp_path / "root"
    root.mkdir()
    current = root / "current.py"
    current.write_text("current", encoding="utf-8")
    source = tmp_path / "source.json"
    source.write_text(
        json.dumps({"task_id": "R4", "frozen_inputs": {"current.py": "0" * 64}, "immutable_runtime_sha256": {}}),
        encoding="utf-8",
    )
    output = tmp_path / "r5.json"
    rebind_inputs(source, output, task_id="R5", root=root)
    payload = json.loads(output.read_text(encoding="utf-8"))
    if mutation == "count":
        payload["frozen_input_count"] += 1
    elif mutation == "revision":
        payload["rebind_revision"] = 0
    else:
        payload["rebound_files"].append("unknown.py")
    output.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(RebindError):
        validate_rebound_manifest(output, source, root=root)


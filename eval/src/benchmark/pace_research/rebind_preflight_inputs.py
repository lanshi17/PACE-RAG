"""Create a new offline preflight input binding without rewriting history.

This helper is deliberately separate from ``eval05_preflight``: a historical
R3/R4 input manifest is immutable evidence. A rebind copies it, updates only
files that are currently present under the repository root, records the
superseded manifest hash, and refuses to overwrite an existing output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

REPO = Path(__file__).resolve().parents[4]


class RebindError(RuntimeError):
    """The rebind request is malformed or would destroy evidence."""


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolve(root: Path, value: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute():
        return candidate
    literal = root / candidate
    if literal.is_file():
        return literal
    text = candidate.as_posix()
    if text.startswith("docs/"):
        archived = root / "docs" / "archive" / candidate.relative_to("docs")
        if archived.is_file():
            return archived
    if text.startswith("benchmark/"):
        migrated = root / "eval" / "src" / candidate
        if migrated.is_file():
            return migrated
    if text.startswith("prenatal_rag/"):
        migrated = root / "src" / candidate
        if migrated.is_file():
            return migrated
    return literal


def _relative_or_absolute(root: Path, path: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)


def rebind_inputs(
    source: Path,
    output: Path,
    *,
    task_id: str,
    root: Path = REPO,
    reason: str = "offline current-source rebind; historical manifest remains unchanged",
    drop_unavailable: bool = False,
) -> dict[str, Any]:
    """Write a new manifest with current hashes for files that exist now.

    Missing paths are retained by default so a rebind cannot silently make a
    historical input disappear.  ``drop_unavailable`` is an explicit escape
    hatch for a *new* candidate manifest: every removed path and its old hash
    is recorded, and the validator later requires that it is still absent.
    """
    source = Path(source)
    output = Path(output)
    if not source.is_file():
        raise RebindError(f"source manifest does not exist: {source}")
    if output.exists():
        raise RebindError(f"output already exists; refusing overwrite: {output}")
    if not isinstance(task_id, str) or not task_id.strip():
        raise RebindError("task_id must be non-empty text")
    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, Mapping):
        raise RebindError("source manifest must be a JSON object")
    frozen = payload.get("frozen_inputs")
    runtime = payload.get("immutable_runtime_sha256")
    if not isinstance(frozen, Mapping) or not isinstance(runtime, Mapping):
        raise RebindError("source manifest lacks frozen_inputs or immutable_runtime_sha256")

    result = dict(payload)
    updated_frozen: dict[str, str] = dict(frozen)
    updated_runtime: dict[str, str] = dict(runtime)
    rebound: list[str] = []
    removed_unavailable: list[dict[str, str]] = []
    for map_name, mapping in (("frozen_inputs", updated_frozen), ("immutable_runtime_sha256", updated_runtime)):
        for raw_path in list(mapping):
            path = _resolve(root, str(raw_path))
            if drop_unavailable and not path.is_file():
                removed_unavailable.append({
                    "map": map_name,
                    "path": str(raw_path),
                    "sha256": str(mapping.pop(raw_path)),
                })
                continue
            if path.is_file():
                digest = _sha(path)
                relocated = path.resolve() != (root / str(raw_path)).resolve()
                changed = mapping[raw_path] != digest
                if changed:
                    mapping[raw_path] = digest
                if changed or relocated:
                    rebound.append(str(raw_path))

    source_sha = _sha(source)
    previous_revision = payload.get("rebind_revision", 0)
    if type(previous_revision) is not int or previous_revision < 0:
        raise RebindError("source rebind_revision must be a non-negative integer")
    result.update(
        {
            "task_id": task_id,
            "frozen_inputs": updated_frozen,
            "immutable_runtime_sha256": updated_runtime,
            "frozen_input_count": len(updated_frozen),
            "immutable_runtime_count": len(updated_runtime),
            "created_for": reason,
            "rebind_revision": previous_revision + 1,
            "supersedes": {
                "path": _relative_or_absolute(root, source),
                "sha256": source_sha,
                "task_id": payload.get("task_id"),
                "rebind_revision": previous_revision,
                "reason": reason,
            },
            "rebound_files": sorted(set(rebound)),
            "rebind_policy": {
                "drop_unavailable": bool(drop_unavailable),
                "missing_inputs_default": "preserve_and_fail_closed",
            },
            "removed_unavailable_inputs": removed_unavailable,
        }
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "artifact": "pace_preflight_input_rebind",
        "status": "written",
        "source": str(source),
        "output": str(output),
        "source_sha256": source_sha,
        "rebound_files": sorted(set(rebound)),
        "removed_unavailable_inputs": removed_unavailable,
        "drop_unavailable": bool(drop_unavailable),
        "frozen_input_count": len(updated_frozen),
        "immutable_runtime_count": len(updated_runtime),
        "external_requests": 0,
    }


def validate_rebound_manifest(
    manifest: Path,
    source: Path,
    *,
    root: Path = REPO,
    manifest_bytes: bytes | None = None,
) -> dict[str, Any]:
    """Verify lineage and current hashes; optionally validate caller's snapshot."""
    manifest = Path(manifest)
    source = Path(source)
    if not manifest.is_file() or not source.is_file():
        raise RebindError("manifest and superseded source must both exist")
    raw_manifest = manifest.read_bytes() if manifest_bytes is None else manifest_bytes
    payload = json.loads(raw_manifest)
    if not isinstance(payload, Mapping):
        raise RebindError("rebound manifest must be a JSON object")
    supersedes = payload.get("supersedes")
    if not isinstance(supersedes, Mapping):
        raise RebindError("rebound manifest lacks supersedes metadata")
    source_bytes = source.read_bytes()
    source_sha = hashlib.sha256(source_bytes).hexdigest()
    if supersedes.get("sha256") != source_sha:
        raise RebindError("supersedes sha256 does not match source manifest")
    source_payload = json.loads(source_bytes)
    if not isinstance(source_payload, Mapping):
        raise RebindError("source manifest must be a JSON object")
    if supersedes.get("task_id") != source_payload.get("task_id"):
        raise RebindError("supersedes task_id does not match source manifest")
    frozen = payload.get("frozen_inputs")
    runtime = payload.get("immutable_runtime_sha256")
    if not isinstance(frozen, Mapping) or not isinstance(runtime, Mapping):
        raise RebindError("rebound manifest lacks frozen/runtime maps")
    if payload.get("frozen_input_count") != len(frozen) or payload.get("immutable_runtime_count") != len(runtime):
        raise RebindError("rebound manifest input counts are inconsistent")
    source_revision = source_payload.get("rebind_revision", 0)
    if type(source_revision) is not int or source_revision < 0:
        raise RebindError("source revision is invalid")
    if supersedes.get("rebind_revision") != source_revision:
        raise RebindError("supersedes revision does not match source manifest")
    if type(payload.get("rebind_revision")) is not int or payload["rebind_revision"] != source_revision + 1:
        raise RebindError("rebound manifest revision is invalid")
    problems: list[str] = []
    unavailable: list[str] = []
    checked = 0
    for mapping_name, mapping in (("frozen_inputs", frozen), ("immutable_runtime_sha256", runtime)):
        for raw_path, expected in mapping.items():
            path = _resolve(root, str(raw_path))
            if not path.is_file():
                unavailable.append(str(raw_path))
                continue
            checked += 1
            if _sha(path) != expected:
                problems.append(f"{mapping_name}:{raw_path}")
    rebound = payload.get("rebound_files", [])
    if not isinstance(rebound, list) or any(not isinstance(item, str) for item in rebound):
        raise RebindError("rebound_files must be a string array")
    if len(set(rebound)) != len(rebound):
        raise RebindError("rebound_files contains duplicates")
    known_paths = set(frozen) | set(runtime)
    if any(item not in known_paths for item in rebound):
        raise RebindError("rebound_files contains an unknown path")
    removed = payload.get("removed_unavailable_inputs", [])
    if not isinstance(removed, list):
        raise RebindError("removed_unavailable_inputs must be an array")
    removed_keys: set[tuple[str, str]] = set()
    for item in removed:
        if not isinstance(item, Mapping) or set(item) != {"map", "path", "sha256"}:
            raise RebindError("removed_unavailable_inputs entries must contain map/path/sha256")
        map_name = str(item["map"])
        raw_path = str(item["path"])
        if map_name not in {"frozen_inputs", "immutable_runtime_sha256"}:
            raise RebindError("removed input map is invalid")
        key = (map_name, raw_path)
        if key in removed_keys:
            raise RebindError("removed_unavailable_inputs contains duplicates")
        removed_keys.add(key)
        if raw_path in (frozen if map_name == "frozen_inputs" else runtime):
            raise RebindError("removed input is still present in its manifest map")
        if _resolve(root, raw_path).is_file():
            raise RebindError("removed input is available again: " + raw_path)
    policy = payload.get("rebind_policy", {})
    if not isinstance(policy, Mapping) or type(policy.get("drop_unavailable")) is not bool:
        raise RebindError("rebind_policy.drop_unavailable must be boolean")
    if bool(removed) and not policy["drop_unavailable"]:
        raise RebindError("removed inputs require explicit drop_unavailable policy")
    removed_by_key = {(item["map"], item["path"]): item["sha256"] for item in removed}
    expected_rebound: set[str] = set()
    for map_name, current in (("frozen_inputs", frozen), ("immutable_runtime_sha256", runtime)):
        original = source_payload.get(map_name)
        if not isinstance(original, Mapping):
            raise RebindError("source manifest lacks frozen/runtime maps")
        removed_paths = {path for name, path in removed_keys if name == map_name}
        if set(original) != set(current) | removed_paths:
            raise RebindError(f"{map_name} paths do not match source lineage")
        for raw_path, old_hash in original.items():
            key = (map_name, raw_path)
            if raw_path in removed_paths:
                if removed_by_key[key] != old_hash:
                    raise RebindError(f"removed input hash does not match source: {raw_path}")
            elif current[raw_path] != old_hash:
                if not _resolve(root, str(raw_path)).is_file():
                    raise RebindError(f"unavailable input hash changed: {raw_path}")
                expected_rebound.add(str(raw_path))
            elif (
                _resolve(root, str(raw_path)).is_file()
                and _resolve(root, str(raw_path)).resolve()
                != (root / str(raw_path)).resolve()
            ):
                expected_rebound.add(str(raw_path))
    if set(rebound) != expected_rebound:
        raise RebindError("rebound_files does not match source changes")
    if problems:
        raise RebindError("current files do not match rebound hashes: " + ", ".join(problems[:5]))
    return {
        "artifact": "pace_preflight_input_rebind_validation",
        "status": "verified_with_unavailable_sources" if unavailable else "verified",
        "ok": True,
        "manifest": str(manifest),
        "manifest_sha256": hashlib.sha256(raw_manifest).hexdigest(),
        "source": str(source),
        "source_sha256": source_sha,
        "checked_files": checked,
        "unavailable_sources": sorted(set(unavailable)),
        "rebound_files": list(rebound),
        "removed_unavailable_inputs": removed,
        "external_requests": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--task-id")
    parser.add_argument("--reason", default="offline current-source rebind; historical manifest remains unchanged")
    parser.add_argument(
        "--drop-unavailable",
        action="store_true",
        help="Explicitly remove currently unavailable inputs from the new manifest; each removal is recorded",
    )
    parser.add_argument("--validate-source", type=Path, help="Validate an existing output against its superseded source")
    args = parser.parse_args()
    if args.validate_source:
        print(json.dumps(validate_rebound_manifest(args.source, args.validate_source), ensure_ascii=False, indent=2))
    else:
        if args.output is None or not args.task_id:
            parser.error("output and --task-id are required when creating a rebind")
        print(json.dumps(rebind_inputs(args.source, args.output, task_id=args.task_id, reason=args.reason,
                                       drop_unavailable=args.drop_unavailable), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


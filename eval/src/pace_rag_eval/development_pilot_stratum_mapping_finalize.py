"""Validate project-125 coverage-stratum mapping and supplementary predeclaration annotations."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
EXPORT_DEFAULT = REPO_ROOT / "tmp/pace-r2-stratum-mapping-export-125.json"
RECEIPT_DEFAULT = REPO_ROOT / "tmp/pace-r2-stratum-mapping-project.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-stratum-mapping-result.json"
SCHEMA_VERSION = "pace-dev-pilot-stratum-mapping-result-v1"
BLUEPRINT_PATH = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/task_blueprint.json"
FIELDS = ("family_assignments", "missing_coverage_dimensions", "supplementary_family_specs", "rationale", "uncertainty_reason")


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _lines(value: Any) -> list[str]:
    entries = value if isinstance(value, list) else [value]
    return [line.strip() for entry in entries for line in str(entry).splitlines() if line.strip()]


def _field(annotation: dict[str, Any], name: str) -> list[str]:
    for item in annotation.get("result") or []:
        if item.get("from_name") == name:
            return _lines((item.get("value") or {}).get("text", []))
    return []


def _split(line: str, count: int, field: str) -> list[str]:
    parts = [part.strip() for part in line.split("|", count - 1)]
    if len(parts) != count or any(not part for part in parts):
        raise ValueError(f"{field}: malformed line {line!r}")
    return parts


def finalize_mapping(export_path: Path = EXPORT_DEFAULT, receipt_path: Path = RECEIPT_DEFAULT) -> dict[str, Any]:
    receipt = _read(receipt_path)
    if receipt.get("schema_version") != "pace-dev-pilot-stratum-mapping-review-upload-v1" or receipt.get("project_id") != 125 or receipt.get("tasks") != 5:
        raise ValueError("unexpected stratum mapping receipt")
    mapping = receipt.get("task_id_by_task_layer") or {}
    blueprint = _read(BLUEPRINT_PATH)
    dims_by_task = {str(task["task_id"]): list(task["coverage_dimensions"]) for task in blueprint["tasks"]}
    if set(mapping) != set(dims_by_task) or len(mapping) != 5:
        raise ValueError("stratum mapping receipt layer mismatch")
    rows = _read(export_path)
    if not isinstance(rows, list) or len(rows) != 5:
        raise ValueError("stratum mapping export must contain 5 tasks")
    tasks = {}
    for task in rows:
        data = task.get("data") or {}
        layer = data.get("task_id")
        if layer not in dims_by_task or layer in tasks or int(mapping[layer]) != int(task.get("id") or 0):
            raise ValueError("stratum mapping task/layer binding mismatch")
        anns = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
        if len(anns) != 1:
            raise ValueError(f"{layer}: expected one active annotation")
        ann = anns[0]
        values = {name: _field(ann, name) for name in FIELDS}
        missing = [name for name in FIELDS if not values[name]]
        if missing:
            raise ValueError(f"{layer}: missing fields {missing}")
        allowed = set(dims_by_task[layer])
        assignments = []
        for line in values["family_assignments"]:
            if line in {"无", "N/A"}:
                raise ValueError(f"{layer}: family_assignments cannot be placeholder")
            family_id, task_id, dimension, role, rationale = _split(line, 5, f"{layer}.family_assignments")
            if task_id != layer or dimension not in allowed:
                raise ValueError(f"{layer}: assignment task/dimension mismatch: {line!r}")
            assignments.append({"family_id": family_id, "task_id": task_id, "coverage_dimension": dimension, "role": role, "rationale": rationale})
        missing_dims = []
        seen_dims = set()
        for line in values["missing_coverage_dimensions"]:
            dimension, current_raw, needed_raw, notes = _split(line, 4, f"{layer}.missing_coverage_dimensions")
            if dimension not in allowed or dimension in seen_dims:
                raise ValueError(f"{layer}: unknown or duplicate missing dimension {dimension}")
            try:
                current = int(current_raw)
                needed = int(needed_raw)
            except ValueError as exc:
                raise ValueError(f"{layer}: non-integer family counts for {dimension}") from exc
            if current < 0 or needed < 0:
                raise ValueError(f"{layer}: negative family counts for {dimension}")
            seen_dims.add(dimension)
            missing_dims.append({"coverage_dimension": dimension, "current_family_count": current, "needed_additional_families": needed, "notes": notes})
        if seen_dims != allowed:
            raise ValueError(f"{layer}: missing_coverage_dimensions must cover all task dimensions")
        specs = []
        for line in values["supplementary_family_specs"]:
            if line in {"无", "N/A"}:
                continue
            proposed_id, dimension, evidence_ids, change_axis, status = _split(line, 5, f"{layer}.supplementary_family_specs")
            if dimension not in allowed:
                raise ValueError(f"{layer}: supplementary dimension mismatch: {dimension}")
            specs.append({"proposed_family_id": proposed_id, "coverage_dimension": dimension, "source_evidence_ids": [x.strip() for x in evidence_ids.split(",") if x.strip()], "intended_change_axis": change_axis, "status": status})
        tasks[layer] = {
            "family_assignments": assignments,
            "missing_coverage_dimensions": missing_dims,
            "supplementary_family_specs": specs,
            "rationale": values["rationale"],
            "uncertainty_reason": values["uncertainty_reason"],
            "minutes": _field(ann, "minutes"),
            "annotation_id": ann.get("id"),
            "task_id": int(task.get("id") or 0),
        }
    if set(tasks) != set(dims_by_task):
        raise ValueError("stratum mapping layers incomplete")
    total_assigned = sum(len(row["family_assignments"]) for row in tasks.values())
    total_missing = sum(len(row["missing_coverage_dimensions"]) for row in tasks.values())
    total_specs = sum(len(row["supplementary_family_specs"]) for row in tasks.values())
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_stratum_mapping_and_supplementary_batch_predeclaration",
        "status": "mapping_and_predeclaration_captured_pending_freeze_and_exposure_update",
        "tasks": tasks,
        "family_assignment_count": total_assigned,
        "missing_dimension_count": total_missing,
        "supplementary_spec_count": total_specs,
        "gold_inferred": False,
        "gold_frozen": False,
        "clinical_signoff": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "export_sha256": hashlib.sha256(export_path.read_bytes()).hexdigest(),
            "receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-json", type=Path, default=EXPORT_DEFAULT)
    parser.add_argument("--receipt", type=Path, default=RECEIPT_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    args = parser.parse_args(argv)
    try:
        report = finalize_mapping(args.export_json, args.receipt)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail_closed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "out": str(args.out), "assignments": report["family_assignment_count"], "missing_dimensions": report["missing_dimension_count"], "specs": report["supplementary_spec_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

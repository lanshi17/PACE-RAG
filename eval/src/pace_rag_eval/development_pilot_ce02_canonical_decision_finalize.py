"""Validate the project-127 CE-02 canonical freeze strategy decision."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
EXPORT_DEFAULT = REPO_ROOT / "tmp/pace-r2-ce02-canonical-decision-export-127.json"
RECEIPT_DEFAULT = REPO_ROOT / "tmp/pace-r2-ce02-canonical-decision-project.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-rewrite-ce02-canonical-decision-result.json"
SCHEMA_VERSION = "pace-dev-pilot-ce02-canonical-decision-result-v1"
ALLOWED_DECISIONS = {
    "new_protocol_v8_8_families",
    "keep_v7_7_families_defer_ce02",
    "blocked",
}
PLACEHOLDERS = {"无", "无。", "N/A", "NA", "none", "None", "待定", "TBD"}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _lines(value: Any) -> list[str]:
    entries = value if isinstance(value, list) else [value]
    return [line.strip() for entry in entries for line in str(entry).splitlines() if line.strip()]


def _text(annotation: dict[str, Any], name: str) -> list[str]:
    for item in annotation.get("result") or []:
        if item.get("from_name") == name:
            return _lines((item.get("value") or {}).get("text", []))
    return []


def _choices(annotation: dict[str, Any], name: str) -> list[str]:
    for item in annotation.get("result") or []:
        if item.get("from_name") == name:
            return [str(x) for x in (item.get("value") or {}).get("choices", [])]
    return []


def _is_placeholder(lines: list[str]) -> bool:
    return not lines or all(line in PLACEHOLDERS for line in lines)


def finalize_decision(export_path: Path = EXPORT_DEFAULT, receipt_path: Path = RECEIPT_DEFAULT) -> dict[str, Any]:
    receipt = _read(receipt_path)
    if receipt.get("schema_version") != "pace-dev-pilot-ce02-canonical-decision-upload-v1" or receipt.get("project_id") != 127 or receipt.get("tasks") != 1:
        raise ValueError("unexpected canonical decision receipt")
    mapping = receipt.get("task_id_by_worksheet_code") or {}
    if len(mapping) != 1:
        raise ValueError("canonical decision receipt mapping mismatch")
    rows = _read(export_path)
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError("canonical decision export must contain one task")
    task = rows[0]
    data = task.get("data") or {}
    code = data.get("worksheet_code")
    if code not in mapping or int(mapping[code]) != int(task.get("id") or 0):
        raise ValueError("canonical decision worksheet/task binding mismatch")
    anns = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
    if len(anns) != 1:
        raise ValueError("canonical decision requires exactly one active annotation")
    ann = anns[0]
    decisions = _choices(ann, "canonical_decision")
    if len(decisions) != 1 or decisions[0] not in ALLOWED_DECISIONS:
        raise ValueError("canonical_decision must contain exactly one allowed choice")
    decision = decisions[0]
    selected = _text(ann, "selected_protocol_version")
    rationale = _text(ann, "rationale")
    updates = _text(ann, "required_updates")
    uncertainty = _text(ann, "uncertainty_reason")
    minutes = _text(ann, "minutes")
    if _is_placeholder(selected) or _is_placeholder(rationale) or not uncertainty:
        raise ValueError("canonical decision missing selected_protocol_version/rationale/uncertainty_reason")
    if not updates:
        raise ValueError("canonical decision missing required_updates")
    if decision == "new_protocol_v8_8_families":
        if _is_placeholder(updates):
            raise ValueError("new protocol decision must list required canonical/gate updates")
        status = "decision_new_protocol_requires_canonical_update_and_gates"
    elif decision == "keep_v7_7_families_defer_ce02":
        status = "decision_keep_v7_defer_ce02"
    else:
        status = "decision_blocked"
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_ce02_canonical_freeze_decision_result",
        "status": status,
        "family_id": "R2-DEV-CE-02",
        "project_id": 127,
        "canonical_decision": decision,
        "selected_protocol_version": selected,
        "rationale": rationale,
        "required_updates": updates,
        "uncertainty_reason": uncertainty,
        "minutes": minutes,
        "annotation_id": ann.get("id"),
        "canonical_applied": False,
        "canonical_dev_families_modified": False,
        "canonical_gold_modified": False,
        "gold_inferred": False,
        "gold_frozen": False,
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
        result = finalize_decision(args.export_json, args.receipt)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail_closed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "decision": result["canonical_decision"], "out": str(args.out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

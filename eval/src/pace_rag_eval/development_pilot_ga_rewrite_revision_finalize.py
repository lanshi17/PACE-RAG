"""Validate the project-122 GA-01 revision response (blocked or revised)."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
EXPORT_DEFAULT = REPO_ROOT / "tmp/pace-r2-project-122-export.json"
RECEIPT_DEFAULT = REPO_ROOT / "tmp/pace-r2-ga01-rewrite-revision-project.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-ga01-revision-result.json"
SCHEMA_VERSION = "pace-dev-pilot-ga01-revision-result-v1"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _lines(value: Any) -> list[str]:
    entries = value if isinstance(value, list) else [value]
    return [line.strip() for entry in entries for line in str(entry).splitlines() if line.strip()]


def finalize_revision(export_path: Path = EXPORT_DEFAULT, receipt_path: Path = RECEIPT_DEFAULT) -> dict[str, Any]:
    receipt = _read(receipt_path)
    if receipt.get("schema_version") != "pace-dev-pilot-ga01-rewrite-revision-upload-v1" or receipt.get("project_id") != 122 or receipt.get("tasks") != 1:
        raise ValueError("unexpected GA-01 revision receipt")
    mapping = receipt.get("task_id_by_worksheet_code") or {}
    if mapping != {"rw-ga-01-revision-01": 14391}:
        raise ValueError("unexpected GA-01 revision worksheet mapping")
    rows = _read(export_path)
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError("GA-01 revision export must contain one task")
    task = rows[0]
    if int(task.get("id") or 0) != 14391:
        raise ValueError("GA-01 revision export task id mismatch")
    anns = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
    if len(anns) != 1:
        raise ValueError("GA-01 revision requires one active annotation")
    ann = anns[0]
    values = {item["from_name"]: _lines((item.get("value") or {}).get("text", [])) for item in ann.get("result") or []}
    required_fields = [
        "new_base_question",
        "new_base_conditions",
        "new_condition_question",
        "new_condition_conditions",
        "change_axis",
        "new_invariant_question",
        "new_invariant_conditions",
        "discriminability_basis",
        "uncertainty_reason",
        "minutes",
    ]
    missing = [name for name in required_fields if not values.get(name)]
    if missing:
        raise ValueError(f"GA-01 revision missing fields: {missing}")
    uncertain = " ".join(values["uncertainty_reason"])
    field_values = {name: " ".join(values[name]) for name in required_fields[:-2]}
    blocked_declared = uncertain.lower().startswith("blocked") or "blocked" in uncertain.lower()
    all_blocked_text = all("blocked" in text.lower() for text in field_values.values())
    if blocked_declared and not all_blocked_text:
        raise ValueError("mixed blocked indicator and revised variants in GA-01 revision")
    if blocked_declared:
        status = "blocked_missing_new_evidence"
    else:
        status = "revised_variants_pending_structural_audit"
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_ga01_revision_result",
        "status": status,
        "family_id": "R2-DEV-GA-01",
        "project_id": 122,
        "blocked_declared": blocked_declared,
        "required_new_evidence": values["uncertainty_reason"] if blocked_declared else [],
        "discriminability_basis": values["discriminability_basis"],
        "annotation_id": ann.get("id"),
        "fields": values,
        "gold_inferred": False,
        "gold_frozen": False,
        "clinical_signoff": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "export_sha256": hashlib.sha256(export_path.read_bytes()).hexdigest(),
            "receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-json", type=Path, default=EXPORT_DEFAULT)
    parser.add_argument("--receipt", type=Path, default=RECEIPT_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    args = parser.parse_args()
    try:
        result = finalize_revision(args.export_json, args.receipt)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail_closed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "out": str(args.out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

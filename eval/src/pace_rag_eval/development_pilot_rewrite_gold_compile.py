"""Compile project-123 CE-02 rewrite gold-rubric annotations into draft gold rows.

This is fail-closed: it validates receipt/content binding, all required fields,
evidence applicability keys, and base/invariant required-obligation denominator
equality. It never writes canonical gold or marks sign-off.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

PARSED_DEFAULT = REPO_ROOT / "tmp/pace-r2-family-rewrite-v2-parsed.json"
RECEIPT_DEFAULT = REPO_ROOT / "tmp/pace-r2-ce02-gold-review-project.json"
EXPORT_DEFAULT = REPO_ROOT / "tmp/pace-r2-ce02-gold-review-export-123.json"
OUT_DEFAULT = EVAL_ROOT / "reports/development-pilot-rewrite-ce02-gold-draft.json"
SCHEMA_VERSION = "pace-dev-rewrite-gold-draft-v1"
FAMILY_ID = "R2-DEV-CE-02"
TASK_ID = "CE"
EXPECTED_CODES = {
    "rw-ce-02-base-01": "base",
    "rw-ce-02-condition_change-01": "condition_change",
    "rw-ce-02-invariant_control-01": "invariant_control",
}
VARIANT_INDEX = {"base": 1, "condition_change": 2, "invariant_control": 3}
VARIANT_KEY = {"base": "base", "condition_change": "condition", "invariant_control": "invariant"}
PLACEHOLDERS = {"", "无", "无。", "N/A", "NA", "none", "None", "待定", "TBD", "未知"}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _lines(value: Any) -> list[str]:
    if isinstance(value, list):
        entries = value
    elif value is None:
        entries = []
    else:
        entries = [value]
    return [line.strip() for entry in entries for line in str(entry).splitlines() if line.strip()]


def _field(annotation: dict[str, Any], name: str) -> list[str]:
    for item in annotation.get("result") or []:
        if item.get("from_name") == name:
            value = item.get("value") or {}
            return _lines(value.get("text", []))
    return []


def _parse_applicability(lines: list[str], evidence_ids: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    allowed = {"Applicable", "Inapplicable", "Unknown"}
    for line in lines:
        if "=" not in line:
            raise ValueError("applicability line must be E-ID=Applicable/Inapplicable/Unknown")
        eid, raw = [part.strip() for part in line.split("=", 1)]
        if eid in result or raw not in allowed or eid in PLACEHOLDERS:
            raise ValueError(f"invalid applicability entry: {line!r}")
        result[eid] = raw
    if set(result) != set(evidence_ids):
        raise ValueError(f"applicability evidence keys mismatch: {sorted(result)} != {sorted(evidence_ids)}")
    return dict(sorted(result.items()))


def _parse_obligations(lines: list[str], name: str) -> list[str]:
    if not lines:
        raise ValueError(f"{name}: empty")
    values = []
    for line in lines:
        if line in PLACEHOLDERS:
            raise ValueError(f"{name}: placeholder obligation {line!r}")
        values.append(line)
    return values


def _parse_optional_obligations(lines: list[str]) -> list[str]:
    if not lines or (len(lines) == 1 and lines[0] in PLACEHOLDERS):
        return []
    values = [line for line in lines if line not in PLACEHOLDERS]
    if not values:
        return []
    if len(values) != len(lines):
        raise ValueError("optional obligation list mixes placeholder and real entries")
    return values


def compile_gold(export_path: Path, receipt_path: Path, parsed_path: Path) -> dict[str, Any]:
    parsed = _read(parsed_path)
    if FAMILY_ID not in parsed:
        raise ValueError("missing CE-02 parsed rewrite")
    item = parsed[FAMILY_ID]
    evidence_ids = list(item["candidate_evidence_ids"])
    receipt = _read(receipt_path)
    if receipt.get("schema_version") != "pace-dev-pilot-rewrite-ce02-gold-review-upload-v1" or receipt.get("project_id") != 123 or receipt.get("tasks") != 3:
        raise ValueError("unexpected CE-02 gold review receipt")
    mapping = receipt.get("task_id_by_worksheet_code") or {}
    if set(mapping) != set(EXPECTED_CODES) or len({str(v) for v in mapping.values()}) != 3:
        raise ValueError("CE-02 gold review receipt worksheet mapping mismatch")
    exported = _read(export_path)
    if not isinstance(exported, list) or len(exported) != 3:
        raise ValueError("CE-02 gold review export must contain 3 tasks")
    rows_by_variant: dict[str, dict[str, Any]] = {}
    for task in exported:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if code not in EXPECTED_CODES:
            raise ValueError(f"unknown worksheet code: {code!r}")
        variant = EXPECTED_CODES[code]
        if data.get("family_id") != FAMILY_ID:
            raise ValueError("task family mismatch")
        if data.get("variant_type") != variant:
            raise ValueError("task variant mismatch")
        key = VARIANT_KEY[variant]
        expected_question = item[f"new_{key}_question"]
        expected_conditions = item[f"new_{key}_conditions"]
        if data.get("question") != expected_question:
            raise ValueError(f"{code}: question drift")
        try:
            task_conditions = json.loads(str(data.get("conditions_text") or ""))
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"{code}: conditions_text is not JSON") from exc
        if task_conditions != expected_conditions:
            raise ValueError(f"{code}: condition drift")
        if int(mapping[code]) != int(task.get("id")):
            raise ValueError(f"{code}: receipt task id mismatch")
        annotations = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
        if len(annotations) != 1:
            raise ValueError(f"{code}: expected exactly one active annotation")
        annotation = annotations[0]
        applicability = _parse_applicability(_field(annotation, "applicability"), evidence_ids)
        required = _parse_obligations(_field(annotation, "required_obligations"), "required_obligations")
        forbidden = _parse_optional_obligations(_field(annotation, "forbidden_assertions"))
        conditional = _parse_optional_obligations(_field(annotation, "conditional_change_obligations"))
        invariant = _parse_optional_obligations(_field(annotation, "invariant_obligations"))
        decision_basis = _field(annotation, "decision_basis")
        uncertainty = _field(annotation, "uncertainty_reason")
        minutes = _field(annotation, "minutes")
        if not decision_basis:
            raise ValueError(f"{code}: empty decision_basis")
        if not uncertainty:
            raise ValueError(f"{code}: empty uncertainty_reason")
        if variant == "base":
            if conditional or invariant:
                raise ValueError("base must not carry conditional/invariant-only obligations")
        elif variant == "condition_change":
            if not conditional or invariant:
                raise ValueError("condition_change must carry conditional obligations only")
        else:
            if not invariant or conditional:
                raise ValueError("invariant_control must carry invariant obligations only")
        rows_by_variant[variant] = {
            "applicability": applicability,
            "candidate_evidence_ids": evidence_ids,
            "clinical_notes": (
                f"项目123 CE-02 改写 gold 量表复核；annotation_id={annotation.get('id')}；"
                f"decision_basis={decision_basis[0] if decision_basis else ''}；"
                f"uncertainty_reason={uncertainty[0] if uncertainty else ''}"
            ),
            "conditional_change_obligations": conditional,
            "draft_question_id": f"{FAMILY_ID}-0{VARIANT_INDEX[variant]}",
            "family_id": FAMILY_ID,
            "forbidden_assertions": forbidden,
            "invariant_obligations": invariant,
            "known_conditions": expected_conditions,
            "question": expected_question,
            "required_obligations": required,
            "task_id": TASK_ID,
            "variant_type": variant,
            "rewrite_review_annotation_id": annotation.get("id"),
            "rewrite_review_minutes": minutes,
        }
    questions = [rows_by_variant[v] for v in ("base", "condition_change", "invariant_control")]
    if len(questions[0]["required_obligations"]) != len(questions[2]["required_obligations"]):
        raise ValueError("base and invariant_control required_obligations denominator mismatch")
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "draft_gold_rubric_compiled_pending_second_review_and_signoff",
        "family_id": FAMILY_ID,
        "task_id": TASK_ID,
        "questions": questions,
        "gold_inferred": False,
        "gold_frozen": False,
        "clinical_signoff": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "export_sha256": hashlib.sha256(export_path.read_bytes()).hexdigest(),
            "receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
            "parsed_sha256": hashlib.sha256(parsed_path.read_bytes()).hexdigest(),
            "compiled_at": datetime.now(timezone.utc).isoformat(),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-json", type=Path, default=EXPORT_DEFAULT)
    parser.add_argument("--receipt", type=Path, default=RECEIPT_DEFAULT)
    parser.add_argument("--parsed", type=Path, default=PARSED_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    args = parser.parse_args(argv)
    try:
        report = compile_gold(args.export_json, args.receipt, args.parsed)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail_closed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "out": str(args.out), "questions": len(report["questions"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

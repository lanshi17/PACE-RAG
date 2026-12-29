"""Validate project-126 final arbitration/sign-off response for CE-02 rewrite gold."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
EXPORT_DEFAULT = REPO_ROOT / "tmp/pace-r2-ce02-gold-signoff-export-126.json"
RECEIPT_DEFAULT = REPO_ROOT / "tmp/pace-r2-ce02-gold-signoff-project.json"
DRAFT_DEFAULT = EVAL_DIR / "reports/development-pilot-rewrite-ce02-gold-draft.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-rewrite-ce02-gold-signoff-result.json"
SCHEMA_VERSION = "pace-dev-pilot-ce02-gold-signoff-result-v1"
ALLOWED_DECISIONS = {
    "approve_as_development_rewrite_gold",
    "needs_revision",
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
            value = item.get("value") or {}
            return [str(x) for x in value.get("choices", [])]
    return []


def _is_placeholder(lines: list[str]) -> bool:
    return not lines or all(line in PLACEHOLDERS for line in lines)


def finalize_signoff(
    export_path: Path = EXPORT_DEFAULT,
    receipt_path: Path = RECEIPT_DEFAULT,
    draft_path: Path = DRAFT_DEFAULT,
) -> dict[str, Any]:
    receipt = _read(receipt_path)
    if receipt.get("schema_version") != "pace-dev-pilot-ce02-gold-signoff-upload-v1" or receipt.get("project_id") != 126 or receipt.get("tasks") != 1:
        raise ValueError("unexpected CE-02 signoff receipt")
    mapping = receipt.get("task_id_by_worksheet_code") or {}
    if len(mapping) != 1:
        raise ValueError("CE-02 signoff receipt mapping mismatch")
    rows = _read(export_path)
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError("signoff export must contain one task")
    task = rows[0]
    data = task.get("data") or {}
    code = data.get("worksheet_code")
    if code not in mapping or int(mapping[code]) != int(task.get("id") or 0):
        raise ValueError("signoff export worksheet/task binding mismatch")
    anns = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
    if len(anns) != 1:
        raise ValueError("signoff requires exactly one active annotation")
    ann = anns[0]
    decisions = _choices(ann, "signoff_decision")
    if len(decisions) != 1 or decisions[0] not in ALLOWED_DECISIONS:
        raise ValueError("signoff_decision must contain exactly one allowed choice")
    decision = decisions[0]
    approved = _lines(_text(ann, "approved_draft_question_ids"))
    required_changes = _text(ann, "required_changes")
    attestation = _text(ann, "attestation_basis")
    uncertainty = _text(ann, "uncertainty_reason")
    minutes = _text(ann, "minutes")
    if not required_changes or not attestation or not uncertainty:
        raise ValueError("signoff missing required_changes/attestation_basis/uncertainty_reason")
    draft = _read(draft_path)
    expected_ids = sorted(q["draft_question_id"] for q in draft.get("questions", []))
    if len(expected_ids) != 3:
        raise ValueError("CE-02 draft gold must contain 3 questions")
    if decision == "approve_as_development_rewrite_gold":
        approved_set = sorted(
            token.strip()
            for line in approved
            for token in line.replace("，", ",").split(",")
            if token.strip() and token.strip() not in PLACEHOLDERS
        )
        if approved_set != expected_ids:
            raise ValueError("approve decision must list all three draft_question_ids")
        status = "approved_pending_canonical_dev_family_and_gold_freeze"
    else:
        if approved and not _is_placeholder(approved):
            raise ValueError("non-approve signoff must not approve draft question ids")
        status = decision
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_ce02_rewrite_gold_final_arbitration_signoff",
        "status": status,
        "family_id": "R2-DEV-CE-02",
        "project_id": 126,
        "signoff_decision": decision,
        "approved_draft_question_ids": approved,
        "expected_draft_question_ids": expected_ids,
        "required_changes": required_changes,
        "attestation_basis": attestation,
        "uncertainty_reason": uncertainty,
        "minutes": minutes,
        "annotation_id": ann.get("id"),
        "clinical_signoff_attested": decision == "approve_as_development_rewrite_gold",
        "clinical_signoff_frozen": False,
        "gold_inferred": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "export_sha256": hashlib.sha256(export_path.read_bytes()).hexdigest(),
            "receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
            "draft_sha256": hashlib.sha256(draft_path.read_bytes()).hexdigest(),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-json", type=Path, default=EXPORT_DEFAULT)
    parser.add_argument("--receipt", type=Path, default=RECEIPT_DEFAULT)
    parser.add_argument("--draft", type=Path, default=DRAFT_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    args = parser.parse_args(argv)
    try:
        result = finalize_signoff(args.export_json, args.receipt, args.draft)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail_closed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "decision": result["signoff_decision"], "out": str(args.out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

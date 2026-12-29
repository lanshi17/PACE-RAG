"""Validate project-133 formal corpus/time-view freeze decision."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
EXPORT_DEFAULT = REPO_ROOT / "tmp/pace-r2-corpus-freeze-review-export-133.json"
RECEIPT_DEFAULT = REPO_ROOT / "tmp/pace-r2-corpus-freeze-review-project.json"
FREEZE_DEFAULT = EVAL_DIR / "reports/development-pilot-corpus-expansion-freeze-candidate.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-corpus-expansion-freeze-result.json"
SCHEMA_VERSION = "pace-dev-pilot-corpus-freeze-result-v1"
ALLOWED = {
    "approve_new_protocol_corpus_time_view_freeze",
    "needs_revision",
    "blocked",
}
PLACEHOLDERS = {"", "无", "无。", "N/A", "NA", "none", "None", "待定", "TBD"}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _lines(value: Any) -> list[str]:
    entries = value if isinstance(value, list) else [value]
    return [line.strip() for entry in entries for line in str(entry).splitlines() if line.strip()]


def _text(ann: dict[str, Any], name: str) -> list[str]:
    for item in ann.get("result") or []:
        if item.get("from_name") == name:
            return _lines((item.get("value") or {}).get("text", []))
    return []


def _choices(ann: dict[str, Any], name: str) -> list[str]:
    for item in ann.get("result") or []:
        if item.get("from_name") == name:
            return [str(x) for x in (item.get("value") or {}).get("choices", [])]
    return []


def _non_placeholder(lines: list[str]) -> bool:
    return bool(lines) and any(line not in PLACEHOLDERS for line in lines)


def finalize_freeze(export_path: Path = EXPORT_DEFAULT, receipt_path: Path = RECEIPT_DEFAULT, freeze_path: Path = FREEZE_DEFAULT) -> dict[str, Any]:
    receipt = _read(receipt_path)
    if receipt.get("schema_version") != "pace-dev-pilot-corpus-freeze-review-upload-v1" or receipt.get("project_id") != 133 or receipt.get("tasks") != 1:
        raise ValueError("unexpected corpus freeze receipt")
    mapping = receipt.get("task_id_by_worksheet_code") or {}
    freeze_candidate = _read(freeze_path)
    rows = _read(export_path)
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError("corpus freeze export must contain one task")
    task = rows[0]
    data = task.get("data") or {}
    code = data.get("worksheet_code")
    if code not in mapping or int(mapping[code]) != int(task.get("id") or 0):
        raise ValueError("corpus freeze worksheet/task binding mismatch")
    anns = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
    if not anns:
        raise ValueError("corpus freeze requires at least one active annotation")
    parsed = []
    for ann in anns:
        decisions = _choices(ann, "freeze_decision")
        if len(decisions) != 1 or decisions[0] not in ALLOWED:
            raise ValueError("freeze_decision must contain exactly one allowed choice")
        decision = decisions[0]
        protocol = _text(ann, "selected_protocol_version")
        approved_manifest = _text(ann, "approved_corpus_manifest_sha256")
        approved_time = _text(ann, "approved_time_view_sha256")
        required_changes = _text(ann, "required_changes")
        basis = _text(ann, "attestation_basis")
        uncertainty = _text(ann, "uncertainty_reason")
        minutes = _text(ann, "minutes")
        if not _non_placeholder(basis) or not uncertainty or not required_changes:
            raise ValueError("corpus freeze missing required narrative fields")
        if decision == "approve_new_protocol_corpus_time_view_freeze":
            if not _non_placeholder(protocol):
                raise ValueError("approve requires selected_protocol_version")
            if approved_manifest != [freeze_candidate["staged_corpus_manifest_sha256"]]:
                raise ValueError("approved corpus manifest hash does not match candidate")
            if approved_time != [freeze_candidate["staged_time_view_sha256"]]:
                raise ValueError("approved time view hash does not match candidate")
        parsed.append(
            {
                "annotation_id": ann.get("id"),
                "decision": decision,
                "protocol": protocol,
                "approved_manifest": approved_manifest,
                "approved_time": approved_time,
                "required_changes": required_changes,
                "basis": basis,
                "uncertainty": uncertainty,
                "minutes": minutes,
            }
        )
    decisions_set = {(p["decision"], tuple(p["protocol"]), tuple(p["approved_manifest"]), tuple(p["approved_time"])) for p in parsed}
    if len(decisions_set) != 1:
        raise ValueError("multiple active annotations disagree on freeze decision/version/hashes")
    primary = min(parsed, key=lambda p: int(p["annotation_id"] or 0))
    decision = primary["decision"]
    protocol = primary["protocol"]
    approved_manifest = primary["approved_manifest"]
    approved_time = primary["approved_time"]
    required_changes = primary["required_changes"]
    basis = primary["basis"]
    uncertainty = primary["uncertainty"]
    minutes = primary["minutes"]
    status = (
        "approved_pending_formal_corpus_snapshot_freeze"
        if decision == "approve_new_protocol_corpus_time_view_freeze"
        else decision
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_corpus_time_view_formal_freeze_decision",
        "status": status,
        "project_id": 133,
        "freeze_decision": decision,
        "selected_protocol_version": protocol,
        "approved_corpus_manifest_sha256": approved_manifest,
        "approved_time_view_sha256": approved_time,
        "required_changes": required_changes,
        "attestation_basis": basis,
        "uncertainty_reason": uncertainty,
        "minutes": minutes,
        "annotation_id": primary["annotation_id"],
        "annotation_ids": [p["annotation_id"] for p in sorted(parsed, key=lambda p: int(p["annotation_id"] or 0))],
        "all_active_annotations_consistent": True,
        "annotations_observed": len(parsed),
        "canonical_corpus_modified": False,
        "corpus_frozen_pending_apply": decision == "approve_new_protocol_corpus_time_view_freeze",
        "time_view_frozen_pending_apply": decision == "approve_new_protocol_corpus_time_view_freeze",
        "gold_inferred": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "export_sha256": hashlib.sha256(export_path.read_bytes()).hexdigest(),
            "receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
            "freeze_candidate_sha256": hashlib.sha256(freeze_path.read_bytes()).hexdigest(),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-json", type=Path, default=EXPORT_DEFAULT)
    parser.add_argument("--receipt", type=Path, default=RECEIPT_DEFAULT)
    parser.add_argument("--freeze-candidate", type=Path, default=FREEZE_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    args = parser.parse_args(argv)
    try:
        result = finalize_freeze(args.export_json, args.receipt, args.freeze_candidate)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail_closed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "decision": result["freeze_decision"], "out": str(args.out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

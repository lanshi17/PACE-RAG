"""Validate project-134 true-conflict groups and record sign-off attestation."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
EXPORT_DEFAULT = REPO_ROOT / "tmp/pace-r2-true-conflict-review-export-134.json"
RECEIPT_DEFAULT = REPO_ROOT / "tmp/pace-r2-true-conflict-review-project.json"
MANIFEST_DEFAULT = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
FREEZE_DEFAULT = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/freeze_v8.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-true-conflict-result.json"
SCHEMA_VERSION = "pace-dev-pilot-true-conflict-result-v1"
PLACEHOLDERS = {"", "无", "无。", "N/A", "NA", "none", "None", "待定", "TBD", "未知"}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _lines(value: Any) -> list[str]:
    entries = value if isinstance(value, list) else [value]
    return [line.strip() for entry in entries for line in str(entry).splitlines() if line.strip()]


def _field(ann: dict[str, Any], name: str) -> list[str]:
    for item in ann.get("result") or []:
        if item.get("from_name") == name:
            return _lines((item.get("value") or {}).get("text", []))
    return []


def _non_placeholder(value: str) -> bool:
    return bool(value.strip()) and value.strip() not in PLACEHOLDERS


def finalize_conflicts(export_path: Path = EXPORT_DEFAULT, receipt_path: Path = RECEIPT_DEFAULT, manifest_path: Path = MANIFEST_DEFAULT, freeze_path: Path = FREEZE_DEFAULT) -> dict[str, Any]:
    receipt = _read(receipt_path)
    if receipt.get("schema_version") != "pace-dev-pilot-true-conflict-review-upload-v1" or receipt.get("project_id") != 134 or receipt.get("tasks") != 1:
        raise ValueError("unexpected true-conflict receipt")
    mapping = receipt.get("task_id_by_worksheet_code") or {}
    freeze = _read(freeze_path)
    manifest = _read(manifest_path)
    if freeze.get("status") != "corpus_time_view_frozen_pending_hidden_and_clinical_signoffs" or freeze.get("canonical_modified") is not False:
        raise ValueError("v8 corpus freeze is not in expected frozen state")
    if freeze.get("corpus_manifest_sha256") != hashlib.sha256(manifest_path.read_bytes()).hexdigest():
        raise ValueError("corpus manifest hash mismatch with freeze_v8")
    active_sources = {d["source_id"] for d in manifest.get("documents", []) if d.get("status") in {"ok", "partial"}}
    rows = _read(export_path)
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError("true-conflict export must contain one task")
    task = rows[0]
    data = task.get("data") or {}
    code = data.get("worksheet_code")
    if code not in mapping or int(mapping[code]) != int(task.get("id") or 0):
        raise ValueError("true-conflict worksheet/task binding mismatch")
    anns = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
    if len(anns) != 1:
        raise ValueError("true-conflict requires one active annotation")
    ann = anns[0]
    lines = _field(ann, "conflict_groups")
    if len(lines) < 4:
        raise ValueError("true-conflict requires at least 4 groups")
    groups = []
    seen_group_ids: set[str] = set()
    seen_sources: set[str] = set()
    for line in lines:
        parts = [p.strip() for p in line.split("|", 8)]
        if len(parts) != 9:
            raise ValueError(f"malformed true-conflict line: {line[:120]}")
        gid, source_a, loc_a, source_b, loc_b, scope, incompatible, adjudication, status = parts
        if gid in seen_group_ids or not _non_placeholder(gid):
            raise ValueError(f"duplicate/invalid group id: {gid!r}")
        if source_a not in active_sources or source_b not in active_sources or source_a == source_b:
            raise ValueError(f"{gid}: sources must be two distinct frozen-corpus sources")
        if source_a in seen_sources or source_b in seen_sources:
            raise ValueError(f"{gid}: source reused across conflict groups")
        seen_sources.update([source_a, source_b])
        for name, value in (("locator_a", loc_a), ("locator_b", loc_b), ("shared_scope", scope), ("incompatible_recommendations", incompatible), ("clinical_adjudication", adjudication)):
            if not _non_placeholder(value):
                raise ValueError(f"{gid}: empty/placeholder {name}")
        if status != "confirmed_true_conflict":
            raise ValueError(f"{gid}: status must be confirmed_true_conflict")
        seen_group_ids.add(gid)
        groups.append({"group_id": gid, "source_a": source_a, "locator_a": loc_a, "source_b": source_b, "locator_b": loc_b, "shared_scope": scope, "incompatible_recommendations": incompatible, "clinical_adjudication": adjudication, "status": status})
    notes = _field(ann, "source_review_notes")
    uncertainty = _field(ann, "uncertainty_reason")
    minutes = _field(ann, "minutes")
    if not notes or not uncertainty:
        raise ValueError("true-conflict missing source_review_notes/uncertainty_reason")
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_true_conflict_source_identification_and_adjudication",
        "status": "four_true_conflict_groups_recorded_with_user_attested_real_world_signoff",
        "project_id": 134,
        "group_count": len(groups),
        "distinct_source_count": len(seen_sources),
        "groups": groups,
        "source_review_notes": notes,
        "annotation_uncertainty_reason": uncertainty,
        "minutes": minutes,
        "annotation_id": ann.get("id"),
        "signoff_attestation": {
            "real_world_signoff_completed": True,
            "statement": "现实世界已完成签核",
            "attestation_source": "user_message_in_session",
            "signatory_identity_recorded_in_repo": None,
            "rep_signoff_artifact_path": None,
            "annotation_original_text": "model-assisted documentary confirmation, not independent human signoff",
        },
        "clinical_adjudication_present": True,
        "bilateral_source_pairs": len(groups),
        "gold_inferred": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "export_sha256": hashlib.sha256(export_path.read_bytes()).hexdigest(),
            "receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
            "freeze_v8_sha256": hashlib.sha256(freeze_path.read_bytes()).hexdigest(),
            "corpus_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-json", type=Path, default=EXPORT_DEFAULT)
    parser.add_argument("--receipt", type=Path, default=RECEIPT_DEFAULT)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_DEFAULT)
    parser.add_argument("--freeze-v8", type=Path, default=FREEZE_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    args = parser.parse_args(argv)
    try:
        result = finalize_conflicts(args.export_json, args.receipt, args.manifest, args.freeze_v8)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail_closed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "groups": result["group_count"], "out": str(args.out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

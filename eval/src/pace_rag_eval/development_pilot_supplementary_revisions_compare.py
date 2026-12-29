"""Validate and compare completed A/B annotations for v1/v2 revised supplement families."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
FIELDS = (
    "scope_validity", "required_obligations", "forbidden_assertions",
    "change_axis_judgment", "decision_basis", "uncertainty_reason",
)
PLACEHOLDERS = {"", "无", "无。", "N/A", "NA", "none", "None", "待定", "TBD", "未知"}
CONFIGS = {
    "v1": {
        "tasks": 24,
        "family_count": 8,
        "export_a": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev2-a-export-148.json",
        "export_b": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev2-b-export-149.json",
        "receipt_a": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev2-a-project.json",
        "receipt_b": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev2-b-project.json",
        "schema_a": "pace-dev-pilot-supplementary-resourced-revisions-review-a-upload-v1",
        "schema_b": "pace-dev-pilot-supplementary-resourced-revisions-review-b-upload-v1",
        "out": EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1-review-comparison.json",
        "md": EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1-review-comparison.md",
    },
    "v2": {
        "tasks": 24,
        "family_count": 8,
        "export_a": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev3-a-export-150.json",
        "export_b": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev3-b-export-151.json",
        "receipt_a": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev3-a-project.json",
        "receipt_b": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev3-b-project.json",
        "schema_a": "pace-dev-pilot-supplementary-resourced-revisions-v2-review-a-upload-v1",
        "schema_b": "pace-dev-pilot-supplementary-resourced-revisions-v2-review-b-upload-v1",
        "out": EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2-review-comparison.json",
        "md": EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2-review-comparison.md",
    },
    "v1fix": {
        "tasks": 18,
        "family_count": 6,
        "export_a": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev2fix-a-export-153.json",
        "export_b": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev2fix-b-export-154.json",
        "receipt_a": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev2fix-a-project.json",
        "receipt_b": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev2fix-b-project.json",
        "schema_a": "pace-dev-pilot-supplementary-resourced-revisions-review-fix-a-upload-v1",
        "schema_b": "pace-dev-pilot-supplementary-resourced-revisions-review-fix-b-upload-v1",
        "out": EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1-fix-review-comparison.json",
        "md": EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1-fix-review-comparison.md",
    },
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _lines(value: Any) -> list[str]:
    entries = value if isinstance(value, list) else [value]
    return [line.strip() for entry in entries for line in str(entry).splitlines() if line.strip()]


def _normalize(lines: list[str]) -> list[str]:
    if not lines or all(line in PLACEHOLDERS for line in lines):
        return []
    return [line for line in lines if line not in PLACEHOLDERS]


def _parse(export_path: Path, receipt_path: Path, expected_schema: str, tag: str, expected_tasks: int) -> tuple[dict[tuple[str, str], dict[str, list[str]]], dict[str, Any]]:
    if not receipt_path.is_file():
        raise FileNotFoundError(f"missing {tag} receipt: {receipt_path}")
    receipt = _read(receipt_path)
    if receipt.get("schema_version") != expected_schema or receipt.get("tasks") != expected_tasks or not isinstance(receipt.get("project_id"), int):
        raise ValueError(f"unexpected reviewer {tag} receipt schema/count/project")
    mapping = receipt.get("task_id_by_worksheet_code") or {}
    if len(mapping) != expected_tasks:
        raise ValueError(f"reviewer {tag} receipt mapping incomplete")
    rows = _read(export_path)
    if not isinstance(rows, list) or len(rows) != expected_tasks:
        raise ValueError(f"reviewer {tag} export must contain {expected_tasks} tasks")
    out = {}
    for task in rows:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if code not in mapping or int(mapping[code]) != int(task.get("id") or 0):
            raise ValueError(f"reviewer {tag} worksheet/task binding mismatch")
        fid, vt = str(data.get("family_id") or ""), str(data.get("variant_type") or "")
        if not fid or not vt or (fid, vt) in out:
            raise ValueError(f"reviewer {tag} invalid/duplicate family-variant key")
        active = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
        if len(active) != 1:
            raise ValueError(f"reviewer {tag} requires one active annotation per task")
        values = {item["from_name"]: _lines((item.get("value") or {}).get("text", [])) for item in active[0].get("result") or []}
        missing = [f for f in FIELDS if not _normalize(values.get(f, []))]
        if missing:
            raise ValueError(f"reviewer {tag} missing fields {missing}")
        out[(fid, vt)] = {f: _normalize(values[f]) for f in FIELDS}
    if len(out) != expected_tasks:
        raise ValueError(f"reviewer {tag} must cover {expected_tasks} family-variant keys")
    return out, {
        "project_id": receipt["project_id"],
        "export_sha256": hashlib.sha256(export_path.read_bytes()).hexdigest(),
        "receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
    }


def compare(review: str, *, export_a: Path | None = None, export_b: Path | None = None, receipt_a: Path | None = None, receipt_b: Path | None = None) -> dict[str, Any]:
    if review not in CONFIGS:
        raise ValueError("review must be v1, v2 or v1fix")
    cfg = CONFIGS[review]
    a, a_prov = _parse(export_a or cfg["export_a"], receipt_a or cfg["receipt_a"], cfg["schema_a"], "A", cfg["tasks"])
    b, b_prov = _parse(export_b or cfg["export_b"], receipt_b or cfg["receipt_b"], cfg["schema_b"], "B", cfg["tasks"])
    if set(a) != set(b):
        raise ValueError("A/B cover different family-variant keys")
    rows = []
    diffs = 0
    for key in sorted(a):
        fields = {}
        for field in FIELDS:
            equal = a[key][field] == b[key][field]
            fields[field] = {"equal": equal, "a": a[key][field], "b": b[key][field]}
            diffs += int(not equal)
        rows.append({"family_id": key[0], "variant_type": key[1], "fields": fields})
    status = "a_b_annotations_complete_exact_match" if diffs == 0 else "a_b_annotations_complete_lexical_diff_requires_adjudication"
    return {
        "schema_version": f"pace-dev-pilot-supplementary-resourced-revisions-{review}-review-comparison-v1",
        "scope": "development_only_revised_family_a_b_annotation_comparison",
        "review": review,
        "status": status,
        "family_count": len({r["family_id"] for r in rows}),
        "variant_key_count": len(rows),
        "exact_equal_field_count": len(rows) * len(FIELDS) - diffs,
        "difference_field_count": diffs,
        "variants": rows,
        "gold_inferred": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {"a": a_prov, "b": b_prov},
    }


def render_markdown(report: dict[str, Any]) -> str:
    return "\n".join([
        f"# 修订稿 {report['review']} 独立双审 A/B 比较",
        "",
        f"**状态：** `{report['status']}`；family {report['family_count']}，variant keys {report['variant_key_count']}，精确相同字段 {report['exact_equal_field_count']}，差异字段 {report['difference_field_count']}。",
        "",
        "- 文本字段按原文逐字比较；差异计数只表示措辞/内容不同，不代表语义不一致。需人工/裁定核对实质性结论与来源支持后再决定通过或修订。",
        "- 不生成 gold，不授权隐藏执行。",
        "",
    ])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", choices=("v1", "v2", "v1fix"), required=True)
    parser.add_argument("--export-a", type=Path)
    parser.add_argument("--export-b", type=Path)
    parser.add_argument("--receipt-a", type=Path)
    parser.add_argument("--receipt-b", type=Path)
    args = parser.parse_args(argv)
    cfg = CONFIGS[args.review]
    try:
        report = compare(args.review, export_a=args.export_a, export_b=args.export_b, receipt_a=args.receipt_a, receipt_b=args.receipt_b)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail_closed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    cfg["out"].write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    cfg["md"].write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "differences": report["difference_field_count"], "out": str(cfg["out"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

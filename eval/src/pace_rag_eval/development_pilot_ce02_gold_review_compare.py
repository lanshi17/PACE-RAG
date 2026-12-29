"""Compare CE-02 rewrite gold-rubric reviews A (123) and B (124)."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
A_EXPORT_DEFAULT = REPO_ROOT / "tmp/pace-r2-ce02-gold-review-export-123.json"
B_EXPORT_DEFAULT = REPO_ROOT / "tmp/pace-r2-ce02-gold-review-b-export-124.json"
A_RECEIPT_DEFAULT = REPO_ROOT / "tmp/pace-r2-ce02-gold-review-project.json"
B_RECEIPT_DEFAULT = REPO_ROOT / "tmp/pace-r2-ce02-gold-review-b-project.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-rewrite-ce02-gold-review-comparison.json"
MD_DEFAULT = EVAL_DIR / "reports/development-pilot-rewrite-ce02-gold-review-comparison.md"
SCHEMA_VERSION = "pace-dev-rewrite-ce02-gold-review-comparison-v1"
FIELDS = (
    "applicability",
    "required_obligations",
    "forbidden_assertions",
    "conditional_change_obligations",
    "invariant_obligations",
    "decision_basis",
    "uncertainty_reason",
)
PLACEHOLDERS = {"无", "无。", "N/A", "NA", "none", "None", "待定", "TBD"}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _lines(value: Any) -> list[str]:
    entries = value if isinstance(value, list) else [value]
    return [line.strip() for entry in entries for line in str(entry).splitlines() if line.strip()]


def _normalize_field(name: str, lines: list[str]) -> list[str]:
    if not lines or all(line in PLACEHOLDERS for line in lines):
        return []
    return [line for line in lines if line not in PLACEHOLDERS]


def _review_by_variant(export_path: Path, receipt_path: Path, expected_project: int, schema: str) -> tuple[dict[str, dict[str, list[str]]], dict[str, Any]]:
    receipt = _read(receipt_path)
    if receipt.get("schema_version") != schema or receipt.get("project_id") != expected_project or receipt.get("tasks") != 3:
        raise ValueError(f"unexpected receipt for project {expected_project}")
    mapping = receipt.get("task_id_by_worksheet_code") or {}
    if len(mapping) != 3:
        raise ValueError("receipt worksheet mapping must have 3 codes")
    rows = _read(export_path)
    if not isinstance(rows, list) or len(rows) != 3:
        raise ValueError("export must contain 3 tasks")
    out = {}
    for task in rows:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if code not in mapping or int(mapping[code]) != int(task.get("id") or 0):
            raise ValueError("export worksheet/task binding mismatch")
        variant = str(data.get("variant_type"))
        if variant not in {"base", "condition_change", "invariant_control"} or variant in out:
            raise ValueError("unexpected or duplicate variant")
        anns = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
        if len(anns) != 1:
            raise ValueError(f"{variant}: expected one active annotation")
        values = {item["from_name"]: _lines((item.get("value") or {}).get("text", [])) for item in anns[0].get("result") or []}
        missing = [name for name in FIELDS if not values.get(name)]
        if missing:
            raise ValueError(f"{variant}: missing fields {missing}")
        out[variant] = {name: _normalize_field(name, values[name]) for name in FIELDS}
    return out, {"project_id": expected_project, "export_sha256": hashlib.sha256(export_path.read_bytes()).hexdigest(), "receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(), "task_ids": mapping}


def compare_reviews(a_export: Path, b_export: Path, a_receipt: Path, b_receipt: Path) -> dict[str, Any]:
    a, a_prov = _review_by_variant(a_export, a_receipt, 123, "pace-dev-pilot-rewrite-ce02-gold-review-upload-v1")
    b, b_prov = _review_by_variant(b_export, b_receipt, 124, "pace-dev-pilot-rewrite-ce02-gold-review-b-upload-v1")
    variants = []
    total_diffs = 0
    for variant in ("base", "condition_change", "invariant_control"):
        fields = {}
        for field in FIELDS:
            diffs = a[variant][field] != b[variant][field]
            fields[field] = {"equal": not diffs, "a": a[variant][field], "b": b[variant][field]}
            total_diffs += int(diffs)
        variants.append({"variant": variant, "fields": fields})
    status = "a_b_agree_pending_arbitration_and_signoff" if total_diffs == 0 else "a_b_disagree_arbitration_required"
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_ce02_gold_review_a_b_comparison",
        "status": status,
        "family_id": "R2-DEV-CE-02",
        "variants": variants,
        "difference_field_count": total_diffs,
        "gold_inferred": False,
        "gold_frozen": False,
        "clinical_signoff": False,
        "hidden_execution_allowed": False,
        "provenance": {"a": a_prov, "b": b_prov},
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# CE-02 改写 gold 量表 A/B 复核比较",
        "",
        f"**状态：** `{report['status']}`；差异字段数 {report['difference_field_count']}。",
        "",
    ]
    for row in report["variants"]:
        lines.append(f"## {row['variant']}")
        for name, data in row["fields"].items():
            if data["equal"]:
                lines.append(f"- `{name}`：一致（{len(data['a'])} 项）")
            else:
                lines.append(f"- `{name}`：**不一致**")
                lines.append(f"  - A: {data['a']}")
                lines.append(f"  - B: {data['b']}")
        lines.append("")
    lines += ["## 边界", "", "比较只核对 A/B 量表标注一致性；一致仍需仲裁/签核，分歧需仲裁；不创建最终 gold，不授权隐藏执行。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--a-export", type=Path, default=A_EXPORT_DEFAULT)
    parser.add_argument("--b-export", type=Path, default=B_EXPORT_DEFAULT)
    parser.add_argument("--a-receipt", type=Path, default=A_RECEIPT_DEFAULT)
    parser.add_argument("--b-receipt", type=Path, default=B_RECEIPT_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    parser.add_argument("--md-out", type=Path, default=MD_DEFAULT)
    args = parser.parse_args(argv)
    try:
        report = compare_reviews(args.a_export, args.b_export, args.a_receipt, args.b_receipt)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail_closed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.md_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "differences": report["difference_field_count"], "out": str(args.out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

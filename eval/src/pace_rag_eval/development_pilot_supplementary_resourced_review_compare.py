"""Compare independent double-review A/B for the 19 re-sourced supplementary families."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
EXPORT_A_DEFAULT = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-a-export-143.json"
EXPORT_B_DEFAULT = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-b-export-144.json"
RECEIPT_A_DEFAULT = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-a-project.json"
RECEIPT_B_DEFAULT = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-b-project.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-resourced-review-comparison.json"
MD_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-resourced-review-comparison.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-resourced-review-comparison-v1"
FIELDS = (
    "scope_validity",
    "required_obligations",
    "forbidden_assertions",
    "change_axis_judgment",
    "decision_basis",
    "uncertainty_reason",
)
PLACEHOLDERS = {"", "无", "无。", "N/A", "NA", "none", "None", "待定", "TBD", "未知"}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _lines(value: Any) -> list[str]:
    entries = value if isinstance(value, list) else [value]
    return [line.strip() for entry in entries for line in str(entry).splitlines() if line.strip()]


def _normalize(lines: list[str]) -> list[str]:
    if not lines or all(line in PLACEHOLDERS for line in lines):
        return []
    return [line for line in lines if line not in PLACEHOLDERS]


def _parse(export_path: Path, receipt_path: Path, tag: str) -> tuple[dict[tuple[str, str], dict[str, list[str]]], dict[str, Any]]:
    receipt = _read(receipt_path)
    expected_schema = f"pace-dev-pilot-supplementary-resourced-double-review-{tag.lower()}-upload-v1"
    if receipt.get("schema_version") != expected_schema or receipt.get("tasks") != 57 or not isinstance(receipt.get("project_id"), int):
        raise ValueError(f"unexpected reviewer {tag} receipt")
    mapping = receipt.get("task_id_by_worksheet_code") or {}
    if len(mapping) != 57:
        raise ValueError(f"reviewer {tag} receipt mapping incomplete")
    rows = _read(export_path)
    if not isinstance(rows, list) or len(rows) != 57:
        raise ValueError(f"reviewer {tag} export must contain 57 tasks")
    out = {}
    for task in rows:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if code not in mapping or int(mapping[code]) != int(task.get("id") or 0):
            raise ValueError(f"reviewer {tag} worksheet/task binding mismatch")
        key = (str(data.get("family_id")), str(data.get("variant_type")))
        if key in out or len(key) != 2 or not key[0] or not key[1]:
            raise ValueError(f"reviewer {tag} duplicate/invalid family-variant key")
        anns = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
        if len(anns) != 1:
            raise ValueError(f"reviewer {tag} requires one active annotation per task")
        values = {item["from_name"]: _lines((item.get("value") or {}).get("text", [])) for item in anns[0].get("result") or []}
        missing = [f for f in FIELDS if not _normalize(values.get(f, []))]
        if missing:
            raise ValueError(f"reviewer {tag} missing fields {missing}")
        out[key] = {f: _normalize(values[f]) for f in FIELDS}
    if len(out) != 57:
        raise ValueError(f"reviewer {tag} must cover 57 family-variant keys")
    prov = {
        "project_id": receipt["project_id"],
        "export_sha256": hashlib.sha256(export_path.read_bytes()).hexdigest(),
        "receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
    }
    return out, prov


def compare(a_export: Path = EXPORT_A_DEFAULT, b_export: Path = EXPORT_B_DEFAULT, a_receipt: Path = RECEIPT_A_DEFAULT, b_receipt: Path = RECEIPT_B_DEFAULT) -> dict[str, Any]:
    a, a_prov = _parse(a_export, a_receipt, "A")
    b, b_prov = _parse(b_export, b_receipt, "B")
    if set(a) != set(b):
        raise ValueError("A/B cover different family-variant keys")
    rows = []
    total_diffs = 0
    for key in sorted(a):
        diffs = {}
        for field in FIELDS:
            equal = a[key][field] == b[key][field]
            diffs[field] = {"equal": equal, "a": a[key][field], "b": b[key][field]}
            total_diffs += int(not equal)
        rows.append({"family_id": key[0], "variant_type": key[1], "fields": diffs})
    status = "a_b_agree_pending_arbitration_and_gold_review" if total_diffs == 0 else "a_b_disagree_arbitration_required"
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_supplementary_resourced_double_review_comparison",
        "status": status,
        "family_count": 19,
        "variant_key_count": 57,
        "difference_field_count": total_diffs,
        "variants": rows,
        "gold_inferred": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {"a": a_prov, "b": b_prov},
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 19 族重新选源补充开发族独立双审 A/B 比较",
        "",
        f"**状态：** `{report['status']}`；family {report['family_count']}，variant keys {report['variant_key_count']}，差异字段数 {report['difference_field_count']}。",
        "",
    ]
    diff_rows = [row for row in report["variants"] if any(not f["equal"] for f in row["fields"].values())]
    lines.append(f"- 存在差异的 variant key：{len(diff_rows)} / {report['variant_key_count']}")
    lines += ["", "## 边界", "", "A/B 比较只核对双方文本字段是否一致；一致仍需仲裁/临床与 gold 审核，分歧需仲裁。不生成 gold，不授权隐藏执行。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--a-export", type=Path, default=EXPORT_A_DEFAULT)
    parser.add_argument("--b-export", type=Path, default=EXPORT_B_DEFAULT)
    parser.add_argument("--a-receipt", type=Path, default=RECEIPT_A_DEFAULT)
    parser.add_argument("--b-receipt", type=Path, default=RECEIPT_B_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    parser.add_argument("--md-out", type=Path, default=MD_DEFAULT)
    args = parser.parse_args(argv)
    try:
        report = compare(args.a_export, args.b_export, args.a_receipt, args.b_receipt)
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

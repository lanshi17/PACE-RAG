"""Validate and summarize the completed 15-question gold-rubric review (project 152)."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
EXPORT = REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-export-152.json"
RECEIPT = REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-project.json"
TASKS = EVAL_DIR / "reports/development-pilot-supplementary-gold-review-tasks.json"
OUT_JSON = EVAL_DIR / "reports/development-pilot-supplementary-gold-review-result.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-supplementary-gold-review-result.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-gold-review-result-v1"
FIELDS = (
    "rubric_decision", "required_obligations_review", "forbidden_assertions_review",
    "conditional_invariant_alignment", "source_support_assessment",
    "decision_basis", "uncertainty_reason",
)
PLACEHOLDERS = {"", "无", "无。", "N/A", "NA", "none", "None", "待定", "TBD", "未知"}
PASS_TOKENS = {"通过", "pass", "passed", "approve", "approved", "通过。"}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _lines(value: Any) -> list[str]:
    if isinstance(value, list):
        entries = value
    else:
        entries = [value]
    return [line.strip() for entry in entries for line in str(entry).splitlines() if line.strip()]


def _text(value: Any) -> str:
    return " ".join(_lines(value))


def normalize_decision(value: Any) -> str:
    text = _text(value).strip().lower().rstrip(".。")
    pass_tokens = {t.lower().rstrip(".。") for t in PASS_TOKENS}
    no_revision_text = text
    for phrase in ("无需修改", "不需要修改", "needs no revision", "no revision"):
        no_revision_text = no_revision_text.replace(phrase, "")
    if text in pass_tokens or (
        ("通过" in text or "pass" in text or "approve" in text)
        and not any(token in no_revision_text for token in ("不通过", "未通过", "需修改", "需要修改", "修改", "reject", "fail", "revise", "revision", "needs"))
    ):
        return "pass"
    if any(token in text for token in ("拒绝", "reject", "fail", "不通过")):
        return "reject"
    if any(token in text for token in ("需修改", "修改", "revise", "revision", "needs")):
        return "revise"
    return "unrecognized"


def build_result(export: Path = EXPORT, receipt: Path = RECEIPT, tasks_path: Path = TASKS) -> dict[str, Any]:
    if not export.is_file():
        raise FileNotFoundError(f"missing gold review export: {export}")
    receipt_data = _read(receipt)
    if receipt_data.get("schema_version") != "pace-dev-pilot-supplementary-gold-review-upload-v1" or receipt_data.get("tasks") != 15:
        raise ValueError("unexpected gold review receipt schema/task count")
    mapping = receipt_data.get("task_id_by_worksheet_code") or {}
    if len(mapping) != 15:
        raise ValueError("gold review receipt mapping incomplete")
    expected = {t["data"]["worksheet_code"]: t["data"] for t in _read(tasks_path)}
    if len(expected) != 15:
        raise ValueError("gold review task roster must contain 15 tasks")
    rows = _read(export)
    if not isinstance(rows, list) or len(rows) != 15:
        raise ValueError("gold review export must contain 15 tasks")
    decisions = {"pass": 0, "revise": 0, "reject": 0, "unrecognized": 0}
    results = []
    seen = set()
    for task in rows:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if code not in mapping or code not in expected or code in seen:
            raise ValueError("gold review worksheet code mismatch/duplicate")
        if int(task.get("id") or 0) != int(mapping[code]) or data != expected[code]:
            raise ValueError("gold review task binding/content drift")
        seen.add(code)
        active = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
        if len(active) != 1:
            raise ValueError("gold review requires one active annotation per task")
        vals = {}
        for item in active[0].get("result") or []:
            name = item.get("from_name")
            if name:
                piece = _text((item.get("value") or {}).get("text", []))
                if name in vals and piece:
                    vals[name] = (vals[name] + "\n" + piece).strip()
                elif piece:
                    vals[name] = piece
        missing = [f for f in FIELDS if vals.get(f, "").strip() in PLACEHOLDERS]
        if missing:
            raise ValueError(f"gold review missing fields {missing} for {code}")
        decision = normalize_decision(vals["rubric_decision"])
        decisions[decision] += 1
        results.append({
            "worksheet_code": code,
            "family_id": data.get("family_id"),
            "variant_type": data.get("variant_type"),
            "draft_question_id": json.loads(data.get("source_locators_text") or "{}").get("draft_question_id"),
            "decision": decision,
            "decision_text": vals["rubric_decision"],
            "required_obligations_review": vals["required_obligations_review"],
            "forbidden_assertions_review": vals["forbidden_assertions_review"],
            "conditional_invariant_alignment": vals["conditional_invariant_alignment"],
            "source_support_assessment": vals["source_support_assessment"],
            "decision_basis": vals["decision_basis"],
            "uncertainty_reason": vals["uncertainty_reason"],
        })
    if len(seen) != 15:
        raise ValueError("gold review must cover all 15 worksheet codes")
    if decisions["pass"] == 15:
        status = "all_15_gold_rubrics_review_passed_pending_clinical_signoff"
    elif decisions["reject"] > 0:
        status = "gold_review_has_rejections_pending_revision"
    elif decisions["revise"] > 0:
        status = "gold_review_requires_revisions"
    else:
        status = "gold_review_decisions_require_manual_resolution"
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_supplementary_gold_rubric_review_result",
        "status": status,
        "project_id": receipt_data["project_id"],
        "family_count": 5,
        "question_count": 15,
        "decision_counts": decisions,
        "questions": results,
        "gold_frozen": False,
        "canonical_modified": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "export_sha256": hashlib.sha256(export.read_bytes()).hexdigest(),
            "receipt_sha256": hashlib.sha256(receipt.read_bytes()).hexdigest(),
            "tasks_sha256": hashlib.sha256(tasks_path.read_bytes()).hexdigest(),
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 5 族 15 题 gold 量表复核结果",
        "",
        f"**状态：** `{report['status']}`；project `{report['project_id']}`；decision counts {report['decision_counts']}。",
        "",
        "`gold_frozen=false`、`canonical_modified=false`、`hidden_execution_allowed=false`。",
        "",
        "## 逐题决定",
        "",
    ]
    for q in report["questions"]:
        lines.append(f"- **{q['worksheet_code']}**（{q['family_id']} / {q['variant_type']}）：`{q['decision']}` — {q['decision_text']}")
        lines.append(f"  - 依据：{q['decision_basis'][:300]}")
        lines.append(f"  - 不确定性：{q['uncertainty_reason'][:240]}")
    lines += ["", "注意：即使 15/15 通过，仍需最终临床签核与 gold freeze 决策，才能更新任何 canonical/隐藏集状态。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, default=EXPORT)
    parser.add_argument("--receipt", type=Path, default=RECEIPT)
    args = parser.parse_args(argv)
    try:
        report = build_result(args.export, args.receipt)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail_closed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "decisions": report["decision_counts"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

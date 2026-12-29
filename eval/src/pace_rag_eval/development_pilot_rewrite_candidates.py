"""Package audit-approved rewritten families as candidate records for gold review."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from pace_rag_eval.development_pilot_rewrite_audit import _display_path, audit  # noqa: E402
from pace_rag_eval.development_pilot_signoff import DEV_FAMILIES  # noqa: E402

DEFAULT_PARSED = REPO_ROOT / "tmp/pace-r2-family-rewrite-v2-parsed.json"
DEFAULT_JSON = EVAL_ROOT / "reports/development-pilot-rewrite-candidates.json"
DEFAULT_MD = EVAL_ROOT / "reports/development-pilot-rewrite-candidates.md"
SCHEMA_VERSION = "pace-dev-rewrite-candidates-v1"


def build_candidates(parsed_path: Path = DEFAULT_PARSED) -> dict[str, Any]:
    parsed = json.loads(parsed_path.read_text(encoding="utf-8"))
    audit_report = audit(parsed_path=parsed_path)
    by_family = {row["family_id"]: row for row in audit_report["rows"]}
    old = json.loads(DEV_FAMILIES.read_text(encoding="utf-8"))
    old_by = {row["scenario_family_id"]: row for row in old["records"]}
    records = []
    blocked = []
    for family in sorted(parsed):
        item = parsed[family]
        audit_row = by_family[family]
        if audit_row["status"] != "pass_structural_and_linkage":
            blocked.append(
                {
                    "family_id": family,
                    "status": audit_row["status"],
                    "change_axis": audit_row["change_axis"],
                    "issue": audit_row.get("issue"),
                    "required_revision_project": 122 if family == "R2-DEV-GA-01" else None,
                }
            )
            continue
        original = old_by[family]
        variants = [
            {
                "draft_question_id": f"{family}-01",
                "variant_type": "base",
                "question": item["new_base_question"],
                "known_conditions": item["new_base_conditions"],
            },
            {
                "draft_question_id": f"{family}-02",
                "variant_type": "condition_change",
                "question": item["new_condition_question"],
                "known_conditions": item["new_condition_conditions"],
            },
            {
                "draft_question_id": f"{family}-03",
                "variant_type": "invariant_control",
                "question": item["new_invariant_question"],
                "known_conditions": item["new_invariant_conditions"],
            },
        ]
        records.append(
            {
                "scenario_family_id": family,
                "task_id": original["task_id"],
                "title": f"{original.get('title') or family}（改写候选）",
                "split": "dev",
                "status": "rewrite_draft_ready_for_gold_review",
                "family_revision": 2,
                "replaces_reuse_excluded_family": True,
                "reused_history_question_id": item["reused_history_question_id"],
                "change_axis": item["change_axis"],
                "variants": variants,
                "candidate_evidence_ids": item["candidate_evidence_ids"],
                "rewrite_basis": item["rewrite_basis"],
                "candidate_package_only": True,
                "gold_review_project_id": 123 if family == "R2-DEV-CE-02" else None,
                "gold_frozen": False,
            }
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_rewrite_candidates_not_gold",
        "status": (
            "one_ready_one_blocked"
            if records and blocked
            else "all_ready"
            if records
            else "all_blocked"
            if blocked
            else "no_candidates"
        ),
        "candidate_families": len(records),
        "blocked_families": len(blocked),
        "records": records,
        "blocked": blocked,
        "canonical_dev_families_modified": False,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "parsed_path": _display_path(parsed_path),
            "dev_families": str(DEV_FAMILIES.resolve().relative_to(REPO_ROOT)),
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 改写两族候选包",
        "",
        f"**状态：** `{report['status']}`；候选 {report['candidate_families']} 族，阻塞 {report['blocked_families']} 族；未修改 canonical dev_families，未生成 gold。",
        "",
    ]
    for record in report["records"]:
        lines += [
            f"## {record['scenario_family_id']}（ready for gold review）",
            f"- 任务层：`{record['task_id']}`；change_axis：`{record['change_axis']}`；历史复用题：`{record['reused_history_question_id']}`",
            f"- 证据：{record['candidate_evidence_ids']}；gold 复核项目：{record['gold_review_project_id']}",
            f"- 三变体：{[v['draft_question_id'] for v in record['variants']]}",
            "",
        ]
    for item in report["blocked"]:
        lines += [
            f"## {item['family_id']}（blocked）",
            f"- 状态：`{item['status']}`；change_axis：`{item['change_axis']}`；修订项目：`{item['required_revision_project']}`",
            f"- 问题：{item['issue']['code']} — {item['issue']['detail']}",
            "",
        ]
    lines += ["## 边界", "", "候选包只包含通过结构/证据审计的改写稿，须经项目 123 gold 量表复核与后续签核后才可考虑进入试标池。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parsed", type=Path, default=DEFAULT_PARSED)
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--md-out", type=Path, default=DEFAULT_MD)
    args = parser.parse_args(argv)
    report = build_candidates(args.parsed)
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.md_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "candidate_families": report["candidate_families"], "blocked_families": report["blocked_families"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

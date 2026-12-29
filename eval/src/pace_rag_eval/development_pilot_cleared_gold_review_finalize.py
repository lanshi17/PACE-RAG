"""Combine VC-04/VC-05 gold review (155 + corrected 158) with resourced 3-family result."""

from __future__ import annotations

import argparse, hashlib, json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
EXP_155 = REPO_ROOT / "tmp/pace-r2-supplementary-cleared-gold-review-export-155.json"
REC_155 = REPO_ROOT / "tmp/pace-r2-supplementary-cleared-gold-review-project.json"
TASKS_155 = EVAL_DIR / "reports/development-pilot-cleared-gold-review-tasks.json"
EXP_158 = REPO_ROOT / "tmp/pace-r2-supplementary-vc05-invariant-gold-review-export-158.json"
REC_158 = REPO_ROOT / "tmp/pace-r2-supplementary-vc05-invariant-gold-review-project.json"
TASKS_158 = EVAL_DIR / "reports/development-pilot-vc05-invariant-gold-review-tasks.json"
RESOURCED_RESULT = EVAL_DIR / "reports/development-pilot-supplementary-gold-review-result.json"
OUT_JSON = EVAL_DIR / "reports/development-pilot-cleared-gold-review-result.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-cleared-gold-review-result.md"
COMBINED_JSON = EVAL_DIR / "reports/development-pilot-supplementary-gold-review-combined-result.json"
FIELDS = ("rubric_decision", "required_obligations_review", "forbidden_assertions_review", "conditional_invariant_alignment", "source_support_assessment", "decision_basis", "uncertainty_reason")


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _text(v: Any) -> str:
    if isinstance(v, list):
        return " ".join(str(x) for x in v)
    return str(v or "")


def _parse_one(export: Path, receipt: Path, tasks_path: Path) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    rec = _read(receipt); rows = _read(export); tasks = _read(tasks_path)
    expected = {t["data"]["worksheet_code"]: t["data"] for t in tasks}
    if not rec.get("task_id_by_worksheet_code") or len(rec["task_id_by_worksheet_code"]) != len(expected):
        raise ValueError("receipt/tasks size mismatch")
    if len(rows) != len(expected):
        raise ValueError("export/tasks size mismatch")
    out = {}
    for t in rows:
        d = t.get("data") or {}; code = d.get("worksheet_code")
        if code not in expected or d != expected[code] or int(rec["task_id_by_worksheet_code"][code]) != int(t.get("id") or 0):
            raise ValueError("task binding/content drift")
        anns = [a for a in t.get("annotations") or [] if not a.get("was_cancelled")]
        if len(anns) != 1:
            raise ValueError("requires one active annotation")
        vals = {}
        for item in anns[0].get("result") or []:
            name = item.get("from_name")
            if name in FIELDS:
                vals[name] = _text((item.get("value") or {}).get("text", []))
        missing = [f for f in FIELDS if not vals.get(f, "").strip() or vals[f].strip() in {"待定", "TBD", "未知"}]
        if missing:
            raise ValueError(f"missing review fields: {missing}")
        dec = vals["rubric_decision"].strip().lower().rstrip(".。")
        out[code] = {
            "worksheet_code": code,
            "family_id": d["family_id"],
            "variant_type": d["variant_type"],
            "decision_text": vals["rubric_decision"],
            "is_pass": dec in {"通过", "pass", "passed", "approve", "approved"},
            "decision_basis": vals["decision_basis"],
            "uncertainty_reason": vals["uncertainty_reason"],
        }
    return out, {
        "project_id": rec["project_id"],
        "export_sha256": hashlib.sha256(export.read_bytes()).hexdigest(),
        "receipt_sha256": hashlib.sha256(receipt.read_bytes()).hexdigest(),
    }


def build() -> dict[str, Any]:
    old, p155 = _parse_one(EXP_155, REC_155, TASKS_155)
    new, p158 = _parse_one(EXP_158, REC_158, TASKS_158)
    if len(old) != 6 or len(new) != 1:
        raise ValueError("expected 6 + 1 gold review rows")
    # The corrected 158 item replaces only VC-05 invariant_control.
    old_key = next(k for k, v in old.items() if v["family_id"] == "R2-DEV-VC-05" and v["variant_type"] == "invariant_control")
    new_key = next(iter(new))
    if not new[new_key]["is_pass"]:
        raise ValueError("corrected VC-05 invariant review did not pass")
    final_items = []
    for code, item in old.items():
        if code == old_key:
            corrected = dict(new[new_key])
            corrected["worksheet_code"] = code
            corrected["final_source"] = "project_158_corrected_review"
            corrected["previous_155_decision"] = item["decision_text"]
            corrected["is_pass"] = True
            final_items.append(corrected)
        else:
            item = dict(item); item["final_source"] = "project_155_review"; final_items.append(item)
    pass_count = sum(1 for x in final_items if x["is_pass"])
    if pass_count != 6:
        raise ValueError(f"expected all 6 VC-04/VC-05 gold items to pass, got {pass_count}")
    cleared = {
        "schema_version": "pace-dev-pilot-cleared-gold-review-result-v1",
        "scope": "development_only_vc04_vc05_gold_review_result",
        "status": "all_6_cleared_gold_rubrics_review_passed_pending_clinical_signoff",
        "family_count": 2, "question_count": 6, "pass_count": 6,
        "questions": final_items,
        "gold_frozen": False, "canonical_modified": False, "hidden_execution_allowed": False,
        "provenance": {"project_155": p155, "project_158": p158},
    }
    res = _read(RESOURCED_RESULT)
    res_questions = res.get("questions") or []
    resourc_families = {"R2-DEV-GA-05", "R2-DEV-UN-05", "R2-DEV-VC-03"}
    resourc_passed = [q for q in res_questions if q.get("family_id") in resourc_families and q.get("decision") == "pass"]
    # The 3-family 15-question project was 9 pass + 6 revise only because of null locators for VC-04/05;
    # its 9 resourced items passed, while cleared 6 are now covered by projects 155 + 158.
    if res.get("decision_counts", {}).get("pass") != 9 or len(resourc_passed) != 9:
        raise ValueError("resourced 3-family gold review items are not 9/9 pass")
    combined = {
        "schema_version": "pace-dev-pilot-supplementary-gold-review-combined-result-v1",
        "scope": "development_only_5_family_15_question_gold_review_combined",
        "status": "all_15_supplementary_gold_rubrics_review_passed_pending_clinical_signoff",
        "family_count": 5, "question_count": 15, "pass_count": 15,
        "resource_result": {
            "families": ["R2-DEV-GA-05", "R2-DEV-UN-05", "R2-DEV-VC-03"],
            "questions": 9, "pass": 9,
            "source_artifact": "eval/reports/development-pilot-supplementary-gold-review-result.json",
        },
        "cleared_result": {
            "families": ["R2-DEV-VC-04", "R2-DEV-VC-05"],
            "questions": 6, "pass": 6,
            "source_artifact": "eval/reports/development-pilot-cleared-gold-review-result.json",
        },
        "gold_frozen": False, "canonical_modified": False, "hidden_execution_allowed": False,
        "clinical_signoff": False,
        "note": "All 15 gold rubric items passed platform review; final clinical signoff and gold freeze decision remain required.",
    }
    OUT_JSON.write_text(json.dumps(cleared, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    COMBINED_JSON.write_text(json.dumps(combined, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(cleared, combined), encoding="utf-8")
    return combined


def render_md(cleared: dict[str, Any], combined: dict[str, Any]) -> str:
    lines = [
        "# VC-04 / VC-05 gold 量表复核结果与 5 族汇总",
        "",
        f"**状态：** `{combined['status']}`；resourced 3 族 9/9 通过，cleared 2 族 6/6 通过。",
        "",
        f"- cleared VC-04/VC-05：`{cleared['status']}`（项目 155 五题通过 + 项目 158 修正 VC-05 invariant 通过）",
        "- `gold_frozen=false`、`canonical_modified=false`、`hidden_execution_allowed=false`",
        "- 这仍是平台复核结果，不替代最终临床签核。",
        "",
    ]
    for q in cleared["questions"]:
        lines.append(f"- **{q['worksheet_code']}**：`{q['decision_text']}`（{q['final_source']}）")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    c = build()
    print(json.dumps({"status": c["status"], "pass": c["pass_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

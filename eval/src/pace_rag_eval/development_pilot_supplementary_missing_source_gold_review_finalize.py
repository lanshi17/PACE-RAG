"""Finalize VC-08/VC-09 missing-source gold review (project 170)."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
DRAFT = R / "development-pilot-supplementary-missing-source-gold-draft-v1.json"
EXPORT = REPO_ROOT / "tmp/pace-r2-supplementary-missing-source-gold-review-export-170.json"
RECEIPT = REPO_ROOT / "tmp/pace-r2-supplementary-missing-source-gold-review-project.json"
OUT_JSON = R / "development-pilot-supplementary-missing-source-gold-review-result.json"
OUT_MD = R / "development-pilot-supplementary-missing-source-gold-review-result.md"
FIELDS = (
    "rubric_decision",
    "required_obligations_review",
    "forbidden_assertions_review",
    "conditional_invariant_alignment",
    "source_support_assessment",
    "decision_basis",
    "uncertainty_reason",
)


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _text(value: Any) -> str:
    if isinstance(value, list):
        return " ".join(str(x) for x in value)
    return str(value or "")


def build() -> dict[str, Any]:
    draft = _read(DRAFT)
    receipt = _read(RECEIPT)
    rows = _read(EXPORT)
    if receipt.get("tasks") != 6 or len(receipt.get("task_id_by_worksheet_code") or {}) != 6:
        raise ValueError("receipt mismatch")
    if len(rows) != 6:
        raise ValueError("export mismatch")
    by_code = {}
    for task in rows:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if int(receipt["task_id_by_worksheet_code"][code]) != int(task.get("id") or 0):
            raise ValueError("task binding mismatch")
        anns = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
        if len(anns) != 1:
            raise ValueError("requires one active annotation")
        vals = {}
        for item in anns[0].get("result") or []:
            if item.get("from_name") in FIELDS:
                vals[item["from_name"]] = _text((item.get("value") or {}).get("text", [])).strip()
        missing = [f for f in FIELDS if not vals.get(f)]
        if missing:
            raise ValueError(f"missing review fields: {missing}")
        by_code[code] = vals
    results = []
    passed = 0
    for q in draft["questions"]:
        fid = q["family_id"]
        code = f"rw-goldmiss-{fid.lower().replace('r2-dev-', '')}-{q['variant_type']}-01"
        vals = by_code.get(code)
        if vals is None:
            raise ValueError(f"missing review for {code}")
        ok = vals["rubric_decision"].strip().lower().rstrip(".。") in {"通过", "pass", "passed", "approve", "approved"}
        passed += int(ok)
        results.append({
            "family_id": fid,
            "variant_type": q["variant_type"],
            "draft_question_id": q["draft_question_id"],
            "worksheet_code": code,
            "coverage_dimension": q.get("coverage_dimension"),
            "decision": "pass" if ok else "revise",
            "decision_text": vals["rubric_decision"],
            "decision_basis": vals["decision_basis"],
            "uncertainty_reason": vals["uncertainty_reason"],
        })
    result = {
        "schema_version": "pace-dev-pilot-supplementary-missing-source-gold-review-result-v1",
        "scope": "development_only_vc08_vc09_missing_source_gold_review_result",
        "status": "all_6_missing_source_gold_rubrics_review_passed_pending_clinical_signoff" if passed == 6 else "missing_source_gold_review_incomplete",
        "family_count": 2,
        "question_count": 6,
        "pass_count": passed,
        "pending": [f"{q['family_id']}/{q['variant_type']}" for q in results if q["decision"] != "pass"],
        "questions": results,
        "gold_frozen": False,
        "canonical_modified": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "project_id": receipt["project_id"],
            "export_sha256": hashlib.sha256(EXPORT.read_bytes()).hexdigest(),
            "receipt_sha256": hashlib.sha256(RECEIPT.read_bytes()).hexdigest(),
            "draft_sha256": hashlib.sha256(DRAFT.read_bytes()).hexdigest(),
        },
    }
    return result


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# VC-08 / VC-09 缺源行为 gold 量表复核结果",
        "",
        f"**状态：** `{r['status']}`（{r['pass_count']}/{r['question_count']} 通过）。",
        "",
        "- 复核项目：170；平台模型辅助复核，非独立人类临床签核。",
        "- `gold_frozen=false`、`canonical_modified=false`、`hidden_execution_allowed=false`。",
        "",
    ]
    for q in r["questions"]:
        lines.append(f"- **{q['family_id']} / {q['variant_type']}**：`{q['decision_text']}`（{q['decision']}）")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({"status": r["status"], "pass": r["pass_count"], "family_count": r["family_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

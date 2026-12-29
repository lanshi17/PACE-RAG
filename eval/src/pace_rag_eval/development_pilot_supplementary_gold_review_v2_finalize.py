"""Combine projects 161 + 162 + 163 into the final 13-family gold-review result."""

from __future__ import annotations

import argparse, hashlib, json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
DRAFT = R / "development-pilot-supplementary-gold-draft-v2.json"
OUT_JSON = R / "development-pilot-supplementary-gold-review-v2-result.json"
OUT_MD = R / "development-pilot-supplementary-gold-review-v2-result.md"
COMBINED = R / "development-pilot-supplementary-gold-review-all-result.json"
FIELDS = ("rubric_decision", "required_obligations_review", "forbidden_assertions_review", "conditional_invariant_alignment", "source_support_assessment", "decision_basis", "uncertainty_reason")
SOURCES = {
    "161": {
        "export": REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-v2-export-161.json",
        "receipt": REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-v2-project.json",
        "schema": "pace-dev-pilot-supplementary-gold-review-v2-upload-v1",
        "tasks": 39,
    },
    "162": {
        "export": REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-v2-fix-export-162.json",
        "receipt": REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-v2-fix-project.json",
        "schema": "pace-dev-pilot-supplementary-gold-review-v2-fix-upload-v1",
        "tasks": 10,
    },
    "163": {
        "export": REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-v2-fix2-export-163.json",
        "receipt": REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-v2-fix2-project.json",
        "schema": "pace-dev-pilot-supplementary-gold-review-v2-fix2-upload-v1",
        "tasks": 1,
    },
}
PREV = EVAL_DIR / "reports/development-pilot-supplementary-gold-review-combined-result.json"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _text(v: Any) -> str:
    if isinstance(v, list):
        return " ".join(str(x) for x in v)
    return str(v or "")


def _load(exp: Path, rec: Path, schema: str, n: int) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, Any]]:
    rec_d = _read(rec)
    if rec_d.get("schema_version") != schema or rec_d.get("tasks") != n or len(rec_d.get("task_id_by_worksheet_code") or {}) != n:
        raise ValueError("receipt schema/tasks mismatch")
    rows = _read(exp)
    if len(rows) != n:
        raise ValueError("export rows mismatch")
    out = {}
    for t in rows:
        d = t.get("data") or {}; code = d.get("worksheet_code")
        if int(rec_d["task_id_by_worksheet_code"][code]) != int(t.get("id") or 0):
            raise ValueError("task binding mismatch")
        anns = [a for a in t.get("annotations") or [] if not a.get("was_cancelled")]
        if len(anns) != 1:
            raise ValueError("requires one active annotation")
        vals = {}
        for item in anns[0].get("result") or []:
            if item.get("from_name") in FIELDS:
                vals[item["from_name"]] = _text((item.get("value") or {}).get("text", [])).strip()
        missing = [f for f in FIELDS if not vals.get(f) or vals[f] in {"TBD", "待定", "未知"}]
        if missing:
            raise ValueError(f"missing fields {missing}")
        out[(d["family_id"], d["variant_type"])] = {
            "worksheet_code": code, "decision_text": vals["rubric_decision"],
            "decision_basis": vals["decision_basis"], "uncertainty_reason": vals["uncertainty_reason"],
        }
    return out, {"project_id": rec_d["project_id"], "export_sha256": hashlib.sha256(exp.read_bytes()).hexdigest(), "receipt_sha256": hashlib.sha256(rec.read_bytes()).hexdigest()}


def build() -> dict[str, Any]:
    draft = _read(DRAFT)
    keys = {(q["family_id"], q["variant_type"]) for q in draft["questions"]}
    if len(keys) != 39:
        raise ValueError("expected 39 draft questions")
    merged = {}
    prov = {}
    for tag, cfg in SOURCES.items():
        rows, p = _load(cfg["export"], cfg["receipt"], cfg["schema"], cfg["tasks"])
        prov[tag] = p
        for k, v in rows.items():
            if k in merged:
                # later corrections replace earlier reviews
                merged[k] = {**v, "superseded_decision": merged[k]["decision_text"], "source_project": tag}
            else:
                merged[k] = {**v, "source_project": tag}
    if set(merged) != keys:
        raise ValueError("gold review keys mismatch draft")
    passed = 0; pending = []
    results = []
    for q in draft["questions"]:
        k = (q["family_id"], q["variant_type"])
        item = merged[k]
        is_pass = item["decision_text"].strip().lower().rstrip(".。") in {"通过", "pass", "passed", "approve", "approved"}
        if is_pass:
            passed += 1
        else:
            pending.append(f"{k[0]}/{k[1]}")
        results.append({
            "family_id": k[0], "variant_type": k[1], "draft_question_id": q["draft_question_id"],
            "coverage_dimension": q.get("coverage_dimension"),
            "decision": "pass" if is_pass else "revise",
            "decision_text": item["decision_text"],
            "source_project": item["source_project"],
            "decision_basis": item["decision_basis"],
            "uncertainty_reason": item["uncertainty_reason"],
        })
    status = (
        "all_39_gold_rubrics_review_passed_pending_clinical_signoff"
        if passed == 39 else "gold_review_incomplete"
    )
    result = {
        "schema_version": "pace-dev-pilot-supplementary-gold-review-v2-result",
        "scope": "development_only_13_family_39_question_gold_review_result",
        "status": status, "family_count": 13, "question_count": 39,
        "pass_count": passed, "pending": pending,
        "questions": results,
        "gold_frozen": False, "canonical_modified": False, "hidden_execution_allowed": False,
        "provenance": prov,
    }
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    prev = _read(PREV) if PREV.is_file() else {}
    total_q = passed + (prev.get("pass_count", 0) if isinstance(prev, dict) else 0)
    combined = {
        "schema_version": "pace-dev-pilot-supplementary-gold-review-all-result-v1",
        "scope": "development_only_all_supplementary_gold_reviews_combined",
        "status": "all_18_families_54_questions_gold_reviewed" if total_q == 54 else "gold_review_partial",
        "family_count": 18, "question_count": 54, "pass_count": total_q,
        "groups": {
            "family_5": prev.get("status") if isinstance(prev, dict) else None,
            "family_13": status,
        },
        "gold_frozen": False, "canonical_modified": False, "hidden_execution_allowed": False, "clinical_signoff": False,
        "note": "All gold rubric review projects passed; final clinical signoff and gold freeze decision remain required.",
    }
    COMBINED.write_text(json.dumps(combined, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(result, combined), encoding="utf-8")
    return combined


def render_md(r: dict[str, Any], c: dict[str, Any]) -> str:
    lines = [
        "# 13 族 39 题 gold 复核汇总",
        "",
        f"**状态：** `{r['status']}`；13 族 / 39 题通过 {r['pass_count']} 题。",
        f"合并 5 族 15 题后：`{c['status']}`（{c['pass_count']}/{c['question_count']}）。",
        "",
        "- 161/162/163 的最终有效决定按项目顺序合并：162 覆盖 161 的补正题，163 覆盖 VC-06 invariant。",
        "- `gold_frozen=false`、`canonical_modified=false`、`hidden_execution_allowed=false`；不替代最终临床签核。",
        "",
    ]
    for q in r["questions"]:
        lines.append(f"- **{q['family_id']} / {q['variant_type']}**：`{q['decision_text']}`（project {q['source_project']}）")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    c = build()
    print(json.dumps({"status": c["status"], "pass": c["pass_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

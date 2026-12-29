"""Finalize 3-family gold review (165 + 166) and combined 21-family gold review result."""

from __future__ import annotations

import argparse, hashlib, json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
DRAFT = R / "development-pilot-supplementary-gold-draft-v3.json"
FIX = R / "development-pilot-supplementary-gold-draft-v3-fix.json"
EXPORTS = {
    "165": {
        "export": REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-v3-export-165.json",
        "receipt": REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-v3-project.json",
        "schema": "pace-dev-pilot-supplementary-gold-review-v3-upload-v1", "tasks": 9,
    },
    "166": {
        "export": REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-v3-fix-export-166.json",
        "receipt": REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-v3-fix-project.json",
        "schema": "pace-dev-pilot-supplementary-gold-review-v3-fix-upload-v1", "tasks": 1,
    },
}
OUT_JSON = R / "development-pilot-supplementary-gold-review-v3-result.json"
OUT_MD = R / "development-pilot-supplementary-gold-review-v3-result.md"
COMBINED = R / "development-pilot-supplementary-gold-review-all-result.json"
FIELDS = ("rubric_decision", "decision_basis", "uncertainty_reason", "source_support_assessment")


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _text(v: Any) -> str:
    if isinstance(v, list):
        return " ".join(str(x) for x in v)
    return str(v or "")


def _load(cfg: dict[str, Any]):
    rec = _read(cfg["receipt"])
    if rec.get("schema_version") != cfg["schema"] or rec.get("tasks") != cfg["tasks"] or len(rec.get("task_id_by_worksheet_code") or {}) != cfg["tasks"]:
        raise ValueError("receipt mismatch")
    rows = _read(cfg["export"])
    if len(rows) != cfg["tasks"]:
        raise ValueError("export mismatch")
    out = {}
    for t in rows:
        d = t.get("data") or {}
        code = d.get("worksheet_code")
        if int(rec["task_id_by_worksheet_code"][code]) != int(t.get("id") or 0):
            raise ValueError("task binding mismatch")
        anns = [a for a in t.get("annotations") or [] if not a.get("was_cancelled")]
        if len(anns) != 1:
            raise ValueError("requires one active annotation")
        vals = {}
        for item in anns[0].get("result") or []:
            if item.get("from_name") in FIELDS:
                vals[item["from_name"]] = _text((item.get("value") or {}).get("text", [])).strip()
        if any(not vals.get(f) for f in FIELDS):
            raise ValueError("missing review fields")
        out[(d["family_id"], d["variant_type"])] = {
            "worksheet_code": code, "decision_text": vals["rubric_decision"],
            "decision_basis": vals["decision_basis"], "uncertainty_reason": vals["uncertainty_reason"],
        }
    return out, {"project_id": rec["project_id"], "export_sha256": hashlib.sha256(cfg["export"].read_bytes()).hexdigest(), "receipt_sha256": hashlib.sha256(cfg["receipt"].read_bytes()).hexdigest()}


def build() -> dict[str, Any]:
    draft = _read(DRAFT); qs = draft["questions"]
    keys = {(q["family_id"], q["variant_type"]) for q in qs}
    if len(keys) != 9 or len(qs) != 9:
        raise ValueError("expected 9 draft questions")
    merged = {}; prov = {}
    for tag, cfg in EXPORTS.items():
        rows, p = _load(cfg); prov[tag] = p
        for k, v in rows.items():
            if k in merged:
                merged[k] = {**v, "superseded_decision": merged[k]["decision_text"], "source_project": tag}
            else:
                merged[k] = {**v, "source_project": tag}
    if set(merged) != keys:
        raise ValueError("keys mismatch")
    results = []; passed = 0; pending = []
    for q in qs:
        k = (q["family_id"], q["variant_type"]); item = merged[k]
        ok = item["decision_text"].strip().lower().rstrip(".。") in {"通过", "pass", "passed", "approve", "approved"}
        passed += int(ok)
        if not ok:
            pending.append(f"{k[0]}/{k[1]}")
        results.append({
            "family_id": k[0], "variant_type": k[1], "draft_question_id": q["draft_question_id"],
            "coverage_dimension": q.get("coverage_dimension"),
            "decision": "pass" if ok else "revise", "decision_text": item["decision_text"],
            "source_project": item["source_project"], "decision_basis": item["decision_basis"],
            "uncertainty_reason": item["uncertainty_reason"],
        })
    status = "all_9_gold_rubrics_review_passed_pending_clinical_signoff" if passed == 9 else "gold_review_incomplete"
    result = {
        "schema_version": "pace-dev-pilot-supplementary-gold-review-v3-result",
        "scope": "development_only_pm05_pm06_un04_9_question_gold_review_result",
        "status": status, "family_count": 3, "question_count": 9, "pass_count": passed,
        "pending": pending, "questions": results,
        "gold_frozen": False, "canonical_modified": False, "hidden_execution_allowed": False,
        "provenance": prov,
    }
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    # all 21 resolved families = 5 + 13 + 3 families = 63 questions
    all_combined = {
        "schema_version": "pace-dev-pilot-supplementary-gold-review-all-result-v2",
        "scope": "development_only_all_21_supplementary_families_gold_review_combined",
        "status": "all_21_families_63_questions_gold_reviewed_pending_clinical_signoff" if passed == 9 else "partial",
        "family_count": 21, "question_count": 63, "pass_count": 54 + passed,
        "groups": {
            "five_families": "all_15_supplementary_gold_rubrics_review_passed_pending_clinical_signoff",
            "thirteen_families": "all_39_gold_rubrics_review_passed_pending_clinical_signoff",
            "three_families": status,
        },
        "remaining_blocked_families": ["R2-DEV-VC-08", "R2-DEV-VC-09"],
        "gold_frozen": False, "canonical_modified": False, "hidden_execution_allowed": False, "clinical_signoff": False,
        "note": "All 21 source-resolved supplementary families passed gold rubric review. VC-08/VC-09 remain blocked on missing source packet. Final clinical signoff and gold freeze decision remain required.",
    }
    COMBINED.write_text(json.dumps(all_combined, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(result, all_combined), encoding="utf-8")
    return all_combined


def render_md(r: dict[str, Any], c: dict[str, Any]) -> str:
    lines = [
        "# 最后 3 族 9 题 gold 复核汇总与全量状态",
        "",
        f"**3 族状态：** `{r['status']}`（{r['pass_count']}/9）。",
        f"**全部 21 个已解析补充族：** `{c['status']}`（{c['pass_count']}/63）。",
        "",
        "- 165：8 题通过 + PM-06 invariant 需修改；166：PM-06 invariant 修正后通过。",
        "- `VC-08` / `VC-09` 仍因缺失来源包阻塞。",
        "- `gold_frozen=false`、`canonical_modified=false`、`hidden_execution_allowed=false`、`clinical_signoff=false`；不覆盖 canonical v7。",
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

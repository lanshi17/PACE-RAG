"""Assemble the 23-family / 69-question supplementary gold v2 candidate.

The 21-family v1 frozen gold stays untouched.  This candidate adds the
reviewed VC-08/VC-09 missing-source questions and remains explicitly unfrozen
until clinical signoff is recorded.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R2 = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1"
R = EVAL_DIR / "reports"
V1 = R2 / "dev_pilot_supplementary_gold_v1.json"
MISSING_DRAFT = R / "development-pilot-supplementary-missing-source-gold-draft-v1.json"
MISSING_REVIEW = R / "development-pilot-supplementary-missing-source-gold-review-result.json"
OUT_JSON = R2 / "dev_pilot_supplementary_gold_v2_candidate.json"
OUT_TEMPLATE = R / "development-pilot-supplementary-signoff-v2-template.json"
OUT_SUMMARY = R / "development-pilot-supplementary-gold-v2-candidate.md"
SCHEMA = "pace-dev-pilot-supplementary-gold-v2-candidate"
QUESTION_FIELDS = (
    "draft_question_id", "family_id", "task_id", "coverage_dimension", "variant_type",
    "question", "known_conditions", "candidate_evidence_ids", "source_evidence_ids",
    "evidence_reference_kind", "applicability", "required_obligations",
    "forbidden_assertions", "conditional_change_obligations", "invariant_obligations",
    "clinical_notes", "source_locators",
)


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _canonical(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _question_digest(questions: list[dict[str, Any]]) -> str:
    fields = ("draft_question_id", "family_id", "task_id", "variant_type", "question", "known_conditions")
    return hashlib.sha256(_canonical([{k: q.get(k) for k in fields} for q in questions])).hexdigest()


def build() -> dict[str, Any]:
    v1 = _read(V1)
    draft = _read(MISSING_DRAFT)
    review = _read(MISSING_REVIEW)
    if v1.get("gold_frozen") is not True or v1.get("status") != "approved":
        raise ValueError("v1 supplementary gold must remain frozen/approved")
    if review.get("pass_count") != 6 or not str(review.get("status", "")).startswith("all_6_missing_source_gold_rubrics_review_passed"):
        raise ValueError("VC-08/VC-09 gold review has not passed 6/6")
    if len(draft.get("questions", [])) != 6:
        raise ValueError("missing-source gold draft must contain 6 questions")
    questions = []
    seen = set()
    for q in list(v1["questions"]) + list(draft["questions"]):
        key = (q["family_id"], q["variant_type"])
        if key in seen:
            raise ValueError(f"duplicate family/variant key: {key}")
        seen.add(key)
        if any(k not in q for k in QUESTION_FIELDS):
            missing = [k for k in QUESTION_FIELDS if k not in q]
            raise ValueError(f"missing fields for {key}: {missing}")
        questions.append({k: q[k] for k in QUESTION_FIELDS})
    families = sorted({q["family_id"] for q in questions})
    if len(questions) != 69 or len(families) != 23:
        raise ValueError(f"expected 23 families / 69 questions, got {len(families)} / {len(questions)}")
    digest = _question_digest(questions)
    candidate = {
        "schema_version": SCHEMA,
        "status": "23_family_69_question_candidate_pending_clinical_signoff_not_frozen",
        "scope": "development_only_supplementary_gold_v2_candidate",
        "gold_frozen": False,
        "clinical_signoff": False,
        "family_count": 23,
        "question_count": 69,
        "family_ids": families,
        "bound_question_set_sha256": digest,
        "canonical_v7_modified": False,
        "v1_frozen_gold_sha256": hashlib.sha256(V1.read_bytes()).hexdigest(),
        "v1_still_frozen": True,
        "missing_source_gold_review_status": review["status"],
        "missing_source_gold_review_project_id": (review.get("provenance") or {}).get("project_id"),
        "questions": questions,
        "hidden_execution_allowed": False,
        "provenance": {
            "v1_gold_sha256": hashlib.sha256(V1.read_bytes()).hexdigest(),
            "missing_source_draft_sha256": hashlib.sha256(MISSING_DRAFT.read_bytes()).hexdigest(),
            "missing_source_review_sha256": hashlib.sha256(MISSING_REVIEW.read_bytes()).hexdigest(),
        },
    }
    template = {
        "schema_version": "pace-dev-pilot-supplementary-signoff-v2-template",
        "status": "pending_clinical_signoff",
        "candidate_gold_file": str(OUT_JSON.relative_to(REPO_ROOT)),
        "candidate_question_set_sha256": digest,
        "required_fields": ["clinical_signoff", "signed_at", "signatory_role", "signatory_identity_recorded_in_repo", "attestation_source", "approved_question_ids"],
        "approval_scope": "Development-only supplementary gold v2 (23 families / 69 questions) including VC-08/VC-09 missing-source families. Does not authorize hidden execution or alter canonical v7.",
        "clinical_signoff": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
    }
    return {"candidate": candidate, "template": template}


def render_md(candidate: dict[str, Any], template: dict[str, Any]) -> str:
    return "\n".join([
        "# 补充开发族 gold v2 候选（23 族 / 69 题）",
        "",
        f"**状态：** `{candidate['status']}`；`gold_frozen=false`、`clinical_signoff=false`。",
        "",
        f"- v1 冻结 gold（21 族 / 63 题）保持冻结不被修改，sha256 `{candidate['v1_frozen_gold_sha256']}`。",
        f"- 新增 VC-08/VC-09 缺源行为 2 族 / 6 题：gold 复核 6/6 通过（项目 {(candidate.get('missing_source_gold_review_project_id'))}）。",
        f"- 候选问题集绑定摘要：`{candidate['bound_question_set_sha256']}`。",
        f"- 签核模板：`{template['candidate_gold_file']}` 对应 `development-pilot-supplementary-signoff-v2-template.json`。",
        "- 仍需临床签核与显式 v2 freeze 后才可替换/扩展 v1；当前 `hidden_execution_allowed=false`。",
        "",
    ])


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    out = build()
    OUT_JSON.write_text(json.dumps(out["candidate"], ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_TEMPLATE.write_text(json.dumps(out["template"], ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_SUMMARY.write_text(render_md(out["candidate"], out["template"]), encoding="utf-8")
    print(json.dumps({"status": out["candidate"]["status"], "families": out["candidate"]["family_count"], "questions": out["candidate"]["question_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

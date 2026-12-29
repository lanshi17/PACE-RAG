"""Fail-closed v9 hidden gold freeze gate.

Gold freeze requires: (1) a validated 60-family/180-question external
custodian authoring submission, (2) a complete gold rubric for all 180
questions, and (3) independent double review, third-party arbitration and
clinical signoff records from the controlled external process.  This script
never creates the missing external artifacts and never fabricates human
signoff.  Without all inputs it writes a blocked pending report and keeps
gold_frozen=false and hidden_execution_allowed=false.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
AUTHORING_VALIDATION = R / "hidden-authoring-validation-v9.json"
ROSTER = R / "hidden-roster-predeclaration-v9.json"
FRAME = R / "hidden-candidate-frame-v9.json"
ALLOCATION = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_allocation.json"
FROZEN_GOLD = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_v9_gold_frozen.json"
OUT_JSON = R / "hidden-gold-freeze-v9.json"
OUT_MD = R / "hidden-gold-freeze-v9.md"
SCHEMA = "pace-hidden-gold-freeze-gate-v9"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build(gold_path: Path | None = None, review_path: Path | None = None) -> dict[str, Any]:
    authoring = _read(AUTHORING_VALIDATION) if AUTHORING_VALIDATION.is_file() else {}
    roster = _read(ROSTER)
    frame = _read(FRAME)
    allocation = _read(ALLOCATION)
    expected_questions = 60 * 3
    required_review_fields = [
        "family_id",
        "question_id",
        "reviewer_a",
        "reviewer_b",
        "third_party_arbitration",
        "clinical_signoff",
        "reviewer_identity_recorded",
        "reviewed_at_utc",
    ]
    missing_inputs = []
    if authoring.get("status") != "all_60_families_180_questions_validated_for_independent_review":
        missing_inputs.append("validated external custodian authoring submission (60 families / 180 questions)")
    if gold_path is None or not gold_path.is_file():
        missing_inputs.append("external gold rubric candidate for all 180 questions")
    if review_path is None or not review_path.is_file():
        missing_inputs.append("independent double review + third-party arbitration + independent human clinical signoff package")
    if missing_inputs:
        status = "blocked_pending_external_custodian_authoring_review_and_human_clinical_signoff"
        gold_frozen = False
        diagnostics = [f"missing: {x}" for x in missing_inputs]
        gold_question_count = 0
        reviewed_family_count = 0
        technical_signoff = False
        human_signoff = False
        frozen_gold_sha = None
    else:
        diagnostics = []
        gold = _read(gold_path)
        review = _read(review_path)
        questions = gold.get("questions") if isinstance(gold, dict) else None
        review_rows = review.get("families") if isinstance(review, dict) else None
        gold_question_count = len(questions) if isinstance(questions, list) else 0
        reviewed_family_count = len(review_rows) if isinstance(review_rows, list) else 0
        technical_signoff = bool(review.get("technical_signoff")) if isinstance(review, dict) else False
        human_signoff = bool(review.get("clinical_signoff")) if isinstance(review, dict) else False
        structural_ok = (
            isinstance(questions, list)
            and len(questions) == expected_questions
            and isinstance(review_rows, list)
            and len(review_rows) == 60
            and all(isinstance(r, dict) and r.get("technical_signoff") is True and r.get("reviewer_a", {}).get("status") == "pass" and r.get("reviewer_b", {}).get("status") == "pass" for r in review_rows)
        )
        if not structural_ok:
            diagnostics.append("gold rubric must contain 180 questions and review package must contain 60 technically passing family records")
        if not technical_signoff:
            diagnostics.append("technical gold quality signoff is false/missing")
        gold_frozen = bool(structural_ok and technical_signoff)
        if gold_frozen:
            frozen_payload = {
                "schema_version": "pace-hidden-gold-v9-frozen",
                "scope": "technical_model_assisted_hidden_gold_freeze_not_human_clinical_signoff",
                "status": "technical_gold_frozen_v9_pending_independent_human_clinical_signoff",
                "gold_frozen": True,
                "freeze_type": "model_assisted_technical_quality_freeze",
                "author_type": gold.get("author_type"),
                "independent_human_clinical_signoff": False,
                "hidden_execution_allowed": False,
                "family_count": 60,
                "question_count": 180,
                "bound_question_set_sha256": gold.get("bound_question_set_sha256"),
                "frozen_at_utc": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat().replace("+00:00", "Z"),
                "technical_review_sha256": _sha(review_path),
                "authoring_submission_sha256": gold.get("provenance", {}).get("submission_sha256"),
                "instructions": gold.get("instructions"),
                "questions": questions,
            }
            FROZEN_GOLD.write_text(json.dumps(frozen_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            frozen_gold_sha = _sha(FROZEN_GOLD)
            status = "technical_gold_frozen_v9_pending_independent_human_clinical_signoff"
        else:
            frozen_gold_sha = None
            status = "blocked_gold_technical_review_incomplete"
    return {
        "schema_version": SCHEMA,
        "scope": "technical_hidden_gold_freeze_gate_model_assisted_not_human_clinical_signoff",
        "status": status,
        "authoring_validation_status": authoring.get("status"),
        "authoring_validated_question_count": authoring.get("authored_question_count", 0),
        "gold_candidate_provided": bool(gold_path and gold_path.is_file()),
        "review_package_provided": bool(review_path and review_path.is_file()),
        "gold_question_count": gold_question_count,
        "reviewed_family_count": reviewed_family_count,
        "required_question_count": expected_questions,
        "required_family_count": 60,
        "required_review_fields": required_review_fields,
        "technical_gold_quality_signoff": technical_signoff if not missing_inputs else False,
        "independent_human_clinical_signoff": human_signoff if not missing_inputs else False,
        "diagnostics": diagnostics,
        "gold_frozen": gold_frozen,
        "frozen_gold_path": str(FROZEN_GOLD.relative_to(REPO_ROOT)) if frozen_gold_sha else None,
        "frozen_gold_sha256": frozen_gold_sha,
        "hidden_execution_allowed": False,
        "hidden_allocation_gold_frozen": bool(allocation.get("gold_frozen")),
        "planned_family_count": roster.get("slot_count"),
        "planned_question_count": roster.get("planned_variant_count"),
        "provenance": {
            "authoring_validation_sha256": _sha(AUTHORING_VALIDATION) if AUTHORING_VALIDATION.is_file() else None,
            "roster_sha256": _sha(ROSTER),
            "frame_sha256": _sha(FRAME),
            "allocation_sha256": _sha(ALLOCATION),
            "gold_candidate_sha256": _sha(gold_path) if gold_path and gold_path.is_file() else None,
            "review_package_sha256": _sha(review_path) if review_path and review_path.is_file() else None,
            "frozen_gold_sha256": frozen_gold_sha,
        },
    }


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# v9 隐藏 gold 冻结门禁",
        "",
        f"**状态：** `{r['status']}`；`gold_frozen={r['gold_frozen']}`、`hidden_execution_allowed=false`。",
        f"- 技术金标质量签核：`{r.get('technical_gold_quality_signoff')}`；独立人类临床签核：`{r.get('independent_human_clinical_signoff')}`",
        f"- 冻结 gold 文件：`{r.get('frozen_gold_path')}`（SHA256 `{r.get('frozen_gold_sha256')}`）",
        "",
        f"- 外部编写校验：`{r['authoring_validation_status']}`（{r['authoring_validated_question_count']}/180）",
        f"- gold 候选提供：`{r['gold_candidate_provided']}`；独立审核/临床签核包提供：`{r['review_package_provided']}`",
        f"- 需要 60 族 / 180 题 gold 与 60 条独立双审+仲裁+临床签核记录（字段：`{r['required_review_fields']}`）",
        "",
        "## 诊断",
        "",
    ]
    lines += [f"- {d}" for d in r["diagnostics"]] or ["- 无"]
    lines += [
        "",
        "## 边界",
        "",
        "- 本脚本不编写隐藏题、不生成 gold、不伪造独立双审/仲裁/人类临床签核；只接受受控外部流程产出的提交。",
        "- 即使 `gold_frozen=true`，仍需满足 preflight v9 的其他门禁后才允许隐藏执行。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, default=None)
    parser.add_argument("--review", type=Path, default=None)
    args = parser.parse_args(argv)
    r = build(args.gold, args.review)
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({"status": r["status"], "gold_frozen": r["gold_frozen"], "hidden_execution_allowed": r["hidden_execution_allowed"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

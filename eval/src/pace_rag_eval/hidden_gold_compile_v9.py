"""Compile a v9 hidden gold candidate from a v9 authoring submission.

This technical compiler flattens the 60 families / 180 variants into the gold
question list and preserves source locators and gold obligations.  It does not
claim independent human clinical signoff or open hidden execution.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
DATASET = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1"
DEFAULT_SUBMISSION = DATASET / "hidden_v9_authoring_submission.json"
OUT_JSON = DATASET / "hidden_v9_gold_candidate.json"
OUT_MD = DATASET / "hidden_v9_gold_candidate.md"
FRAME = EVAL_DIR / "reports/hidden-candidate-frame-v9.json"
ROSTER = EVAL_DIR / "reports/hidden-roster-predeclaration-v9.json"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _pretty(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _bound_sha(questions: list[dict[str, Any]]) -> str:
    payload = [
        {
            "question_id": q.get("question_id"),
            "family_id": q.get("family_id"),
            "variant_type": q.get("variant_type"),
            "question": q.get("question"),
            "required_obligations": q.get("required_obligations"),
            "forbidden_assertions": q.get("forbidden_assertions"),
            "conditional_change_obligations": q.get("conditional_change_obligations"),
            "invariant_obligations": q.get("invariant_obligations"),
            "source_evidence_ids": q.get("source_evidence_ids"),
        }
        for q in questions
    ]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def build(submission_path: Path = DEFAULT_SUBMISSION) -> dict[str, Any]:
    sub = _read(submission_path)
    frame = _read(FRAME)
    roster = _read(ROSTER)
    frame_by = {r["family"]: r for r in frame["rows"]}
    families = sub.get("families") or []
    questions: list[dict[str, Any]] = []
    for fam in families:
        fid = fam["family_id"]
        row = frame_by[fid]
        for vt in ("base", "condition_change", "invariant_control"):
            v = fam["variants"][vt]
            qid = v["question_id"]
            questions.append({
                "question_id": qid,
                "draft_question_id": qid,
                "family_id": fid,
                "task_id": row["task_id"],
                "coverage_dimension": row["coverage_dimension"],
                "variant_type": vt,
                "question": v["question"],
                "known_conditions": v.get("known_conditions", {}),
                "required_obligations": v.get("required_obligations", []),
                "forbidden_assertions": v.get("forbidden_assertions", []),
                "conditional_change_obligations": v.get("conditional_change_obligations", []),
                "invariant_obligations": v.get("invariant_obligations", []),
                "applicability": v.get("applicability", {}),
                "source_evidence_ids": v.get("source_evidence_ids", list(row["candidate_sources"])),
                "source_locators": v.get("source_locators", []),
                "evidence_quotes": v.get("evidence_quotes", []),
                "source_requirement": row.get("source_requirement"),
                "clinical_notes": "Model-assisted technical gold grounded in the listed source quotes/pages; technical quality review required before freeze.",
            })
    questions.sort(key=lambda q: q["question_id"])
    if len(families) != 60 or len(questions) != 180:
        raise ValueError(f"expected 60 families / 180 questions, got {len(families)}/{len(questions)}")
    result = {
        "schema_version": "pace-hidden-gold-candidate-v9",
        "scope": "v9_hidden_gold_candidate_technical_model_assisted_not_human_clinical_signoff",
        "status": "model_assisted_technical_gold_candidate_pending_review_and_freeze",
        "author_type": "model_assisted_technical_author",
        "independent_human_clinical_signoff": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "family_count": 60,
        "question_count": 180,
        "bound_question_set_sha256": _bound_sha(questions),
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "instructions": {
            "applicability": "Applicable / Inapplicable / Unknown per source_id",
            "required_obligations": "facts and limits the answer must contain",
            "forbidden_assertions": "assertions the answer must not make",
            "conditional_change_obligations": "changed conditions/obligations for condition_change",
            "invariant_obligations": "unchanged requirements for invariant_control",
            "freeze_policy": "technical gold freeze is model-assisted; independent human clinical signoff remains false",
        },
        "questions": questions,
        "provenance": {
            "submission_sha256": hashlib.sha256(submission_path.read_bytes()).hexdigest(),
            "frame_sha256": hashlib.sha256(FRAME.read_bytes()).hexdigest(),
            "roster_sha256": hashlib.sha256(ROSTER.read_bytes()).hexdigest(),
        },
    }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--submission", type=Path, default=DEFAULT_SUBMISSION)
    args = parser.parse_args(argv)
    r = build(args.submission)
    OUT_JSON.write_text(_pretty(r), encoding="utf-8")
    lines = [
        "# v9 隐藏 gold 候选（模型辅助技术编写）",
        "",
        f"**状态：** `{r['status']}`；{r['family_count']} 族 / {r['question_count']} 题；`gold_frozen=false`、`hidden_execution_allowed=false`。",
        f"- 绑定题目集 SHA256：`{r['bound_question_set_sha256']}`",
        f"- 作者类型：`{r['author_type']}`；独立人类临床签核：`{r['independent_human_clinical_signoff']}`",
        "",
        "说明：本候选的 gold 依据逐题 source_locators 与 required/forbidden obligations 技术化编写；须经技术质量复核后冻结。",
        "",
    ]
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"status": r["status"], "questions": r["question_count"], "bound_sha": r["bound_question_set_sha256"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

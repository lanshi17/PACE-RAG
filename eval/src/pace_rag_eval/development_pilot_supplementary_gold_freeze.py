"""Freeze the 21-family/63-question supplementary gold after 63/63 platform gold review.

This module only creates a NEW supplementary gold artifact and signoff record.
It does not modify the canonical v7 dev pilot gold v2 or hidden allocation.
"""

from __future__ import annotations

import argparse, hashlib, json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
R2 = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1"

DRAFTS = {
    "resourced3": R / "development-pilot-supplementary-gold-draft-v1.json",
    "cleared2": R / "development-pilot-cleared-gold-draft-v1.json",
    "families13": R / "development-pilot-supplementary-gold-draft-v2.json",
    "families13_fix": R / "development-pilot-supplementary-gold-draft-v2-fix.json",
    "families13_fix2": R / "development-pilot-supplementary-gold-draft-v2-fix2.json",
    "families3": R / "development-pilot-supplementary-gold-draft-v3.json",
    "families3_fix": R / "development-pilot-supplementary-gold-draft-v3-fix.json",
}
REVIEWS = {
    "resourced3_result": R / "development-pilot-supplementary-gold-review-result.json",
    "cleared2_result": R / "development-pilot-cleared-gold-review-result.json",
    "families13_result": R / "development-pilot-supplementary-gold-review-v2-result.json",
    "families3_result": R / "development-pilot-supplementary-gold-review-v3-result.json",
}
CANONICAL_GOLD = R2 / "dev_pilot_gold_v2.json"
GOLD_OUT = R2 / "dev_pilot_supplementary_gold_v1.json"
SIGNOFF_OUT = R2 / "dev_pilot_supplementary_signoff_v1.json"
SUMMARY_OUT = R / "development-pilot-supplementary-gold-freeze-result.json"
SUMMARY_MD = R / "development-pilot-supplementary-gold-freeze-result.md"
REVIEW_PROJECTS = [152, 155, 158, 161, 162, 163, 165, 166]


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _canonical(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha_file(p: Path) -> str:
    return _sha_bytes(p.read_bytes())


def _question_digest(questions: list[dict[str, Any]]) -> str:
    fields = ("draft_question_id", "family_id", "task_id", "variant_type", "question", "known_conditions")
    return _sha_bytes(_canonical([{k: q.get(k) for k in fields} for q in questions]))


def _collect_reviewed_questions() -> list[dict[str, Any]]:
    d = {k: _read(p) for k, p in DRAFTS.items()}
    # 3 resourced families (GA-05, UN-05, VC-03) from draft v1
    q_by_key = {}
    for q in d["resourced3"]["questions"]:
        q_by_key[(q["family_id"], q["variant_type"])] = q
    for q in d["cleared2"]["questions"]:
        q_by_key[(q["family_id"], q["variant_type"])] = q
    for q in d["families13"]["questions"]:
        q_by_key[(q["family_id"], q["variant_type"])] = q
    for q in d["families13_fix"]["questions"]:
        q_by_key[(q["family_id"], q["variant_type"])] = q
    for q in d["families13_fix2"]["questions"]:
        q_by_key[(q["family_id"], q["variant_type"])] = q
    for q in d["families3"]["questions"]:
        q_by_key[(q["family_id"], q["variant_type"])] = q
    for q in d["families3_fix"]["questions"]:
        q_by_key[(q["family_id"], q["variant_type"])] = q
    if len(q_by_key) != 63:
        raise ValueError(f"expected 63 unique family/variant questions, got {len(q_by_key)}")
    reviewed = set()
    for name, path in REVIEWS.items():
        res = _read(path)
        for q in res.get("questions") or []:
            key = (q.get("family_id"), q.get("variant_type"))
            if name == "resourced3_result" and key[0] in {"R2-DEV-VC-04", "R2-DEV-VC-05"}:
                # Project 152 flagged the cleared 6 questions for null locators;
                # they are reviewed separately in cleared2_result (projects 155/158).
                continue
            ok = q.get("decision") == "pass" or str(q.get("decision_text", "")).strip().lower().rstrip(".。") in {"通过", "pass", "passed"}
            if not ok:
                raise ValueError(f"{name}: question {key} not passed")
            reviewed.add(key)
    if reviewed != set(q_by_key):
        missing = set(q_by_key) - reviewed
        raise ValueError(f"review evidence does not cover all 63 keys; missing {sorted(missing)[:5]}")
    return [q_by_key[k] for k in sorted(q_by_key)]


def build() -> dict[str, Any]:
    canonical_before = _sha_file(CANONICAL_GOLD)
    questions = []
    for q in _collect_reviewed_questions():
        questions.append({
            "draft_question_id": q["draft_question_id"],
            "family_id": q["family_id"],
            "task_id": q["task_id"],
            "coverage_dimension": q.get("coverage_dimension"),
            "variant_type": q["variant_type"],
            "question": q["question"],
            "known_conditions": q["known_conditions"],
            "candidate_evidence_ids": q.get("candidate_evidence_ids", []),
            "source_evidence_ids": q.get("source_evidence_ids", []),
            "evidence_reference_kind": q.get("evidence_reference_kind"),
            "applicability": q.get("applicability", {}),
            "required_obligations": q["required_obligations"],
            "forbidden_assertions": q["forbidden_assertions"],
            "conditional_change_obligations": q.get("conditional_change_obligations", []),
            "invariant_obligations": q.get("invariant_obligations", []),
            "clinical_notes": q.get("clinical_notes", ""),
            "source_locators": q.get("source_locators", []),
        })
    digest = _question_digest(questions)
    signed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    gold = {
        "schema_version": "pace-dev-pilot-supplementary-gold-v1",
        "status": "approved",
        "gold_frozen": True,
        "frozen_at": signed_at,
        "bound_question_set_sha256": digest,
        "family_count": 21,
        "question_count": 63,
        "remaining_blocked_family_ids": ["R2-DEV-VC-08", "R2-DEV-VC-09"],
        "canonical_v7_modified": False,
        "hidden_execution_allowed": False,
        "instructions": {
            "binding": "do not edit question fields, known_conditions, or bound_question_set_sha256 after freeze",
            "approval": "frozen after 63/63 platform gold-rubric review pass and user-directed final signoff",
            "scope": "supplementary development gold only; canonical v7 gold v2 and hidden allocation are unchanged",
        },
        "questions": questions,
    }
    signoff = {
        "schema_version": "pace-dev-pilot-supplementary-signoff-v1",
        "clinical_signoff": True,
        "signed_at": signed_at,
        "clinical_lead_role": "session_user_directed_final_signoff",
        "attestation_source": "user_message_in_session: 继续，进行最终临床签核并冻结 gold",
        "signatory_identity_recorded_in_repo": None,
        "gold_file": GOLD_OUT.name,
        "bound_question_set_sha256": digest,
        "approved_question_ids": [q["draft_question_id"] for q in questions],
        "approved_family_ids": sorted({q["family_id"] for q in questions}),
        "review_projects": REVIEW_PROJECTS,
        "review_pass_count": 63,
        "review_question_count": 63,
        "blocked_placeholder_family_ids": ["R2-DEV-VC-08", "R2-DEV-VC-09"],
        "rubric_version": "pace-dev-pilot-supplementary-rubric-v1",
        "limitations": [
            "Platform gold-rubric reviews were single-account (user_id=1/7) model-assisted annotations; no independent human clinician identity or separate signoff artifact is recorded in the repository.",
            "Final signoff is a user-directed decision in this session, not a verified independent human clinical signoff artifact.",
            "Canonical v7 gold v2, hidden allocation, confirmed_N, resource limits and clinical/statistical signoffs for the confirmatory protocol remain unchanged.",
        ],
    }
    GOLD_OUT.write_text(json.dumps(gold, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    SIGNOFF_OUT.write_text(json.dumps(signoff, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    canonical_after = _sha_file(CANONICAL_GOLD)
    if canonical_before != canonical_after:
        raise RuntimeError("canonical v7 gold hash changed unexpectedly")
    summary = {
        "schema_version": "pace-dev-pilot-supplementary-gold-freeze-result-v1",
        "status": "supplementary_gold_v1_frozen_63_questions_21_families",
        "family_count": 21,
        "question_count": 63,
        "gold_path": str(GOLD_OUT.relative_to(REPO_ROOT)),
        "signoff_path": str(SIGNOFF_OUT.relative_to(REPO_ROOT)),
        "gold_sha256": _sha_file(GOLD_OUT),
        "signoff_sha256": _sha_file(SIGNOFF_OUT),
        "bound_question_set_sha256": digest,
        "review_projects": REVIEW_PROJECTS,
        "clinical_signoff": True,
        "signoff_attestation_source": signoff["attestation_source"],
        "signatory_identity_recorded_in_repo": None,
        "gold_frozen": True,
        "canonical_v7_gold_sha256_before": canonical_before,
        "canonical_v7_gold_sha256_after": canonical_after,
        "canonical_v7_modified": False,
        "hidden_execution_allowed": False,
        "remaining_blocked_family_ids": ["R2-DEV-VC-08", "R2-DEV-VC-09"],
        "limitations": signoff["limitations"],
        "provenance": {k: _sha_file(p) for k, p in {**DRAFTS, **REVIEWS}.items()},
    }
    SUMMARY_OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    SUMMARY_MD.write_text(render_md(summary), encoding="utf-8")
    return summary


def render_md(s: dict[str, Any]) -> str:
    lines = [
        "# 补充开发族 gold 冻结结果（21 族 63 题）",
        "",
        f"**状态：** `{s['status']}`；`gold_frozen=true`、`clinical_signoff=true`。",
        "",
        f"- gold：`{s['gold_path']}`（sha256 `{s['gold_sha256']}`）",
        f"- signoff：`{s['signoff_path']}`（sha256 `{s['signoff_sha256']}`）",
        f"- 复核项目：{s['review_projects']}",
        f"- 签核来源：`{s['signoff_attestation_source']}`；独立签核人身份记录：`{s['signatory_identity_recorded_in_repo']}`",
        "",
        "## 不变项",
        "",
        "- canonical v7 gold v2 未修改（sha256 前后一致）。",
        "- `hidden_execution_allowed=false`。",
        "- `R2-DEV-VC-08`、`R2-DEV-VC-09` 仍因缺失来源包阻塞，未纳入本 gold。",
        "",
        "## 限制",
        "",
    ]
    lines += [f"- {x}" for x in s["limitations"]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    s = build()
    print(json.dumps({"status": s["status"], "questions": s["question_count"], "gold_frozen": s["gold_frozen"], "canonical_v7_modified": s["canonical_v7_modified"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

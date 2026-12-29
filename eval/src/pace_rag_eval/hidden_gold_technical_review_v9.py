"""Technical quality review package builder for the v9 hidden gold candidate.

Runs two reproducible technical review passes (evidence grounding and gold
schema/variant coverage) over the 60 families / 180 questions.  This is a
model-assisted technical review, not independent human clinical signoff.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pace_rag_eval.hidden_authoring_validate_v9 import validate as validate_authoring
from pace_rag_eval.hidden_candidate_frame_exposure_lock_v9 import build_exposure

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
DATASET = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1"
SUBMISSION = DATASET / "hidden_v9_authoring_submission.json"
GOLD = DATASET / "hidden_v9_gold_candidate.json"
OUT_JSON = DATASET / "hidden_v9_technical_review.json"
OUT_MD = DATASET / "hidden_v9_technical_review.md"
FRAME = EVAL_DIR / "reports/hidden-candidate-frame-v9.json"
V9_DIR = EVAL_DIR / "src/benchmark/data/corpus_expansion_v2"
V9_MANIFEST = V9_DIR / "corpus_manifest.json"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _norm(text: str) -> str:
    text = text.replace("ﬁ", "fi").replace("ﬂ", "fl").replace("ﬀ", "ff")
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "-" and i + 1 < len(text) and text[i + 1] in "\r\n":
            if out and out[-1] == " ":
                out.pop()
            j = i + 1
            while j < len(text) and text[j].isspace():
                j += 1
            i = j
            continue
        if ch.isspace():
            j = i + 1
            while j < len(text) and text[j].isspace():
                j += 1
            out.append(" ")
            i = j
            continue
        out.append(ch)
        i += 1
    return "".join(out).strip().lower()


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build() -> dict[str, Any]:
    sub = _read(SUBMISSION)
    gold = _read(GOLD)
    frame = _read(FRAME)
    manifest = _read(V9_MANIFEST)
    frame_by = {r["family"]: r for r in frame["rows"]}
    docs = {d["source_id"]: d for d in manifest["documents"] if d.get("status") == "ok"}
    source_text: dict[str, str] = {}
    for sid, d in docs.items():
        source_text[sid] = _norm((V9_DIR / d["input_file"]).read_text(encoding="utf-8", errors="ignore"))
    authoring = validate_authoring(SUBMISSION)
    exposure = build_exposure()
    exposed_keys = exposure["keys"]
    questions = gold.get("questions", [])
    by_family: dict[str, list[dict[str, Any]]] = {}
    for q in questions:
        by_family.setdefault(q["family_id"], []).append(q)
    all_texts: dict[str, str] = {}
    family_reviews = []
    all_pass = True
    for fid in sorted(frame_by):
        row = frame_by[fid]
        fam_qs = sorted(by_family.get(fid, []), key=lambda q: q["question_id"])
        qids = [q["question_id"] for q in fam_qs]
        evidence_checks = {
            "three_variants_present": len(fam_qs) == 3,
            "question_ids_unique": len(set(qids)) == 3,
            "all_locator_sources_in_allowed_set": all(set(q.get("source_evidence_ids", [])) == set(row["candidate_sources"]) for q in fam_qs),
            "all_locator_quotes_present_in_source": True,
            "all_locator_pages_present": True,
            "conflict_pair_covers_both_sources": True,
            "question_texts_unique_globally": True,
        }
        coverage_checks = {
            "required_obligations_ge_3": True,
            "forbidden_assertions_ge_2": True,
            "condition_change_obligations_present": True,
            "invariant_obligations_present": True,
            "variant_questions_distinct": True,
            "no_exposure_text_collision": True,
            "known_conditions_present": True,
        }
        diagnostics = []
        for q in fam_qs:
            qt = str(q.get("question", ""))
            tk = "text:" + hashlib.sha256("".join(qt.split()).lower().encode()).hexdigest()
            if tk in exposed_keys or tk in all_texts:
                evidence_checks["question_texts_unique_globally"] = False
                coverage_checks["no_exposure_text_collision"] = False
                diagnostics.append(f"{q['question_id']}: exposure/duplicate question text collision")
            all_texts[tk] = q["question_id"]
            if len(q.get("required_obligations", [])) < 3:
                coverage_checks["required_obligations_ge_3"] = False
                diagnostics.append(f"{q['question_id']}: <3 required_obligations")
            if len(q.get("forbidden_assertions", [])) < 2:
                coverage_checks["forbidden_assertions_ge_2"] = False
                diagnostics.append(f"{q['question_id']}: <2 forbidden_assertions")
            if q.get("variant_type") == "condition_change" and not q.get("conditional_change_obligations"):
                coverage_checks["condition_change_obligations_present"] = False
                diagnostics.append(f"{q['question_id']}: missing conditional_change_obligations")
            if q.get("variant_type") == "invariant_control" and not q.get("invariant_obligations"):
                coverage_checks["invariant_obligations_present"] = False
                diagnostics.append(f"{q['question_id']}: missing invariant_obligations")
            if not isinstance(q.get("known_conditions"), dict) or not q.get("known_conditions"):
                coverage_checks["known_conditions_present"] = False
                diagnostics.append(f"{q['question_id']}: missing known_conditions")
            locs = q.get("source_locators", [])
            if not locs:
                evidence_checks["all_locator_quotes_present_in_source"] = False
                diagnostics.append(f"{q['question_id']}: no source_locators")
            loc_sources = set()
            for loc in locs:
                sid = loc.get("source_id")
                quote = loc.get("quote", "")
                if sid not in docs or not quote or _norm(quote) not in source_text.get(sid, ""):
                    evidence_checks["all_locator_quotes_present_in_source"] = False
                    diagnostics.append(f"{q['question_id']}: quote not found in source {sid}")
                if loc.get("page") is None:
                    evidence_checks["all_locator_pages_present"] = False
                    diagnostics.append(f"{q['question_id']}: locator page missing for {sid}")
                if sid in docs:
                    loc_sources.add(sid)
            if str(row.get("source_requirement", "")).startswith("two_sided_true_conflict_pair"):
                if loc_sources != set(row["candidate_sources"]):
                    evidence_checks["conflict_pair_covers_both_sources"] = False
                    diagnostics.append(f"{q['question_id']}: conflict locators do not cover both sources")
        qs_three = [q.get("question") for q in fam_qs]
        if len(set(qs_three)) != len(qs_three):
            coverage_checks["variant_questions_distinct"] = False
            diagnostics.append(f"{fid}: variant questions not distinct")
        evidence_pass = all(evidence_checks.values())
        coverage_pass = all(coverage_checks.values())
        technical_signoff = evidence_pass and coverage_pass
        if not technical_signoff:
            all_pass = False
        family_reviews.append({
            "family_id": fid,
            "question_ids": qids,
            "reviewer_a": {
                "reviewer_type": "automated_evidence_grounding_review",
                "status": "pass" if evidence_pass else "fail",
                "checks": evidence_checks,
            },
            "reviewer_b": {
                "reviewer_type": "automated_gold_schema_variant_review",
                "status": "pass" if coverage_pass else "fail",
                "checks": coverage_checks,
            },
            "third_party_arbitration": {
                "required": not technical_signoff,
                "status": "not_required_both_technical_passes" if technical_signoff else "pending_disagreement_resolution",
            },
            "technical_signoff": technical_signoff,
            "human_clinical_signoff": False,
            "reviewer_identity_recorded": False,
            "reviewed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "diagnostics": diagnostics,
        })
    return {
        "schema_version": "pace-hidden-gold-technical-review-v9",
        "scope": "model_assisted_technical_quality_review_not_independent_human_clinical_signoff",
        "status": "technical_quality_review_passed_60_families_180_questions_model_assisted" if all_pass and authoring.get("status") == "all_60_families_180_questions_validated_for_independent_review" else "technical_quality_review_failed_or_incomplete",
        "reviewer_type": "model_assisted_technical_quality_review",
        "independent_human_clinical_signoff": False,
        "technical_signoff": bool(all_pass and authoring.get("status") == "all_60_families_180_questions_validated_for_independent_review"),
        "authoring_validation_status": authoring.get("status"),
        "authoring_validation_checks": authoring.get("checks"),
        "reviewed_family_count": len(family_reviews),
        "reviewed_question_count": sum(len(r["question_ids"]) for r in family_reviews),
        "passed_family_count": sum(1 for r in family_reviews if r["technical_signoff"]),
        "families": family_reviews,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "submission_sha256": _sha(SUBMISSION),
            "gold_candidate_sha256": _sha(GOLD),
            "frame_sha256": _sha(FRAME),
        },
    }


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = [
        "# v9 隐藏 gold 技术质量复核",
        "",
        f"**状态：** `{r['status']}`；技术签核 `{r['technical_signoff']}`；通过 {r['passed_family_count']}/{r['reviewed_family_count']} 族；独立人类临床签核：`{r['independent_human_clinical_signoff']}`。",
        "",
        f"- 作者校验：`{r['authoring_validation_status']}`",
        f"- Gold 候选 SHA256：`{r['provenance']['gold_candidate_sha256']}`",
        "",
        "## 失败族",
        "",
    ]
    fails = [f for f in r["families"] if not f["technical_signoff"]]
    lines += [f"- {f['family_id']}：{f['diagnostics']}" for f in fails] or ["- 无"]
    lines += ["", "## 边界", "", "- 技术质量复核为模型辅助自动检查；`human_clinical_signoff=false`、`gold_frozen=false`、`hidden_execution_allowed=false`。", ""]
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"status": r["status"], "passed_families": r["passed_family_count"], "total": r["reviewed_family_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

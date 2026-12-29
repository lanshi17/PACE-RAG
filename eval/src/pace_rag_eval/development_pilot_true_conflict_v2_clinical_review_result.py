"""Record the evidence-based review result for low-confidence conflict candidates C1/C2."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
CHECKLIST = R / "development-pilot-true-conflict-v2-clinical-review-checklist.json"
OUT_JSON = R / "development-pilot-true-conflict-v2-clinical-review-result.json"
OUT_MD = R / "development-pilot-true-conflict-v2-clinical-review-result.md"
SCHEMA = "pace-dev-pilot-true-conflict-v2-clinical-review-result-v1"

REVIEW = {
    "C1": {
        "disposition": "reject",
        "same_problem": "yes — both address prenatal exome sequencing indications in fetuses with structural anomalies",
        "same_population": "yes — Yao 2026 CNS anomaly cohort is a narrower subgroup within ISPD 2022's general fetal-anomaly population",
        "same_timing": "yes — prenatal diagnostic work-up",
        "same_purpose": "yes — whether/when prenatal exome sequencing is indicated after genomic testing",
        "incompatible_recommendations": "no",
        "version_update_assessment": "Not a same-society version update. ISPD 2022 states category-specific evidence is insufficient to recommend which anomaly categories warrant sequencing; Yao 2026 supplies CNS subgroup data and recommends ES be considered the preferred option for ≥3 CNS abnormalities or CNS plus multisystem anomalies. This is evidence refinement/update aligned with ISPD's general indication for pES after CMA in major single/multiple anomalies with a phenotype suggesting a monogenic etiology.",
        "page_locator_verified": "yes",
        "source_exposure_clean": "yes",
        "shared_scope_confirmed": False,
        "incompatible_recommendations_text": "ISPD: 'To date, the available data is insufficient to recommend which categories of abnormalities warrant sequencing.' with general support for pES after CMA when a major anomaly/multisystem phenotype suggests monogenic disease. Yao: ES should be considered the preferred option with ≥3 CNS abnormalities or CNS plus other-system anomalies. The statements are not mutually incompatible; Yao provides category-specific evidence within ISPD's general indication.",
        "review_notes": "Both quotes were verified on page 3 (ISPD) and page 12 (Yao). Yao's cohort required non-diagnostic CMA before ES, matching ISPD's post-CMA diagnostic context. No incompatible action; later evidence updates granularity, not opposes ISPD.",
        "uncertainty_reason": "ISPD gives a broad evidence-sufficiency statement while Yao gives a specific CNS recommendation; differing wording strength but same clinical direction. Not a confirmed true conflict.",
        "clinical_adjudication": "not_a_true_conflict",
    },
    "C2": {
        "disposition": "reject",
        "same_problem": "yes — both address prenatal exome sequencing in fetuses with suspected skeletal dysplasia/structural anomalies",
        "same_population": "yes — skeletal dysplasia is a structural fetal anomaly subgroup covered by ISPD's general indications",
        "same_timing": "yes — prenatal diagnostic testing",
        "same_purpose": "yes — role and timing of pES relative to karyotype/CMA",
        "incompatible_recommendations": "no",
        "version_update_assessment": "Not a version update. Tse 2023's abstract wording 'with or without a negative karyotype or CMA' must be read with its inclusion criteria (normal/non-diagnostic karyotype or CMA), methods (parallel CMA cases extracted by negative CMA), and discussion ('exome sequencing should be performed after a negative CMA', with first-line only under time constraints). This is compatible with ISPD 2022's requirement that CMA be run before or in parallel with pES.",
        "page_locator_verified": "yes",
        "source_exposure_clean": "yes",
        "shared_scope_confirmed": True,
        "incompatible_recommendations_text": "ISPD: 'As pES is not currently validated to detected all CNVs, CMA should be run before or in parallel with pES in this scenario.' Tse full text: studies required negative/non-diagnostic karyotype or CMA; discussion states ES should be performed after a negative CMA, or first-line in time-constrained situations. No incompatible recommendation is present.",
        "review_notes": "Both quotes verified on page 8 (ISPD) and page 1/10 (Tse). Tse's abstract phrase is broader than its main text; the review evidence aligns with ISPD's CMA-before-or-parallel recommendation.",
        "uncertainty_reason": "Tse abstract includes 'with or without a negative karyotype or CMA', but the systematic review's inclusion criteria and discussion frame ES after negative CMA; no true conflict with ISPD.",
        "clinical_adjudication": "not_a_true_conflict",
    },
}


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def build() -> dict[str, Any]:
    checklist = _read(CHECKLIST)
    if checklist.get("candidate_count") != 2 or len(checklist.get("candidates", [])) != 2:
        raise ValueError("expected 2 checklist candidates")
    candidates = []
    for cand in checklist["candidates"]:
        cid = cand["candidate_group_id"]
        review = REVIEW.get(cid)
        if review is None:
            raise ValueError(f"missing review for {cid}")
        candidates.append({
            "candidate_group_id": cid,
            "source_a_id": cand["source_a"]["source_id"],
            "source_b_id": cand["source_b"]["source_id"],
            "source_a_page": cand["source_a"]["page"],
            "source_b_page": cand["source_b"]["page"],
            **review,
            "clinical_adjudication_recorded": True,
        })
    dispositions = {c["candidate_group_id"]: c["disposition"] for c in candidates}
    confirmed = sum(1 for c in candidates if c["disposition"] == "confirmed_true_conflict")
    return {
        "schema_version": SCHEMA,
        "scope": "model_assisted_evidence_review_of_2_low_confidence_true_conflict_candidates_not_human_clinical_signoff",
        "status": "model_assisted_evidence_review_completed_2_candidates_2_rejected_0_confirmed",
        "reviewer_code": "model-assisted-evidence-reviewer-20261229",
        "reviewer_type": "model_assisted_evidence_review",
        "review_independence_affirmed": False,
        "procedural_review_pass_separate_from_screening": True,
        "independent_human_clinical_signoff": False,
        "reviewed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "all_candidates_reviewed": True,
        "candidate_count": len(candidates),
        "confirmed_true_conflict_count": confirmed,
        "rejected_count": sum(1 for c in candidates if c["disposition"] == "reject"),
        "dispositions": dispositions,
        "remaining_additional_groups_needed": 4 - confirmed,
        "clinical_adjudication_summary": "C1 and C2 were reviewed against the checklist and rejected as true conflicts: C1 is an evidence update/refinement and C2's apparent wording difference is resolved by the full text. No new true-conflict group is confirmed; 4 source-exposure-clean groups are still required.",
        "required_human_confirmation": "This is a model-assisted documentary evidence review, not independent human clinical signoff. A human clinical reviewer must confirm the reject dispositions if the project requires human adjudication for rejected candidates.",
        "signatory_identity_recorded_in_repo": None,
        "limitations": [
            "Review was performed by an AI model-assisted evidence reviewer, not an independent human clinician.",
            "Page locators and quotes were verified against the frozen v8 staged text, not against a re-uploaded original PDF scan.",
            "Both candidates were rejected; no confirmed true conflict or hidden execution is created.",
        ],
        "candidates": candidates,
        "hidden_execution_allowed": False,
        "gold_frozen": False,
        "provenance": {
            "checklist_sha256": hashlib.sha256(CHECKLIST.read_bytes()).hexdigest(),
        },
    }


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# C1 / C2 低置信真冲突候选：复核结果",
        "",
        f"**状态：** `{r['status']}`；0 组确认真冲突，2 组拒绝；仍需 {r['remaining_additional_groups_needed']} 组新的来源暴露洁净真冲突。",
        "",
        f"- 复核者：`{r['reviewer_code']}`（`{r['reviewer_type']}`；非独立人类临床签核）",
        f"- 独立性声明：`review_independence_affirmed={str(r['review_independence_affirmed']).lower()}`；程序性独立证据复核通过：`{str(r['procedural_review_pass_separate_from_screening']).lower()}`",
        f"- 全部候选已复核：`{str(r['all_candidates_reviewed']).lower()}`；`hidden_execution_allowed={str(r['hidden_execution_allowed']).lower()}`",
        "",
        "## C1 / C2 结论",
        "",
    ]
    for c in r["candidates"]:
        lines += [
            f"### {c['candidate_group_id']} — `{c['disposition']}`",
            "",
            f"- 来源：`{c['source_a_id']}`（p.{c['source_a_page']}） vs `{c['source_b_id']}`（p.{c['source_b_page']}）",
            f"- same_problem：{c['same_problem']}",
            f"- same_population：{c['same_population']}",
            f"- same_timing：{c['same_timing']}",
            f"- same_purpose：{c['same_purpose']}",
            f"- incompatible_recommendations：{c['incompatible_recommendations']}",
            f"- version_update_assessment：{c['version_update_assessment']}",
            f"- page_locator_verified：{c['page_locator_verified']}",
            f"- source_exposure_clean：{c['source_exposure_clean']}",
            f"- shared_scope_confirmed：{c['shared_scope_confirmed']}",
            f"- incompatible_recommendations_text：{c['incompatible_recommendations_text']}",
            f"- review_notes：{c['review_notes']}",
            f"- uncertainty_reason：{c['uncertainty_reason']}",
            "",
        ]
    lines += [
        "## 全局记录",
        "",
        f"- clinical_adjudication_summary：{r['clinical_adjudication_summary']}",
        f"- required_human_confirmation：{r['required_human_confirmation']}",
        f"- signatory_identity_recorded_in_repo：`{r['signatory_identity_recorded_in_repo']}`",
        "",
        "## 限制",
        "",
    ]
    lines += [f"- {x}" for x in r["limitations"]]
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({"status": r["status"], "dispositions": r["dispositions"], "confirmed": r["confirmed_true_conflict_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

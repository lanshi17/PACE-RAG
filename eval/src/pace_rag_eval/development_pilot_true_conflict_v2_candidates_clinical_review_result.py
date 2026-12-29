"""Record the independent model-assisted review result for the 4 new exposure-clean true-conflict candidates."""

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
CANDIDATES = R / "development-pilot-true-conflict-v2-candidates.json"
CHECKLIST = R / "development-pilot-true-conflict-v2-candidates-clinical-review-checklist.json"
OUT_JSON = R / "development-pilot-true-conflict-v2-candidates-clinical-review-result.json"
OUT_MD = R / "development-pilot-true-conflict-v2-candidates-clinical-review-result.md"
SCHEMA = "pace-dev-pilot-true-conflict-v2-candidates-clinical-review-result-v1"

REVIEW = {'N1': {'candidate_group_id': 'N1',
        'disposition': 'confirmed_true_conflict',
        'same_problem': 'yes',
        'same_population': 'yes',
        'same_timing': 'yes',
        'same_purpose': 'yes',
        'incompatible_recommendations': 'yes',
        'version_update_assessment': 'Not a version update: KSMFM 2021 (Korean guideline) and SMFM 2025 Consult Series '
                                     '#74 are from different organizations; SMFM #74 replaces SMFM Consult Series #36, '
                                     'not the Korean guideline. The 2021 vs 2025 interval may reflect evolving '
                                     'evidence in twins but is not an institutional version update.',
        'page_locator_verified': 'yes',
        'source_exposure_clean': 'yes',
        'shared_scope_confirmed': 'yes',
        'incompatible_recommendations_text': 'KSMFM 2021 states that cell-free DNA screening is not recommended for '
                                             'women with multiple gestations because accuracy is not as high as in '
                                             'singleton pregnancy, while SMFM 2025 recommends cfDNA as a first-line '
                                             'screening option for trisomy 21 in twin gestations and also recommends '
                                             'it for trisomy 18/13 in twins. For twin gestations, the same test cannot '
                                             "simultaneously be 'not recommended' and 'recommended as first-line'; "
                                             "SMFM's exclusion of higher-order multiples does not remove the conflict "
                                             'for twins.',
        'review_notes': 'Both quotes are verbatim on the cited pages (KSMFM page 15, Level 1+/Grade B; SMFM page 1, '
                        "recommendation item 5). KSMFM's evidence summary explicitly addresses twin pregnancy, so its "
                        "'multiple gestations' recommendation covers twins. SMFM 2025 item 7 excludes higher-order "
                        'multiples and twin sex-chromosome aneuploidy, but that does not reconcile the opposing '
                        "recommendations for twin common trisomies. Minor note: the candidate bullet cites 'Level 2++' "
                        "but the page 15 recommendation reads 'Level 1+, Grade B'; the quoted text matches the page.",
        'uncertainty_reason': 'Low residual uncertainty: the different publication years may partly reflect evidence '
                              'evolution, but the statements come from independent organizations and directly oppose '
                              'each other for twin gestations.'},
 'N2': {'candidate_group_id': 'N2',
        'disposition': 'confirmed_true_conflict',
        'same_problem': 'yes',
        'same_population': 'yes',
        'same_timing': 'yes',
        'same_purpose': 'yes',
        'incompatible_recommendations': 'yes',
        'version_update_assessment': 'Not a version update: the ACMG 2020 points-to-consider statement and the CCMG '
                                     '2022 position statement are from different organizations and jurisdictions; '
                                     'neither supersedes the other.',
        'page_locator_verified': 'yes',
        'source_exposure_clean': 'yes',
        'shared_scope_confirmed': 'yes',
        'incompatible_recommendations_text': 'ACMG 2020 treats ACMG-list secondary findings as reportable after '
                                             'pretest discussion, with the patient having the option to opt out of '
                                             'reporting (and states that if the patient consents to secondary findings '
                                             'analysis, ACMG-list variants should be reported). CCMG 2022 states that '
                                             'reporting of secondary findings should not, by default, be performed in '
                                             'the prenatal context, and that adult-onset medically actionable '
                                             'incidental findings should only be reported with explicit opt-in '
                                             'consent. The opt-out default versus no-default/opt-in posture is '
                                             'incompatible for the same prenatal sequencing encounter.',
        'review_notes': 'Both quotes are verbatim on the cited pages (ACMG page 4; CCMG page 1). Both apply to '
                        'prenatal exome/genome sequencing and to pretest counseling/reporting of secondary findings in '
                        'medically actionable genes. Both mention pretest discussion and patient choice, but their '
                        "default reporting architectures are opposed; CCMG's conditional opt-in allowance for "
                        'adult-onset incidental findings does not harmonize the default rules.',
        'uncertainty_reason': 'None material; the divergence concerns consent/reporting defaults rather than '
                              'population, timing, or indication.'},
 'N3': {'candidate_group_id': 'N3',
        'disposition': 'confirmed_true_conflict',
        'same_problem': 'yes',
        'same_population': 'yes',
        'same_timing': 'yes',
        'same_purpose': 'yes',
        'incompatible_recommendations': 'yes',
        'version_update_assessment': 'Not a version update: ACOG/SMFM Committee Opinion 682 (2016) and the Danish '
                                     'Fetal Medicine Society 2024 guideline (reported in Vogel et al. 2026) are from '
                                     'different organizations and countries, with no supersession relationship shown. '
                                     "ACOG's evidence-contingent 'until' clause may explain temporal divergence but is "
                                     'not an institutional update.',
        'page_locator_verified': 'yes',
        'source_exposure_clean': 'yes',
        'shared_scope_confirmed': 'yes',
        'incompatible_recommendations_text': 'ACOG/SMFM 2016 states that the routine use of whole-genome or '
                                             'whole-exome sequencing for prenatal diagnosis is not recommended outside '
                                             'clinical trials until sufficient peer-reviewed data and validation '
                                             'studies are published. The Danish 2024 guideline table recommends WGS '
                                             'for multiple anomalies. A fetus with multiple anomalies falls within '
                                             "ACOG's broad prenatal-diagnosis population, so 'not recommended outside "
                                             "trials' and 'recommended' are incompatible for that indication.",
        'review_notes': 'Both quotes are verbatim on the cited pages (ACOG page 2; Vogel 2026 page 14, Table 2, which '
                        'is explicitly labelled as the recommendations of the current 2024 Danish guideline). The '
                        "candidate's assertion that ACOG allows WES in select recurrent/lethal anomalies is not "
                        'present in the supplied ACOG pages 1-3 and was not relied upon; even if such a narrow '
                        "exception existed, a broad 'multiple anomalies' indication would not be fully covered by it. "
                        'Source B is a 2026 peer-reviewed article reproducing the 2024 DFMS recommendations in a '
                        "table; the primary 2024 DFMS document was not supplied. ACOG's 'routine use ... for prenatal "
                        "diagnosis' wording is broad and does not carve out a multiple-anomaly exception in the "
                        'supplied excerpt.',
        'uncertainty_reason': "Residual uncertainty: ACOG says 'routine use' (which could leave room for selected "
                              'non-routine exceptions not shown in the supplied pages) and conditions its '
                              'recommendation on future evidence; the Danish recommendation is accessed through a '
                              'secondary 2026 summary rather than the primary 2024 document.'},
 'N4': {'candidate_group_id': 'N4',
        'disposition': 'confirmed_true_conflict',
        'same_problem': 'yes',
        'same_population': 'yes',
        'same_timing': 'yes',
        'same_purpose': 'yes',
        'incompatible_recommendations': 'yes',
        'version_update_assessment': 'Not a version update: the DEGUM/DGGG 2024 first-trimester guideline and the '
                                     'ESHG/ISPD 2026 global recommendations are from different organizations; the '
                                     'ESHG/ISPD document updates prior ISPD guidance, not the German first-trimester '
                                     'guideline.',
        'page_locator_verified': 'yes',
        'source_exposure_clean': 'yes',
        'shared_scope_confirmed': 'yes',
        'incompatible_recommendations_text': 'DEGUM/DGGG 2024 recommends that in the increased-NT pathway, if '
                                             'cytogenetic analysis (DP, PCR, FISH) is unsuspicious, molecular genetic '
                                             'testing (including trio exome sequencing) should be offered. ESHG/ISPD '
                                             '2026 states that when no major anomaly is detected by scanning and there '
                                             'are only isolated findings such as isolated increased nuchal '
                                             'translucency, there is not enough evidence to recommend genomic '
                                             'sequencing at present, and that such testing would amount to screening '
                                             'with harms currently outweighing clinical benefit. For isolated '
                                             'increased NT after normal cytogenetics, offering trio exome sequencing '
                                             'versus not recommending genomic sequencing are incompatible.',
        'review_notes': 'Both quotes are verbatim on the cited pages (DEGUM page 5; ESHG/ISPD page 2), ignoring '
                        "line-wrap hyphenation and the bracketed citation marker. DEGUM's recommendation is written "
                        'for increased NT generally and does not exclude isolated increased NT, so isolated NT lies '
                        'within its scope; ESHG/ISPD explicitly names isolated increased NT. Although the phrases '
                        "differ ('should be offered' vs 'not enough evidence to recommend'), ESHG/ISPD's surrounding "
                        'text states that harms currently outweigh clinical benefit, making this a substantive '
                        'directional conflict rather than a mere evidence-strength label difference.',
        'uncertainty_reason': 'Minor interpretive uncertainty: DEGUM does not explicitly separate isolated from '
                              'non-isolated increased NT and lists microarray alongside trio exome sequencing; '
                              'ESHG/ISPD explicitly restricts its statement to isolated findings with no major '
                              'anomaly. The conflict is at their intersection: isolated increased NT after normal '
                              'cytogenetics.'}}


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def build() -> dict[str, Any]:
    candidates_report = _read(CANDIDATES)
    checklist = _read(CHECKLIST)
    if candidates_report.get("candidate_count") != 4 or len(candidates_report.get("candidates", [])) != 4:
        raise ValueError("expected 4 candidate groups")
    if checklist.get("candidate_count") != 4 or len(checklist.get("candidates", [])) != 4:
        raise ValueError("expected 4 checklist candidates")
    if not candidates_report.get("all_sources_exposure_clean"):
        raise ValueError("candidate report is not all exposure-clean")
    candidates = []
    for cand in checklist["candidates"]:
        cid = cand["candidate_group_id"]
        review = REVIEW.get(cid)
        if review is None:
            raise ValueError(f"missing review for {cid}")
        if review.get("candidate_group_id") != cid:
            raise ValueError(f"review id mismatch for {cid}")
        candidates.append({
            "candidate_group_id": cid,
            "source_a_id": cand["source_a"]["source_id"],
            "source_b_id": cand["source_b"]["source_id"],
            "source_a_page": cand["source_a"]["page"],
            "source_b_page": cand["source_b"]["page"],
            "source_a_quote": cand["source_a"]["quote"],
            "source_b_quote": cand["source_b"]["quote"],
            **review,
            "clinical_adjudication_recorded": True,
        })
    dispositions = {c["candidate_group_id"]: c["disposition"] for c in candidates}
    confirmed = sum(1 for c in candidates if c["disposition"] == "confirmed_true_conflict")
    rejected = sum(1 for c in candidates if c["disposition"] == "reject")
    return {
        "schema_version": SCHEMA,
        "scope": "model_assisted_evidence_review_of_4_new_source_exposure_clean_true_conflict_candidates_not_human_clinical_signoff",
        "status": "model_assisted_evidence_review_completed_4_candidates_4_confirmed_pending_human_clinical_confirmation",
        "reviewer_code": "model-assisted-evidence-reviewer-20261229",
        "reviewer_type": "model_assisted_evidence_review",
        "review_independence_affirmed": False,
        "procedural_review_pass_separate_from_screening": True,
        "independent_human_clinical_signoff": False,
        "reviewed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "all_candidates_reviewed": True,
        "candidate_count": len(candidates),
        "confirmed_true_conflict_count": confirmed,
        "rejected_count": rejected,
        "dispositions": dispositions,
        "remaining_additional_groups_needed": 4 - confirmed,
        "clinical_adjudication_summary": "All 4 new exposure-clean candidate groups (N1-N4) were independently reviewed against the checklist with full page excerpts and confirmed as same-scope, mutually incompatible true conflicts. The review is model-assisted, not independent human clinical signoff; 0 additional groups remain in the model-assisted count.",
        "required_human_confirmation": "This is a model-assisted documentary evidence review, not independent human clinical signoff. A human clinical reviewer must confirm all 4 confirmed dispositions. All 8 source documents are outside the frozen v8 corpus; they must be incorporated into a new corpus/time-view freeze, exposure check and hidden preregistration before any hidden slot use.",
        "signatory_identity_recorded_in_repo": None,
        "all_sources_outside_frozen_v8_corpus": candidates_report.get("sources_outside_frozen_v8_corpus", []),
        "corpus_time_view_expansion_required_before_hidden_use": bool(candidates_report.get("sources_outside_frozen_v8_corpus")),
        "limitations": [
            "Review was performed by an AI model-assisted evidence reviewer, not an independent human clinician.",
            "Page locators and quotes were verified against the staged extracted PDF text and page markers; 3 external PMC open-access PDFs were staged locally from the PMC Open Access S3 bucket.",
            "All 8 sources are outside the frozen v8 corpus; the 4 confirmed groups are not yet eligible for hidden slots without a new corpus/time-view freeze and independent human clinical confirmation.",
            "No hidden questions, hidden gold, or hidden execution was created.",
        ],
        "candidates": candidates,
        "hidden_execution_allowed": False,
        "gold_frozen": False,
        "provenance": {
            "candidates_sha256": hashlib.sha256(CANDIDATES.read_bytes()).hexdigest(),
            "checklist_sha256": hashlib.sha256(CHECKLIST.read_bytes()).hexdigest(),
        },
    }


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# 4 组新来源暴露洁净真冲突候选：独立复核结果",
        "",
        f"**状态：** `{r['status']}`；{r['confirmed_true_conflict_count']}/{r['candidate_count']} 组确认，仍缺 {r['remaining_additional_groups_needed']} 组（模型辅助计数）。",
        "",
        f"- 复核者：`{r['reviewer_code']}`（`{r['reviewer_type']}`；非独立人类临床确认）",
        f"- 人类临床签核：`independent_human_clinical_signoff={str(r['independent_human_clinical_signoff']).lower()}`；建议复核程序独立于初筛：`{str(r['procedural_review_pass_separate_from_screening']).lower()}`",
        f"- 全部候选已复核：`{str(r['all_candidates_reviewed']).lower()}`；`hidden_execution_allowed={str(r['hidden_execution_allowed']).lower()}`",
        f"- 所有 8 篇来源均在冻结 v8 语料之外：`{r['corpus_time_view_expansion_required_before_hidden_use']}`；用于隐藏槽位前需新语料/时间视图冻结与独立人类临床确认。",
        "",
        "## 逐组复核",
        "",
    ]
    for c in r["candidates"]:
        lines += [
            f"### {c['candidate_group_id']} — `{c['disposition']}`",
            "",
            f"- 来源 A：`{c['source_a_id']}`（p.{c['source_a_page']}）：{c['source_a_quote']}",
            f"- 来源 B：`{c['source_b_id']}`（p.{c['source_b_page']}）：{c['source_b_quote']}",
            f"- same_problem: {c['same_problem']}；same_population: {c['same_population']}；same_timing: {c['same_timing']}；same_purpose: {c['same_purpose']}",
            f"- incompatible_recommendations: {c['incompatible_recommendations']}；version_update_assessment: {c['version_update_assessment']}",
            f"- page_locator_verified: {c['page_locator_verified']}；source_exposure_clean: {c['source_exposure_clean']}；shared_scope_confirmed: {c['shared_scope_confirmed']}",
            f"- 互不相容推荐表述：{c['incompatible_recommendations_text']}",
            f"- 复核备注：{c['review_notes']}",
            f"- 不确定性：{c['uncertainty_reason']}",
            "",
        ]
    lines += [
        "## 全局记录与限制",
        "",
        f"- clinical_adjudication_summary：{r['clinical_adjudication_summary']}",
        f"- required_human_confirmation：{r['required_human_confirmation']}",
        f"- signatory_identity_recorded_in_repo：`{r['signatory_identity_recorded_in_repo']}`",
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

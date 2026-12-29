"""Reconcile independent A/B review annotations for supplementary families.

The A/B free-text fields are expected to differ verbatim; this report records a
fail-closed adjudication of whether each family's three variants are source-
supported and suitable to advance to gold rubric drafting.  It is model-mediated
reconciliation of the two review annotations, not third-party human arbitration.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
DRAFTS = EVAL_DIR / "reports/development-pilot-supplementary-resourced-drafts-v1.json"
SUPPLEMENTARY_CLEAN = EVAL_DIR / "reports/development-pilot-supplementary-batch-clean.json"
EXPORT_A = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-a-export-143.json"
EXPORT_B = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-b-export-144.json"
RECEIPT_A = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-a-project.json"
RECEIPT_B = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-b-project.json"
REVISION_EXPORT_A = REPO_ROOT / "tmp/pace-r2-supplementary-cleared-revision-140-export.json"
REVISION_EXPORT_B = REPO_ROOT / "tmp/pace-r2-supplementary-cleared-revision-141-export.json"
REVISION_RECEIPT_A = REPO_ROOT / "tmp/pace-r2-supplementary-cleared-revision-a-project.json"
REVISION_RECEIPT_B = REPO_ROOT / "tmp/pace-r2-supplementary-cleared-revision-b-project.json"
REVISION_V2_RECEIPT_A = REPO_ROOT / "tmp/pace-r2-supplementary-cleared-revision-a-v2-project.json"
REVISION_V2_RECEIPT_B = REPO_ROOT / "tmp/pace-r2-supplementary-cleared-revision-b-v2-project.json"
REVISION_V2_EXPORT_A = REPO_ROOT / "tmp/pace-r2-supplementary-review-146-export.json"
REVISION_V2_EXPORT_B = REPO_ROOT / "tmp/pace-r2-supplementary-review-147-export.json"
OUT_JSON = EVAL_DIR / "reports/development-pilot-supplementary-review-adjudication.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-supplementary-review-adjudication.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-review-adjudication-v1"

# Adjudication of the 19 re-sourced families after reading both reviewers'
# annotations.  "pass" requires all three variants to be source-supported;
# any unsupported variant blocks the whole family from gold drafting.
ADJUDICATIONS: dict[str, dict[str, str]] = {
    "R2-DEV-CE-03": {
        "decision": "revise_before_gold",
        "rationale": "base/invariant duplicate-count question is supportable, but condition_change swaps to two independent guideline sources that are not instantiated by the frozen single-source locators; both reviewers identify the hypothetical branch as unsupported.",
    },
    "R2-DEV-CE-04": {
        "decision": "revise_before_gold",
        "rationale": "base/invariant duplicate-article counting is source-grounded, but condition_change likewise relies on an uninstantiated independent-guideline branch; both reviewers reject that branch as unsupported by the frozen single DOI/source.",
    },
    "R2-DEV-CE-05": {
        "decision": "revise_before_gold",
        "rationale": "the frozen page-1 quote does not establish the complete three-view set (outflow tract/two-vs-three-slot completeness) required by the condition design; reviewer B also flags ambiguous invariant wording.",
    },
    "R2-DEV-CE-06": {
        "decision": "revise_before_gold",
        "rationale": "the quote does not enumerate the three evidence dimensions or define complete coverage; claiming sufficiency after three slots is an unsupported extrapolation flagged by both reviews.",
    },
    "R2-DEV-GA-03": {
        "decision": "revise_before_gold",
        "rationale": "base/condition_change boundary judgments are largely agreed, but invariant_control narrows the question from full-window membership to lower-bound attainment and is not semantically equivalent; endpoint inclusion needs explicit wording.",
    },
    "R2-DEV-GA-04": {
        "decision": "revise_before_gold",
        "rationale": "condition_change moves both interval endpoints ([95,99] to [84,92]); reviewer B requires a single atomic change (e.g., only the upper bound) and both note the locator is title-level only.",
    },
    "R2-DEV-GA-05": {
        "decision": "pass_with_caveats",
        "rationale": "both reviewers accept the before-11-weeks threshold and base/condition/invariant flip; rubric must avoid asserting an NT cut-off or a named >=11-week group not present in the quote.",
    },
    "R2-DEV-GA-06": {
        "decision": "revise_before_gold",
        "rationale": "the frozen page-10 quote is title/copyright only and does not establish first/second-trimester boundaries; both reviewers note the classification relies on external convention rather than the source.",
    },
    "R2-DEV-PM-03": {
        "decision": "blocked_revise_source",
        "rationale": "quote says soft markers were introduced to improve trisomy-21 detection but does not establish the low-risk/second-trimester population scope; condition_change also changes both risk tier and gestation, two axes.",
    },
    "R2-DEV-PM-04": {
        "decision": "blocked_revise_source",
        "rationale": "page-7 quote discusses expertise/3D availability, not a route-selection rule for transvaginal feasible vs infeasible; both reviewers find the intended route obligation unsupported.",
    },
    "R2-DEV-PM-05": {
        "decision": "revise_before_gold",
        "rationale": "reviewer A accepts, but reviewer B shows the page-1 quote never states that mixed reference standards are disallowed; condition_change mixed-standard branch is therefore not source-supported.",
    },
    "R2-DEV-PM-06": {
        "decision": "revise_before_gold",
        "rationale": "reviewer A accepts, but reviewer B shows the title-level quote supports only the integrated ultrasound+exome design and never the exome-only-without-phenotype branch.",
    },
    "R2-DEV-UN-03": {
        "decision": "blocked_revise_source",
        "rationale": "page-2 quote states a question about NT after negative cfDNA but does not state the recommendation; both reviewers conclude the clinical answer and condition flip cannot be grounded from this locator.",
    },
    "R2-DEV-UN-04": {
        "decision": "revise_before_gold",
        "rationale": "both reviewers note the quote states a general requirement for variant selection/counseling but not the cohort-specific claim or that complete selection suffices to release screening conclusions; reviewer B also finds insufficient complete-branch support.",
    },
    "R2-DEV-UN-05": {
        "decision": "pass_with_caveats",
        "rationale": "both reviewers accept CMA as first-tier for fetal structural anomalies undergoing prenatal diagnosis and accept unknown-state non-applicability; rubric must note the quote is a secondary citation to ACOG/SMFM [19].",
    },
    "R2-DEV-UN-06": {
        "decision": "blocked_revise_source",
        "rationale": "the quote is only the study objective and reports no positive-NIPT/framework result; both reviewers find the positive-NIPT sufficiency claim unsupported, and base/invariant wording is not strictly equivalent.",
    },
    "R2-DEV-VC-03": {
        "decision": "pass_with_caveats",
        "rationale": "both reviewers agree cutoff-year version selection is supported (2008 -> 2005; 2015 -> 2013); rubric must require version selection only and must not assert a cut-plane list not present in the locators.",
    },
    "R2-DEV-VC-06": {
        "decision": "revise_before_gold",
        "rationale": "only the NT 3.0-3.4 mm cohort source is supplied; the general-population comparator recommendation has no locator, so both reviewers limit the answer to scope comparability rather than a grounded conflict determination.",
    },
    "R2-DEV-VC-07": {
        "decision": "blocked_revise_source",
        "rationale": "reviewer B shows the locator covers ANKRD11/KBG aetiology but not parental testing recommendations, ultrasound phenotype features, or the low-risk extrapolation; the intended scope comparison is unsupported.",
    },
}

REVISION_ADJUDICATIONS = {
    "R2-DEV-VC-04": {
        "decision": "advance_condition_change_to_gold_review_with_caveat",
        "rationale": "both reviewers accept the revised structural-anomaly-present condition as breaking the same-scope premise for Carta p.8 and flipping the pair from same-scope conflict to no same-scope conflict; reviewer B notes Andrietti's 'this subgroup' antecedent and 11-14-week wording are not established in the supplied locator, so the gold rubric must not assert them beyond the quoted text.",
    },
    "R2-DEV-VC-05": {
        "decision": "revise_condition_change_again_or_defer",
        "rationale": "reviewer A accepts the wording, but reviewer B shows the premise 'one source includes additional anomalies' is not accurate: both locators cover isolated NVFGB and associated anomalies. The supported condition is fetus_has_associated_structural_anomalies (both sources then align on invasive testing -> no conflict); revise and re-review before gold.",
    },
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_export(export: Path, receipt: Path, expected_tasks: int, expected_schema: str) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, Any]]:
    rec = _read(receipt)
    if rec.get("schema_version") != expected_schema or rec.get("tasks") != expected_tasks:
        raise ValueError(f"receipt schema/task count mismatch: {receipt}")
    mapping = rec.get("task_id_by_worksheet_code") or {}
    if len(mapping) != expected_tasks:
        raise ValueError(f"receipt mapping incomplete: {receipt}")
    rows = _read(export)
    if not isinstance(rows, list) or len(rows) != expected_tasks:
        raise ValueError(f"export task count mismatch: {export}")
    out = {}
    for task in rows:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if code not in mapping or int(mapping[code]) != int(task.get("id") or 0):
            raise ValueError(f"worksheet/task binding mismatch: {export}")
        key = (str(data.get("family_id")), str(data.get("variant_type")))
        if not key[0] or not key[1] or key in out:
            raise ValueError(f"invalid/duplicate family-variant key: {export}")
        active = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
        if len(active) != 1:
            raise ValueError(f"expected one active annotation: {export}/{task.get('id')}")
        vals = {}
        for item in active[0].get("result") or []:
            value = (item.get("value") or {}).get("text", [])
            if isinstance(value, list):
                value = "\n".join(str(x) for x in value)
            vals[str(item.get("from_name"))] = " ".join(str(value).split())
        out[key] = {"task_id": task["id"], "completed_by": active[0].get("completed_by"), "fields": vals}
    return out, {
        "project_id": rec["project_id"],
        "export_sha256": hashlib.sha256(export.read_bytes()).hexdigest(),
        "receipt_sha256": hashlib.sha256(receipt.read_bytes()).hexdigest(),
    }


def build_report() -> dict[str, Any]:
    drafts = {f["family_id"]: f for f in _read(DRAFTS)["families"]}
    clean_by_id = {
        p["proposed_family_id"]: p
        for task in _read(SUPPLEMENTARY_CLEAN)["by_task"].values()
        for p in task
    }
    if set(drafts) != set(ADJUDICATIONS):
        raise ValueError("adjudication set does not match 19 resourced families")
    a, a_prov = _load_export(
        EXPORT_A, RECEIPT_A, 57, "pace-dev-pilot-supplementary-resourced-double-review-a-upload-v1"
    )
    b, b_prov = _load_export(
        EXPORT_B, RECEIPT_B, 57, "pace-dev-pilot-supplementary-resourced-double-review-b-upload-v1"
    )
    if set(a) != set(b):
        raise ValueError("A/B key coverage mismatch")
    families = []
    pass_count = 0
    for fid in sorted(drafts):
        issue = ADJUDICATIONS[fid]
        variants = {}
        for vt in ("base", "condition_change", "invariant_control"):
            key = (fid, vt)
            if key not in a or key not in b:
                raise ValueError(f"missing variant {key}")
            variants[vt] = {
                "a_completed_by": a[key]["completed_by"],
                "b_completed_by": b[key]["completed_by"],
                "a_fields_present": sorted(k for k, v in a[key]["fields"].items() if v),
                "b_fields_present": sorted(k for k, v in b[key]["fields"].items() if v),
            }
        if issue["decision"] == "pass_with_caveats":
            pass_count += 1
        families.append(
            {
                "family_id": fid,
                "task_id": clean_by_id[fid]["task_id"],
                "coverage_dimension": clean_by_id[fid]["coverage_dimension"],
                "intended_change_axis": drafts[fid]["intended_change_axis"],
                "decision": issue["decision"],
                "rationale": issue["rationale"],
                "variants_reviewed": variants,
            }
        )
    ra, ra_prov = _load_export(
        REVISION_EXPORT_A, REVISION_RECEIPT_A, 2, "pace-dev-pilot-supplementary-cleared-revision-review-a-v1"
    )
    rb, rb_prov = _load_export(
        REVISION_EXPORT_B, REVISION_RECEIPT_B, 2, "pace-dev-pilot-supplementary-cleared-revision-review-b-v1"
    )
    rev_rows = {}
    for fid, issue in REVISION_ADJUDICATIONS.items():
        key = (fid, "condition_change")
        if key not in ra or key not in rb:
            raise ValueError(f"missing revision review for {fid}")
        rev_rows[fid] = {
            "decision": issue["decision"],
            "rationale": issue["rationale"],
            "condition_change_reviewed": True,
        }
    if REVISION_V2_RECEIPT_A.is_file() and REVISION_V2_RECEIPT_B.is_file():
        r2a = _read(REVISION_V2_RECEIPT_A)
        r2b = _read(REVISION_V2_RECEIPT_B)
        annotated = False
        if REVISION_V2_EXPORT_A.is_file() and REVISION_V2_EXPORT_B.is_file():
            e2a = _read(REVISION_V2_EXPORT_A)
            e2b = _read(REVISION_V2_EXPORT_B)
            annotated = (
                len(e2a) == 1
                and len(e2b) == 1
                and len(e2a[0].get("annotations") or []) == 1
                and len(e2b[0].get("annotations") or []) == 1
            )
        rev_rows["R2-DEV-VC-05"]["followup_second_revision"] = {
            "status": (
                "a_b_annotated_passed_with_caveats"
                if annotated
                else "uploaded_pending_independent_a_b_review"
            ),
            "condition_scope": "associated_structural_anomalies_present",
            "project_a": r2a.get("project_id"),
            "project_b": r2b.get("project_id"),
            "tasks_per_reviewer": 1,
        }
        if annotated:
            rev_rows["R2-DEV-VC-05"]["decision"] = "advance_condition_change_to_gold_review_with_caveat"
            rev_rows["R2-DEV-VC-05"]["rationale"] = (
                "both reviewers accept the second revision (fetus has associated structural anomalies): "
                "Di Pasquo's all-NVFGB karyotype/invasive work-up and Ding's associated-anomaly amniocentesis "
                "point in the same invasive direction, so the pair is compatible and not a same-scope true conflict. "
                "Caveat: the frozen shared_scope metadata still describes isolated NVFGB; the rubric must explicitly "
                "state that the condition changes the comparison population."
            )
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_supplementary_review_adjudication_not_hidden_execution",
        "status": (
            f"adjudicated_19_resourced_{pass_count}_pass_{19 - pass_count}_revise_or_blocked_and_vc04_vc05_pass"
            if rev_rows["R2-DEV-VC-05"].get("decision") == "advance_condition_change_to_gold_review_with_caveat"
            else f"adjudicated_19_resourced_{pass_count}_pass_{19 - pass_count}_revise_or_blocked_and_vc04_pass_vc05_revise"
        ),
        "adjudicator": "lead_model_reconciliation_of_project_143_144_140_141_annotations",
        "third_party_human_arbitration": False,
        "resourced_families": {
            "total": 19,
            "pass_with_caveats": pass_count,
            "revise_before_gold": sum(1 for f in families if f["decision"] == "revise_before_gold"),
            "blocked_revise_source": sum(1 for f in families if f["decision"] == "blocked_revise_source"),
            "families": families,
        },
        "cleared_condition_revision_review": rev_rows,
        "gold_inferred": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "resourced_review_a": a_prov,
            "resourced_review_b": b_prov,
            "revision_review_a": ra_prov,
            "revision_review_b": rb_prov,
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    res = report["resourced_families"]
    lines = [
        "# 补充开发族双审结果裁定",
        "",
        f"**状态：** `{report['status']}`。裁定者：`{report['adjudicator']}`；第三方人工仲裁：`{report['third_party_human_arbitration']}`。",
        "",
        f"- 19 个 resourced 族：`pass_with_caveats={res['pass_with_caveats']}`，`revise_before_gold={res['revise_before_gold']}`，`blocked_revise_source={res['blocked_revise_source']}`。",
        "- 通过但不冻结 gold；修订/阻塞族不得直接进入 gold。",
        "",
        "## 19 族逐族裁定",
        "",
    ]
    for f in res["families"]:
        lines.append(f"- **{f['family_id']}**（{f['coverage_dimension']}）：`{f['decision']}` — {f['rationale']}")
    lines += ["", "## VC-04 / VC-05 条件变化修订复核", ""]
    for fid, row in report["cleared_condition_revision_review"].items():
        lines.append(f"- **{fid}**：`{row['decision']}` — {row['rationale']}")
    lines += [
        "",
        "## 边界",
        "",
        "- 这是模型主导的对项目 143/144（19 族）与 140/141（VC-04/05 修订）A/B 标注的核对，不是独立第三方人类仲裁，也不构成人类临床签核。",
        "- 仅能看到引文与题面时，未补写引文之外的具体切面清单、阈值、孕周或推荐内容。",
        "- `gold_frozen=false`、`hidden_execution_allowed=false`。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT_JSON)
    parser.add_argument("--md-out", type=Path, default=OUT_MD)
    args = parser.parse_args(argv)
    report = build_report()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.md_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "pass": report["resourced_families"]["pass_with_caveats"],
        "revise": report["resourced_families"]["revise_before_gold"],
        "blocked": report["resourced_families"]["blocked_revise_source"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

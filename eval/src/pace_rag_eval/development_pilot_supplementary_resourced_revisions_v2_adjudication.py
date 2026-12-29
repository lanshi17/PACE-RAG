"""Adjudicate the completed A/B review (projects 150/151) of 8 re-sourced v2 families."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
REVISIONS = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2.json"
CLEAN = EVAL_DIR / "reports/development-pilot-supplementary-batch-clean.json"
EXPORT_A = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev3-a-export-150.json"
EXPORT_B = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev3-b-export-151.json"
RECEIPT_A = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev3-a-project.json"
RECEIPT_B = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev3-b-project.json"
OUT_JSON = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2-adjudication.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2-adjudication.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-resourced-revisions-v2-adjudication-v1"
FIELDS = ("scope_validity", "required_obligations", "forbidden_assertions", "change_axis_judgment", "decision_basis", "uncertainty_reason")

DECISIONS: dict[str, dict[str, Any]] = {
    "R2-DEV-CE-03": {
        "decision": "pass_with_caveats",
        "rationale": "both reviewers agree duplicate_origin counting: same ISUOG 2022 guideline record counts as one, two distinct guideline records count as two; B notes page-1 title quotes do not independently show DOI/duplicate metadata.",
        "caveats": ["add frozen manifest duplicate_record_metadata to gold evidence notes", "do not assert publication year beyond source_id metadata"],
    },
    "R2-DEV-CE-04": {
        "decision": "pass_with_caveats",
        "rationale": "both reviewers agree same-article duplicate counts as one and two distinct guideline records count as two; B notes title quotes do not show DOI/year/duplicate metadata.",
        "caveats": ["add frozen manifest duplicate_record_metadata to gold evidence notes", "do not assert 2018/2025 details not in page quote"],
    },
    "R2-DEV-PM-03": {
        "decision": "revise_before_gold",
        "rationale": "B flags the submitted quote is an ellipsized snippet that omits the EIF association and highest-risk exclusion; the question's key condition_change fact (highest-risk group cannot directly inherit very-low-risk non-disclosure) is therefore not verifiable from the frozen locator supplied. A relied on revision_reason. Fix quote to include the complete OBJECTIVE/RESULTS/CONCLUSION sentences showing EIF and 'Except for those at highest risk'.",
        "caveats": [],
    },
    "R2-DEV-PM-04": {
        "decision": "pass_with_caveats",
        "rationale": "both reviewers accept the explicit clause that when transabdominal visualization fails, a transvaginal approach is required; condition_change false->true reasoning is accepted with the limitation that the clause is silent on adequate transabdominal visualization.",
        "caveats": ["rubric must say the clause does not require transvaginal when transabdominal visualization is adequate, not that it prohibits transvaginal", "preserve 'In some cases' limitation"],
    },
    "R2-DEV-UN-03": {
        "decision": "revise_before_gold",
        "rationale": "A accepts, but B identifies scope ambiguity: the local population is unspecified and the quote is general background without NT threshold/gestational window; B also finds base and invariant not strictly equivalent (individual classification vs population-level interpretation). Tighten question wording to same scope and align invariant before gold.",
        "caveats": [],
    },
    "R2-DEV-UN-06": {
        "decision": "pass_with_caveats",
        "rationale": "both reviewers accept the abstract conclusion: offer CMA first-tier for MVM and treat other USMs like normal-ultrasound pregnancies; B notes MVM numeric threshold/gestational window are not defined in the locator.",
        "caveats": ["add paper title phrase 'in second trimester' only if present in verified page text", "do not assert numeric MVM threshold, diagnostic yield, or outcome data"],
    },
    "R2-DEV-VC-06": {
        "decision": "pass_with_caveats",
        "rationale": "both reviewers accept range comparison: isolated NT 3.0-3.4 mm cohort vs general/low-resource NT-alone conclusion is a scope difference, and limiting comparison to the same isolated cohort removes the cross-scope comparison; B notes cohort locator is title-level and provides no outcome data.",
        "caveats": ["do not claim quantitative conflict/equivalence", "do not state gestational window absent from locators"],
    },
    "R2-DEV-VC-07": {
        "decision": "pass_with_caveats",
        "rationale": "both reviewers accept scope-difference reading: syndromic megalencephaly MRI findings overlap isolated macrocephaly and genotype-phenotype correlation is incomplete, so extrapolation is cross-scope; same-scope discussion limited by incomplete correlation. B notes 'general population' wording exceeds the quote.",
        "caveats": ["refer to isolated macrocephaly, not unqualified general population", "do not report subgroup prevalence numerically"],
    },
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _norm(v: Any) -> str:
    if isinstance(v, list):
        v = " ".join(str(x) for x in v)
    return " ".join(str(v or "").split())


def _load(export: Path, receipt: Path, schema: str, tag: str) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, Any]]:
    rec = _read(receipt)
    if rec.get("schema_version") != schema or rec.get("tasks") != 24 or len(rec.get("task_id_by_worksheet_code") or {}) != 24:
        raise ValueError(f"invalid {tag} receipt")
    rows = _read(export)
    if not isinstance(rows, list) or len(rows) != 24:
        raise ValueError(f"{tag} export must have 24 tasks")
    out = {}
    for t in rows:
        d = t.get("data") or {}
        code = d.get("worksheet_code")
        if code not in rec["task_id_by_worksheet_code"] or int(rec["task_id_by_worksheet_code"][code]) != int(t.get("id") or 0):
            raise ValueError(f"{tag} worksheet binding mismatch")
        key = (str(d.get("family_id")), str(d.get("variant_type")))
        if key in out:
            raise ValueError(f"{tag} duplicate key")
        anns = [a for a in t.get("annotations") or [] if not a.get("was_cancelled")]
        if len(anns) != 1:
            raise ValueError(f"{tag} requires one active annotation")
        vals = {}
        for item in anns[0].get("result") or []:
            name = item.get("from_name")
            if name and name in FIELDS:
                vals[name] = _norm((item.get("value") or {}).get("text", []))
        missing = [f for f in FIELDS if not vals.get(f)]
        if missing:
            raise ValueError(f"{tag} missing fields {missing}")
        out[key] = {"task_id": t["id"], "completed_by": anns[0].get("completed_by"), "fields": vals}
    if len(out) != 24:
        raise ValueError(f"{tag} must cover 24 keys")
    return out, {
        "project_id": rec["project_id"],
        "export_sha256": hashlib.sha256(export.read_bytes()).hexdigest(),
        "receipt_sha256": hashlib.sha256(receipt.read_bytes()).hexdigest(),
    }


def build() -> dict[str, Any]:
    rev = {f["family_id"]: f for f in _read(REVISIONS)["families"]}
    if set(rev) != set(DECISIONS):
        raise ValueError("decision keys do not match v2 families")
    clean_by_id = {p["proposed_family_id"]: p for task in _read(CLEAN)["by_task"].values() for p in task}
    a, a_prov = _load(EXPORT_A, RECEIPT_A, "pace-dev-pilot-supplementary-resourced-revisions-v2-review-a-upload-v1", "A")
    b, b_prov = _load(EXPORT_B, RECEIPT_B, "pace-dev-pilot-supplementary-resourced-revisions-v2-review-b-upload-v1", "B")
    if set(a) != set(b):
        raise ValueError("A/B key mismatch")
    families = []
    for fid in sorted(rev):
        dec = DECISIONS[fid]
        variants = {}
        for vt in ("base", "condition_change", "invariant_control"):
            key = (fid, vt)
            variants[vt] = {
                "a_scope": a[key]["fields"]["scope_validity"][:400],
                "b_scope": b[key]["fields"]["scope_validity"][:400],
                "a_decision": a[key]["fields"]["decision_basis"][:400],
                "b_decision": b[key]["fields"]["decision_basis"][:400],
            }
        families.append({
            "family_id": fid,
            "task_id": clean_by_id[fid]["task_id"],
            "coverage_dimension": clean_by_id[fid]["coverage_dimension"],
            "intended_change_axis": rev[fid]["intended_change_axis"],
            "decision": dec["decision"],
            "rationale": dec["rationale"],
            "caveats": dec["caveats"],
            "variant_review_excerpts": variants,
        })
    pass_count = sum(1 for f in families if f["decision"] == "pass_with_caveats")
    revise_count = len(families) - pass_count
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_v2_resourced_family_a_b_adjudication_not_hidden_execution",
        "status": f"v2_review_adjudicated_{pass_count}_pass_with_caveats_{revise_count}_revise_before_gold",
        "adjudicator": "lead_model_reconciliation_of_project_150_151_annotations",
        "third_party_human_arbitration": False,
        "family_count": 8,
        "pass_with_caveats": pass_count,
        "revise_before_gold": revise_count,
        "families": families,
        "gold_inferred": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {"a": a_prov, "b": b_prov},
    }


def render_markdown(r: dict[str, Any]) -> str:
    lines = [
        "# 8 族阻塞重选修订 v2 双审 A/B 裁定",
        "",
        f"**状态：** `{r['status']}`；8 族中 `pass_with_caveats={r['pass_with_caveats']}`、`revise_before_gold={r['revise_before_gold']}`。",
        "",
        "- 这是对项目 150/151 复核标注的模型主导核对，不是第三方独立人工仲裁，也不构成人类临床签核。",
        "",
    ]
    for f in r["families"]:
        lines.append(f"- **{f['family_id']}**（{f['coverage_dimension']}）：`{f['decision']}` — {f['rationale']}")
        if f["caveats"]:
            lines.append("  - caveats: " + "; ".join(f["caveats"]))
    lines += ["", "`gold_frozen=false`、`hidden_execution_allowed=false`。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    report = build()
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "pass": report["pass_with_caveats"], "revise": report["revise_before_gold"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

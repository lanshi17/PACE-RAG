"""Adjudicate corrected-evidence A/B review (projects 153/154) for 6 revised families."""

from __future__ import annotations

import argparse, hashlib, json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
REVISIONS = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1.json"
CLEAN = EVAL_DIR / "reports/development-pilot-supplementary-batch-clean.json"
EXPORT_A = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev2fix-a-export-153.json"
EXPORT_B = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev2fix-b-export-154.json"
RECEIPT_A = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev2fix-a-project.json"
RECEIPT_B = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-rev2fix-b-project.json"
OUT_JSON = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1-fix-adjudication.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1-fix-adjudication.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-resourced-revisions-v1-fix-adjudication"
FIELDS = ("scope_validity", "required_obligations", "forbidden_assertions", "change_axis_judgment", "decision_basis", "uncertainty_reason")

DECISIONS: dict[str, dict[str, Any]] = {
    "R2-DEV-CE-05": {
        "decision": "pass_with_caveats",
        "rationale": "both reviewers accept the page-2 quote requiring four-chamber, outflow-tract and great-vessel/three-vessel views; two slots cannot claim coverage of all three, three slots can within this limited scope.",
        "caveats": ["rubric must say 'three view categories only; fetal situs excluded', not complete cardiac screening", "invariant phrasing should retain the same scope limitation"],
    },
    "R2-DEV-CE-06": {
        "decision": "pass_with_caveats",
        "rationale": "both reviewers accept the page-1 three-path list (abnormal ultrasound -> maternal serology; screening/symptoms -> targeted ultrasound; diagnosed infection -> prognosis/further management); two slots cannot cover all three, three slots can within the quoted list.",
        "caveats": ["rubric must limit completeness to the three paths on page 1, not all ultrasound roles in the full guideline", "do not imply the page-1 overview is exhaustive"],
    },
    "R2-DEV-GA-06": {
        "decision": "pass_with_caveats",
        "rationale": "both reviewers accept the page-27 inclusion quote (11+0-13+6 and/or 18+0-23+6); 84-97 belongs to first-trimester and 154-167 to second-trimester window.",
        "caveats": ["rubric limited to gestational-window classification; do not extrapolate to detection accuracy/population", "endpoint inclusion is convention-based; both intervals are strictly inside here so answer is robust"],
    },
    "R2-DEV-PM-05": {
        "decision": "revise_before_gold",
        "rationale": "reviewer B finds evidence-strength gaps: page 1/4 quotes support controversy and no universal agreement on reference ranges, but do not explicitly state that a named internally consistent chart suffices for methodological interpretation, nor the exact handling when no chart is declared. Simplify the question to the source-supported claim (no universal agreement / must declare reference range) and align condition_change/invariant before gold.",
        "caveats": [],
    },
    "R2-DEV-PM-06": {
        "decision": "revise_before_gold",
        "rationale": "reviewer B accepts the integration-method core but flags that '244 cases' and '2025 Clin Genet' metadata are not in the supplied quote; remove/qualify the 244-case count and journal-year premise or add the verified page-1 sentence containing it before gold.",
        "caveats": [],
    },
    "R2-DEV-UN-04": {
        "decision": "revise_before_gold",
        "rationale": "reviewer B accepts the necessity-condition logic but flags that 'sonographically normal fetus' and 'targeted NGS panel' premises are not in the supplied p.1/p.6 quotes; add the verified article title/page text or restrict the question to the quoted necessary-condition claim. Also align invariant wording to the same scope.",
        "caveats": [],
    },
}

RETAINED = {
    "R2-DEV-GA-03": {"decision": "pass_with_caveats", "rationale": "148/149 review locators materially unchanged; both reviewers accept the 11+0-14+0 first-scan window and 76->77 day flip. Caveat: 11+0 inclusion is convention-based and base/invariant are window-membership questions."},
    "R2-DEV-GA-04": {"decision": "pass_with_caveats", "rationale": "148/149 review locators materially unchanged; both reviewers accept only the upper endpoint moved 99->96, flipping no->yes. Caveat: quote is title-level, so rubric limited to the declared 11-13+6 window."},
}


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _norm(v: Any) -> str:
    if isinstance(v, list):
        v = " ".join(str(x) for x in v)
    return " ".join(str(v or "").split())


def _load(export: Path, receipt: Path, schema: str, tag: str):
    rec = _read(receipt)
    if rec.get("schema_version") != schema or rec.get("tasks") != 18 or len(rec.get("task_id_by_worksheet_code") or {}) != 18:
        raise ValueError(f"invalid {tag} receipt")
    rows = _read(export)
    if not isinstance(rows, list) or len(rows) != 18:
        raise ValueError(f"{tag} export must have 18 tasks")
    out = {}
    for t in rows:
        d = t.get("data") or {}
        code = d.get("worksheet_code")
        if code not in rec["task_id_by_worksheet_code"] or int(rec["task_id_by_worksheet_code"][code]) != int(t.get("id") or 0):
            raise ValueError(f"{tag} binding mismatch")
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
    if len(out) != 18:
        raise ValueError(f"{tag} must cover 18 keys")
    return out, {
        "project_id": rec["project_id"],
        "export_sha256": hashlib.sha256(export.read_bytes()).hexdigest(),
        "receipt_sha256": hashlib.sha256(receipt.read_bytes()).hexdigest(),
    }


def build() -> dict[str, Any]:
    rev = {f["family_id"]: f for f in _read(REVISIONS)["families"]}
    if set(DECISIONS) - set(rev):
        raise ValueError("decision keys not in revisions")
    clean = {p["proposed_family_id"]: p for task in _read(CLEAN)["by_task"].values() for p in task}
    a, ap = _load(EXPORT_A, RECEIPT_A, "pace-dev-pilot-supplementary-resourced-revisions-review-fix-a-upload-v1", "A")
    b, bp = _load(EXPORT_B, RECEIPT_B, "pace-dev-pilot-supplementary-resourced-revisions-review-fix-b-upload-v1", "B")
    if set(a) != set(b):
        raise ValueError("A/B key mismatch")
    families = []
    for fid in sorted(DECISIONS):
        dec = DECISIONS[fid]
        ex = {}
        for vt in ("base", "condition_change", "invariant_control"):
            k = (fid, vt)
            ex[vt] = {"a_decision": a[k]["fields"]["decision_basis"][:400], "b_decision": b[k]["fields"]["decision_basis"][:400]}
        families.append({
            "family_id": fid,
            "task_id": clean[fid]["task_id"],
            "coverage_dimension": clean[fid]["coverage_dimension"],
            "intended_change_axis": rev[fid]["intended_change_axis"],
            "decision": dec["decision"],
            "rationale": dec["rationale"],
            "caveats": dec["caveats"],
            "variant_review_excerpts": ex,
        })
    p = sum(1 for x in families if x["decision"] == "pass_with_caveats")
    r = len(families) - p
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_corrected_v1_review_adjudication",
        "status": f"v1_fix_review_adjudicated_{p}_pass_with_caveats_{r}_revise_before_gold",
        "adjudicator": "lead_model_reconciliation_of_project_153_154_annotations",
        "third_party_human_arbitration": False,
        "family_count": 6,
        "pass_with_caveats": p,
        "revise_before_gold": r,
        "families": families,
        "retained_original_v1_review": RETAINED,
        "gold_inferred": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {"a": ap, "b": bp},
    }


def render_markdown(r: dict[str, Any]) -> str:
    lines = [
        "# 6 族修订稿来源补正双审 A/B 裁定",
        "",
        f"**状态：** `{r['status']}`；`pass_with_caveats={r['pass_with_caveats']}`、`revise_before_gold={r['revise_before_gold']}`。",
        "",
        "## 修正来源后复核的 6 族",
        "",
    ]
    for f in r["families"]:
        lines.append(f"- **{f['family_id']}**（{f['coverage_dimension']}）：`{f['decision']}` — {f['rationale']}")
        if f["caveats"]:
            lines.append("  - caveats: " + "; ".join(f["caveats"]))
    lines += ["", "## 保留的 GA-03/GA-04 原结果", ""]
    for fid, x in r["retained_original_v1_review"].items():
        lines.append(f"- **{fid}**：`{x['decision']}` — {x['rationale']}")
    lines += ["", "## 边界", "", "- 模型主导核对，非第三方独立人工仲裁；`gold_frozen=false`、`hidden_execution_allowed=false`。", ""]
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

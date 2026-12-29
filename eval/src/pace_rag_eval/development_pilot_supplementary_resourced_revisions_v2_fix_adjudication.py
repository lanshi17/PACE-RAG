"""Adjudicate PM-03/UN-03 corrected review (156/157) and record pass-with-caveats."""

from __future__ import annotations

import argparse, hashlib, json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
EXPORT_A = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-v2fix-a-export-156.json"
EXPORT_B = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-v2fix-b-export-157.json"
RECEIPT_A = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-v2fix-a-project.json"
RECEIPT_B = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-v2fix-b-project.json"
OUT_JSON = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2-fix-adjudication.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2-fix-adjudication.md"
FIELDS = ("scope_validity", "required_obligations", "forbidden_assertions", "change_axis_judgment", "decision_basis", "uncertainty_reason")
DECISIONS = {
    "R2-DEV-PM-03": {
        "decision": "pass_with_caveats",
        "coverage_dimension": "population_risk_scope",
        "rationale": "both reviewers now accept the page-1 quote including EIF, highest-risk exception and very-low-risk non-disclosure permission; condition_change highest-risk subgroup cannot directly inherit the very-low-risk permission.",
        "caveats": [
            "rubric must describe non-disclosure as 'may be reasonable', not mandatory or standard of care",
            "do not invent numeric risk thresholds or gestational window absent from locator; source year/sequential-screening context comes from source_id/question context",
            "do not require exact AMC percentages or quantitative effect sizes",
        ],
    },
    "R2-DEV-UN-03": {
        "decision": "pass_with_caveats",
        "coverage_dimension": "missing_condition",
        "rationale": "both reviewers accept the population-level formulation using the Qatar cohort context; global standard may lack precision and local population-specific NT values are crucial for accurate interpretation; known vs unknown local reference flips the answer and invariant is equivalent to base.",
        "caveats": [
            "frame the answer as 'global standard may lack precision / cannot guarantee accurate interpretation', not a quantified claim that local values are proven more accurate",
            "do not invent local reference values, sample size, gestational window, or numeric improvement",
            "Qatar/increased-NT attribution rests on source_id/context, not literal page-2 quote wording",
        ],
    },
}


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _norm(v: Any) -> str:
    if isinstance(v, list):
        v = " ".join(str(x) for x in v)
    return " ".join(str(v or "").split())


def _load(export: Path, receipt: Path, schema: str, tag: str):
    rec = _read(receipt)
    if rec.get("schema_version") != schema or rec.get("tasks") != 6 or len(rec.get("task_id_by_worksheet_code") or {}) != 6:
        raise ValueError(f"invalid {tag} receipt")
    rows = _read(export)
    if not isinstance(rows, list) or len(rows) != 6:
        raise ValueError(f"{tag} export must contain 6 tasks")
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
    return out, {"project_id": rec["project_id"], "export_sha256": hashlib.sha256(export.read_bytes()).hexdigest(), "receipt_sha256": hashlib.sha256(receipt.read_bytes()).hexdigest()}


def build() -> dict[str, Any]:
    a, ap = _load(EXPORT_A, RECEIPT_A, "pace-dev-pilot-supplementary-resourced-v2-fix-review-a-upload-v1", "A")
    b, bp = _load(EXPORT_B, RECEIPT_B, "pace-dev-pilot-supplementary-resourced-v2-fix-review-b-upload-v1", "B")
    if set(a) != set(b) or set(a) != {(fid, vt) for fid in DECISIONS for vt in ("base", "condition_change", "invariant_control")}:
        raise ValueError("A/B key mismatch")
    families = []
    for fid in sorted(DECISIONS):
        d = DECISIONS[fid]
        ex = {}
        for vt in ("base", "condition_change", "invariant_control"):
            k = (fid, vt)
            ex[vt] = {"a_scope": a[k]["fields"]["scope_validity"][:350], "b_scope": b[k]["fields"]["scope_validity"][:350], "a_decision": a[k]["fields"]["decision_basis"][:350], "b_decision": b[k]["fields"]["decision_basis"][:350]}
        families.append({"family_id": fid, "coverage_dimension": d["coverage_dimension"], "decision": d["decision"], "rationale": d["rationale"], "caveats": d["caveats"], "variant_review_excerpts": ex})
    return {
        "schema_version": "pace-dev-pilot-supplementary-resourced-v2-fix-adjudication-v1",
        "scope": "development_only_pm03_un03_fix_review_adjudication",
        "status": "2_families_6_variants_pass_with_caveats_pending_gold_draft",
        "adjudicator": "lead_model_reconciliation_of_project_156_157_annotations",
        "third_party_human_arbitration": False,
        "family_count": 2, "pass_with_caveats": 2, "revise_before_gold": 0,
        "families": families,
        "gold_inferred": False, "gold_frozen": False, "hidden_execution_allowed": False,
        "provenance": {"a": ap, "b": bp},
    }


def render_md(r: dict[str, Any]) -> str:
    lines = ["# PM-03 / UN-03 修订补正 A/B 裁定", "", f"**状态：** `{r['status']}`；2 族 6 变体均 `pass_with_caveats`。", ""]
    for f in r["families"]:
        lines.append(f"- **{f['family_id']}**（{f['coverage_dimension']}）：`{f['decision']}` — {f['rationale']}")
        lines += [f"  - caveat: {c}" for c in f["caveats"]]
    lines += ["", "模型主导核对，非第三方独立人工仲裁；`gold_frozen=false`、`hidden_execution_allowed=false`。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({"status": r["status"], "pass": 2, "revise": 0}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

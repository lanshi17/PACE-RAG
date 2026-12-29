"""Adjudicate PM-05/PM-06/UN-04 second-revision review (projects 159/160)."""

from __future__ import annotations

import argparse, hashlib, json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
EXPORT_A = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-v1fix2-a-export-159.json"
EXPORT_B = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-v1fix2-b-export-160.json"
RECEIPT_A = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-v1fix2-a-project.json"
RECEIPT_B = REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-v1fix2-b-project.json"
OUT_JSON = R / "development-pilot-supplementary-resourced-revisions-v1-fix2-adjudication.json"
OUT_MD = R / "development-pilot-supplementary-resourced-revisions-v1-fix2-adjudication.md"
FIELDS = ("scope_validity", "required_obligations", "forbidden_assertions", "change_axis_judgment", "decision_basis", "uncertainty_reason")
DECISIONS = {
    "R2-DEV-PM-05": {
        "decision": "pass_with_caveats",
        "coverage_dimension": "method_reference_compatibility",
        "rationale": "both reviewers accept the 2016 BJOG source showing INTERGROWTH-21st replacement changes AC/HC/FL Z-scores and creates small-fetal-size misdiagnosis risk; retaining the same standard removes the replacement exposure.",
        "caveats": [
            "rubric must not assert percentile thresholds, sample size or gestational window absent from page-1 quote",
            "answer is qualitative direction, not an effect size; 'same batch' wording is not verbatim in quote",
            "condition_change flip is logical counterfactual, not a reported no-replacement arm",
        ],
    },
    "R2-DEV-PM-06": {
        "decision": "pass_with_caveats",
        "coverage_dimension": "method_reference_compatibility",
        "rationale": "both reviewers accept the integrated pES + longitudinal ultrasound phenotyping design from the page-1 title/abstract; exome-only without phenotyping does not meet the described integrated method.",
        "caveats": [
            "rubric must not assert sample size, yield values, gestational window, or consanguineous-cohort extrapolation",
            "avoid claiming a literal 'simultaneous reporting' spec; say exome results and longitudinal phenotyping used together",
        ],
    },
    "R2-DEV-UN-04": {
        "decision": "pass_with_caveats",
        "coverage_dimension": "sufficient_information_control",
        "rationale": "both reviewers accept the necessary-condition framing backed by page-1 title (sonographically normal fetuses; targeted fetal NGS panel) and the requires sentence plus page-6 counseling text.",
        "caveats": [
            "phrase the requires sentence as the article's stated requirement, not necessarily a study conclusion section",
            "do not assert panel gene list, gestational window, sample size or outcome metrics",
            "page-6 counseling is carrier-finding oriented; do not extrapolate to all disease categories",
        ],
    },
}


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _norm(v: Any) -> str:
    return " ".join(str(v or "").split()) if not isinstance(v, list) else " ".join(str(x) for x in v)


def _load(export: Path, receipt: Path, schema: str, tag: str):
    rec = _read(receipt)
    if rec.get("schema_version") != schema or rec.get("tasks") != 9 or len(rec.get("task_id_by_worksheet_code") or {}) != 9:
        raise ValueError(f"invalid {tag} receipt")
    rows = _read(export)
    if not isinstance(rows, list) or len(rows) != 9:
        raise ValueError(f"{tag} export must contain 9 tasks")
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
    a, ap = _load(EXPORT_A, RECEIPT_A, "pace-dev-pilot-supplementary-resourced-v1-fix2-review-a-upload-v1", "A")
    b, bp = _load(EXPORT_B, RECEIPT_B, "pace-dev-pilot-supplementary-resourced-v1-fix2-review-b-upload-v1", "B")
    if set(a) != set(b) or set(a) != {(f, v) for f in DECISIONS for v in ("base", "condition_change", "invariant_control")}:
        raise ValueError("A/B key mismatch")
    fams = []
    for fid in sorted(DECISIONS):
        d = DECISIONS[fid]
        ex = {}
        for vt in ("base", "condition_change", "invariant_control"):
            k = (fid, vt)
            ex[vt] = {"a_scope": a[k]["fields"]["scope_validity"][:300], "b_scope": b[k]["fields"]["scope_validity"][:300]}
        fams.append({"family_id": fid, "coverage_dimension": d["coverage_dimension"], "decision": d["decision"], "rationale": d["rationale"], "caveats": d["caveats"], "variant_review_excerpts": ex})
    return {
        "schema_version": "pace-dev-pilot-supplementary-resourced-v1-fix2-adjudication-v1",
        "scope": "development_only_pm05_pm06_un04_fix2_review_adjudication",
        "status": "3_families_9_variants_pass_with_caveats_pending_gold_draft",
        "adjudicator": "lead_model_reconciliation_of_project_159_160_annotations",
        "third_party_human_arbitration": False,
        "family_count": 3, "pass_with_caveats": 3, "revise_before_gold": 0,
        "families": fams,
        "gold_inferred": False, "gold_frozen": False, "hidden_execution_allowed": False,
        "provenance": {"a": ap, "b": bp},
    }


def render_md(r: dict[str, Any]) -> str:
    lines = ["# PM-05 / PM-06 / UN-04 修订补正 A/B 裁定", "", f"**状态：** `{r['status']}`。", ""]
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
    print(json.dumps({"status": r["status"], "pass": 3, "revise": 0}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

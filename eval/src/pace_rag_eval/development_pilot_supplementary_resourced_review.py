"""Source-grounding review of the 19 re-sourced supplementary drafts."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
DRAFTS_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-resourced-drafts-v1.json"
MANIFEST_DEFAULT = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-resourced-review.json"
MD_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-resourced-review.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-resourced-review-v1"
CHECKS = {
    "R2-DEV-CE-03": ["mid-trimester", "routine"],
    "R2-DEV-CE-04": ["intrapartum", "labor"],
    "R2-DEV-CE-05": ["four-chamber", "outflow", "three-vessel"],
    "R2-DEV-CE-06": ["congenital", "serolog", "ultrasound"],
    "R2-DEV-GA-03": ["11 + 0", "14 + 0"],
    "R2-DEV-GA-04": ["11 – 13+6", "posterior fossa"],
    "R2-DEV-GA-05": ["before 11 weeks", "early increased"],
    "R2-DEV-GA-06": ["first and second trimester"],
    "R2-DEV-PM-03": ["soft marker", "second trimester", "trisomy 21"],
    "R2-DEV-PM-04": ["transvaginal", "transabdominal"],
    "R2-DEV-PM-05": ["reference ranges", "growth standards", "Doppler"],
    "R2-DEV-PM-06": ["phenotyp", "exome"],
    "R2-DEV-UN-03": ["cell-free DNA", "negative", "nuchal translucency"],
    "R2-DEV-UN-04": ["variant", "counseling", "clinical relevance"],
    "R2-DEV-UN-05": ["CMA", "first-tier", "structural anomalies"],
    "R2-DEV-UN-06": ["positive NIPT", "soft markers", "PPV"],
    "R2-DEV-VC-03": ["2005", "2013", "cardiac"],
    "R2-DEV-VC-06": ["3.0", "3.4", "invasive"],
    "R2-DEV-VC-07": ["KBG", "parental", "variant"],
}


def _norm(text: str) -> str:
    return re.sub(r"[‐‑‒–—−]", "-", text).lower()


def build_review(drafts_path: Path = DRAFTS_DEFAULT, manifest_path: Path = MANIFEST_DEFAULT) -> dict[str, Any]:
    drafts = json.loads(drafts_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    docs = {d["source_id"]: d for d in manifest.get("documents", []) if d.get("status") in {"ok", "partial"}}
    families = []
    for fam in drafts["families"]:
        fid = fam["family_id"]
        corpus_text = ""
        for src in fam["source_evidence_ids"]:
            if src not in docs:
                raise ValueError(f"{fid}: source {src} not in frozen corpus")
            p = REPO_ROOT / "eval/src/benchmark/data/corpus_expansion_v1" / docs[src]["input_file"]
            corpus_text += _norm(p.read_text(encoding="utf-8")) + "\n"
        checks = {}
        for term in CHECKS[fid]:
            checks[term] = _norm(term) in corpus_text
        if not all(checks.values()):
            raise ValueError(f"{fid}: source grounding keyword failed: {checks}")
        families.append(
            {
                "family_id": fid,
                "source_evidence_ids": fam["source_evidence_ids"],
                "intended_change_axis": fam["intended_change_axis"],
                "axis_changed_from_proposal": fam["axis_changed_from_proposal"],
                "axis_changed_reason": fam.get("axis_changed_reason"),
                "source_grounding_checks": checks,
                "clinical_review_status": "source_grounding_passed_pending_independent_double_review",
                "required_review_focus": [
                    "confirm base/invariant paraphrase equivalence",
                    "confirm condition_change only changes one source-supported fact and flips obligation/answer",
                    "confirm locator/page quotes and source license/clinical relevance",
                ],
                "review_flag": "axis_changed_from_proposal" if fam["axis_changed_from_proposal"] else None,
                "gold_inferred": False,
            }
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_resourced_supplementary_draft_source_grounding_review",
        "status": "19_resourced_families_source_grounding_passed_pending_independent_double_review",
        "family_count": len(families),
        "variant_count": sum(len(f["variants"]) for f in drafts["families"]),
        "axis_changed_family_count": sum(1 for f in families if f["axis_changed_from_proposal"]),
        "families": families,
        "cleared_for_independent_double_review_count": len(families),
        "blocked_count": 0,
        "unresolved_keyword_check_count": 0,
        "clinical_reviewer": "model-assisted source-grounding review; pending independent double review and gold review",
        "canonical_modified": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 19 个重新选源补充开发族来源核验复核",
        "",
        f"**状态：** `{report['status']}`；家族 {report['family_count']}，其中轴变更 {report['axis_changed_family_count']} 族待独立双审重点复核。",
        "",
    ]
    for f in report["families"]:
        lines.append(f"- `{f['family_id']}` sources={f['source_evidence_ids']} axis=`{f['intended_change_axis']}` axis_changed={f['axis_changed_from_proposal']} checks={f['source_grounding_checks']}")
    lines += ["", "## 边界", "", "关键词来源核验不等同于独立临床双审或 gold 审查；所有 19 族仍需逐篇 locator/引文、条件判别力和许可/临床相关性复核。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drafts", type=Path, default=DRAFTS_DEFAULT)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    parser.add_argument("--md-out", type=Path, default=MD_DEFAULT)
    args = parser.parse_args(argv)
    report = build_review(args.drafts, args.manifest)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.md_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "families": report["family_count"], "axis_changed": report["axis_changed_family_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

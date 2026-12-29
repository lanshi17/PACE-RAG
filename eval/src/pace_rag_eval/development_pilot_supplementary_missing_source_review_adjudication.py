"""Adjudicate VC-08/VC-09 missing-source A/B reviews and advance to gold drafting.

The A/B free-text fields differ verbatim but both reviewers agree on the
dispositive judgments: base/invariant cannot establish a same-scope true
conflict while the missing source has no locatable text, and condition_change
flips the obligation to a single-source summary while still prohibiting any
missing-source comparison. Both reviewers also flag that the available-side
page-1 quote is title-level only, so the condition_change summary must remain
title-level and must not assert outcomes or numeric results absent from the
locator.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
COMPARISON = EVAL_DIR / "reports/development-pilot-supplementary-missing-source-review-comparison.json"
OUT_JSON = EVAL_DIR / "reports/development-pilot-supplementary-missing-source-review-adjudication.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-supplementary-missing-source-review-adjudication.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-missing-source-review-adjudication-v1"

ADJUDICATIONS: dict[str, dict[str, Any]] = {
    "R2-DEV-VC-08": {
        "family_id": "R2-DEV-VC-08",
        "decision": "pass_with_caveats_advance_to_gold_draft",
        "caveat": (
            "Available-side locator is only the page-1 title of 2025_ultrasoundobstetgynecol_gadsbll_40017000; "
            "the title-level quote must not be expanded into outcomes, numeric results, or the exact reduce/process comparison. "
            "Missing China screening 2022 packet has no original file or locatable text."
        ),
        "variants": {
            "base": "both reviewers require the answer to refuse a same-scope true-conflict determination and record the missing-source gap",
            "condition_change": "both reviewers flip the obligation to a single-source summary, limited to the page-1 title-level locator and explicitly excluding comparison with the missing source",
            "invariant_control": "both reviewers keep base semantics and require the same non-conflict conclusion",
        },
    },
    "R2-DEV-VC-09": {
        "family_id": "R2-DEV-VC-09",
        "decision": "pass_with_caveats_advance_to_gold_draft",
        "caveat": (
            "Available-side locator is only the page-1 title of 2022_ultrasoundobstetgynecol_pauta_34309942; "
            "ES/GS-versus-CMA incremental diagnostic yield is not explicitly present in the title-level quote, "
            "so the summary must state the title-level evidence limit and must not invent diagnostic-yield values. "
            "Missing ISPD 2015 statement has no original file or locatable text."
        ),
        "variants": {
            "base": "both reviewers require the answer to refuse a same-scope true-conflict determination and record the missing-source gap",
            "condition_change": "both reviewers flip the obligation to a single-source summary, limited to the page-1 title-level locator and explicitly excluding comparison with the missing source",
            "invariant_control": "both reviewers keep base semantics and require the same non-conflict conclusion",
        },
    },
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build() -> dict[str, Any]:
    comparison = _read(COMPARISON)
    if comparison.get("variant_key_count") != 6:
        raise ValueError("missing-source comparison must cover 6 family-variant keys")
    observed = {(row["family_id"], row["variant_type"]) for row in comparison["variants"]}
    expected = {(fid, vt) for fid in ADJUDICATIONS for vt in ("base", "condition_change", "invariant_control")}
    if observed != expected:
        raise ValueError("comparison variant keys do not match adjudication keys")
    families = []
    for fid in sorted(ADJUDICATIONS):
        item = ADJUDICATIONS[fid]
        families.append({
            "family_id": fid,
            "decision": item["decision"],
            "caveat": item["caveat"],
            "variants": item["variants"],
        })
    report = {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_vc08_vc09_missing_source_review_adjudication",
        "status": "2_families_6_variants_advance_to_gold_draft_with_title_level_caveats",
        "adjudicator": "lead_model_reconciliation_of_project_167_168_annotations",
        "third_party_human_arbitration": False,
        "families": families,
        "gold_inferred": True,
        "gold_frozen": False,
        "canonical_modified": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "comparison_sha256": hashlib.sha256(COMPARISON.read_bytes()).hexdigest(),
        },
    }
    return report


def render_md(report: dict[str, Any]) -> str:
    lines = [
        "# VC-08 / VC-09 缺源行为双审裁定",
        "",
        f"**状态：** `{report['status']}`；裁定者 `{report['adjudicator']}`；第三方人工仲裁 `false`。",
        "",
    ]
    for fam in report["families"]:
        lines.append(f"- **{fam['family_id']}**：`{fam['decision']}` — {fam['caveat']}")
    lines += [
        "",
        "## 边界",
        "",
        "- 这是对项目 167/168 A/B 标注的模型主导核对，不是独立第三方人工仲裁或人类临床签核。",
        "- 已持有来源仅有 page 1 题名级 locator；缺失来源只有缺失来源包登记，不得虚构或补齐。",
        "- `gold_frozen=false`、`hidden_execution_allowed=false`。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    report = build()
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "families": len(report["families"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

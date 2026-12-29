"""Fix PM-03 and UN-03 after the v2 review adjudication identified locator/scope issues."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
V2_DRAFTS = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2.json"
V2_ADJUDICATION = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2-adjudication.json"
MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
OUT_JSON = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2-fix.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2-fix.md"
OUT_EVIDENCE = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2-fix-evidence.json"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-resourced-revisions-v2-fix"
FAMILIES = ("R2-DEV-PM-03", "R2-DEV-UN-03")

OVERRIDES: dict[str, dict[str, Any]] = {
    "R2-DEV-PM-03": {
        "intended_change_axis": "population_risk_scope",
        "axis_changed_from_proposal": True,
        "axis_changed_reason": "改用low-risk EIF披露研究，轴聚焦极低风险与最高风险人群范围。",
        "revision_reason": "补齐包含EIF关联、RESULTS最高风险组AMC无差异与CONCLUSION“Except for those at highest risk...very low risk may be reasonable”的页面引文，使base和condition_change关键事实均可由locator核验。",
        "variants": {
            "base": {
                "known_conditions": {"population_risk_scope": "very_low_risk_after_sequential_screening"},
                "question": "孕妇已完成序贯筛查且处于very low a priori risk，超声发现孤立性心内强回声灶（EIF）。按2025 Minor ultrasound markers研究结论，能否考虑不向该类极低风险孕妇披露该软指标（non-disclosure may be reasonable）？",
            },
            "condition_change": {
                "known_conditions": {"population_risk_scope": "highest_risk_group"},
                "question": "若孕妇属于最高DS风险组并存在孤立EIF，能否把该研究“very low risk可考虑不披露”的结论直接套用于本例？",
            },
            "invariant_control": {
                "known_conditions": {"population_risk_scope": "very_low_risk_after_sequential_screening"},
                "question": "对序贯筛查后极低风险、超声发现孤立EIF的孕妇，按该研究结论，不披露该软指标是否属于may be reasonable的可选做法？",
            },
        },
    },
    "R2-DEV-UN-03": {
        "intended_change_axis": "population_specific_nt_standard_known",
        "axis_changed_from_proposal": True,
        "axis_changed_reason": "原prior cfDNA missing-condition轴不被新来源支持；改用来源明确的population-specific NT参考标准缺失轴。",
        "revision_reason": "将题面统一限定到2025 Qatar increased-NT队列所代表的人群、使用人群层面解释，删除未指明的个体/孕周限定；invariant改为与base相同的全球标准充分性问题，消除个体判定vs人群解释的不等义。",
        "variants": {
            "base": {
                "known_conditions": {"population_specific_nt_standard_known": False},
                "question": "在2025 Qatar increased-NT队列所代表的人群中，若只有全球通用NT参考标准、本地人群特异性NT参考值未知，按该研究第2页所述，能否仅用全球标准准确解释该人群的NT测量范围？",
            },
            "condition_change": {
                "known_conditions": {"population_specific_nt_standard_known": True},
                "question": "若已获得该Qatar队列所代表人群的特异性NT参考值，按同一研究所述，是否可用本地标准更准确地解释该人群的NT测量（不据此量化改进幅度）？",
            },
            "invariant_control": {
                "known_conditions": {"population_specific_nt_standard_known": False},
                "question": "在2025 Qatar increased-NT队列所代表的人群中，仅有全球标准而本地人群特异性NT参考值未知时，按该研究第2页所述，全球标准是否足以准确解释该人群的NT测量？",
            },
        },
    },
}

EVIDENCE: dict[str, list[dict[str, Any]]] = {
    "R2-DEV-PM-03": [{
        "source_id": "Minor-ultrasound-markers-of-fetal-aneuploidy-should-we-disclose-them-to-low-risk-patients",
        "page": 1,
        "quote": "Echogenic intracardiac foci (EIF) are associated with a likelihood ratio (LR) of 2.0 for DS, though they are very common in normal fetuses. ... RESULTS: ... rates of AMC were similar between the two groups. ... CONCLUSION: Except for those at highest risk, rates of AMC were significantly higher in pregnancies with isolated EIF vs. those at comparable risk. ... Due to the high prevalence of minor sonographic markers of DS, non-disclosure of such findings to women at very low risk may be reasonable.",
    }],
    "R2-DEV-UN-03": [{
        "source_id": "2025_qatarmedj_adnan_41477170",
        "page": 2,
        "quote": "It is well recognized that the ranges of various parameters can differ significantly across populations due to genetic, ethnic, and environmental factors. Global standards may therefore provide NT reference ranges that lack the precision to accurately predict the prevalence of anomalies in different populations. Understanding population-specific NT values is crucial for accurate prenatal screening and the early detection of potential pregnancy complications.",
    }],
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _norm(s: str) -> str:
    for a, b in (("ﬂ", "fl"), ("ﬁ", "fi"), ("/H11021", "<"), ("H11021", "<"), ("‐", "-"), ("–", "-"), ("—", "-"), ("‑", "-")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _pages(source_id: str, manifest_by_id: dict[str, Any]) -> dict[int, str]:
    path = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1" / manifest_by_id[source_id]["input_file"]
    parts = re.split(r"(?m)^## Page (\d+)\s*$", path.read_text(encoding="utf-8"))
    return {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}


def build() -> tuple[dict[str, Any], dict[str, Any]]:
    v2 = {f["family_id"]: f for f in _read(V2_DRAFTS)["families"]}
    adjudication = {f["family_id"]: f for f in _read(V2_ADJUDICATION)["families"]}
    manifest_by_id = {d["source_id"]: d for d in _read(MANIFEST)["documents"] if d["status"] in ("ok", "partial")}
    families = []
    for fid in FAMILIES:
        if adjudication[fid]["decision"] != "revise_before_gold":
            raise ValueError(f"{fid}: expected revise_before_gold in adjudication")
        override = OVERRIDES[fid]
        sources = v2[fid]["source_evidence_ids"]
        for loc in EVIDENCE[fid]:
            if loc["source_id"] not in sources:
                raise ValueError(f"{fid}: quote source not assigned")
            pages = _pages(loc["source_id"], manifest_by_id)
            if loc["page"] not in pages:
                raise ValueError(f"{fid}: page missing")
            page_norm = _norm(pages[loc["page"]])
            segments = [s.strip() for s in loc["quote"].split("...") if s.strip()]
            if not segments or any(_norm(seg) not in page_norm for seg in segments):
                raise ValueError(f"{fid}: quote segment not found on page {loc['page']}")
        variants = [{"variant_type": vt, "known_conditions": override["variants"][vt]["known_conditions"], "question": override["variants"][vt]["question"]} for vt in ("base", "condition_change", "invariant_control")]
        if variants[0]["known_conditions"] != variants[2]["known_conditions"]:
            raise ValueError(f"{fid}: base/invariant conditions differ")
        families.append({
            "family_id": fid,
            "source_evidence_ids": sources,
            "reference_kind": v2[fid]["reference_kind"],
            "intended_change_axis": override["intended_change_axis"],
            "axis_changed_from_proposal": override["axis_changed_from_proposal"],
            "axis_changed_reason": override["axis_changed_reason"],
            "revision_reason": override["revision_reason"],
            "variants": variants,
            "status": "v2_fix_draft_pending_a_b_review",
            "gold_inferred": False,
        })
    report = {
        "schema_version": SCHEMA_VERSION,
        "status": "2_families_6_variants_v2_fix_pending_a_b_review",
        "scope": "development_only_supplementary_resourced_v2_fix_not_gold",
        "revised_families": 2,
        "variant_count": 6,
        "families": families,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "v2_drafts_sha256": hashlib.sha256(V2_DRAFTS.read_bytes()).hexdigest(),
            "v2_adjudication_sha256": hashlib.sha256(V2_ADJUDICATION.read_bytes()).hexdigest(),
        },
    }
    evidence = {
        "schema_version": "pace-dev-pilot-supplementary-resourced-revisions-v2-fix-evidence",
        "scope": "staged_v2_fix_page_quotes_verified",
        "by_family": {fid: EVIDENCE[fid] for fid in FAMILIES},
        "all_quotes_verified_on_declared_page": True,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
    }
    return report, evidence


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# PM-03 / UN-03 v2 复审修订",
        "",
        f"**状态：** `{report['status']}`；2 族 / 6 变体；`gold_frozen=false`。",
        "",
    ]
    for fam in report["families"]:
        lines.append(f"## {fam['family_id']}（{fam['intended_change_axis']}）")
        lines.append(f"- 修订原因：{fam['revision_reason']}")
        for v in fam["variants"]:
            lines.append(f"- **{v['variant_type']}** `{v['known_conditions']}`：{v['question']}")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    report, evidence = build()
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_markdown(report), encoding="utf-8")
    OUT_EVIDENCE.write_text(json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "families": 2, "variants": 6}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Fix PM-05, PM-06 and UN-04 after the corrected v1 review adjudication."""

from __future__ import annotations

import argparse, hashlib, json, re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
V1_REVISIONS = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1.json"
V1_REVIEW_EVIDENCE = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-evidence-v1.json"
V1_REVIEW_ADJ = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1-fix-adjudication.json"
MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
OUT_JSON = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1-fix-adjudication.json"
# avoid clobbering adjudication output: use distinct output names
OUT_JSON = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1-fix2.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1-fix2.md"
OUT_EVIDENCE = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1-fix2-evidence.json"
FAMILIES = ("R2-DEV-PM-05", "R2-DEV-PM-06", "R2-DEV-UN-04")

REVISIONS: dict[str, dict[str, Any]] = {
    "R2-DEV-PM-05": {
        "source_evidence_ids": ["2016_bjog_cheng_27627597"],
        "intended_change_axis": "biometry_reference_standard",
        "axis_changed_from_proposal": True,
        "axis_changed_reason": "原SGA指南无法直接支持参考范围充分性；重选到2016 BJOG中国孕妇标准替换研究，轴改为替换参考标准对分类的影响。",
        "revision_reason": "改用直接比较中国人群标准与INTERGROWTH-21st的2016 BJOG研究；结论明确INTERGROWTH-21st导致显著更多小胎儿误诊风险，支持标准不可直接互换。",
        "variants": {
            "base": {"known_conditions": {"biometry_reference_standard": "intergrowth21_replaces_chinese_chart"}, "question": "某研究在同一批中国孕妇中，把胎儿AC/HC/FL的Z评分与百分位从中国人群参考标准替换为INTERGROWTH-21st标准。按该研究，替换后小胎儿分类是否保持不变？"},
            "condition_change": {"known_conditions": {"biometry_reference_standard": "same_reference_standard_retained"}, "question": "若始终使用同一套明确指定的参考标准，是否会因标准替换本身产生该研究观察到的分类差异？"},
            "invariant_control": {"known_conditions": {"biometry_reference_standard": "intergrowth21_replaces_chinese_chart"}, "question": "将中国孕妇的AC/HC/FL评估由本地中国人群参考标准改为INTERGROWTH-21st标准，按该研究其小胎儿百分位分类是否可与原标准直接互换？"},
        },
    },
    "R2-DEV-PM-06": {
        "source_evidence_ids": ["2025_clingenet_el_39891418"],
        "intended_change_axis": "report_reference_compatibility",
        "axis_changed_from_proposal": False,
        "axis_changed_reason": None,
        "revision_reason": "删除引文未提供的244例及期刊/年份元数据，题面仅依据冻结p.1标题与摘要中的整合表型/pES方法描述。",
        "variants": {
            "base": {"known_conditions": {"report_reference_compatibility": "us_phenotype_and_exome_integrated"}, "question": "某研究在结构异常胎儿中将产前外显子测序与贯穿孕期及产后的详细超声表型评估整合。按该研究的方法设计，同时报告外显子结果与纵向超声表型是否属于其整合路径？"},
            "condition_change": {"known_conditions": {"report_reference_compatibility": "exome_only_without_us_phenotype"}, "question": "若仅报告外显子测序结果，不结合该研究所述的孕期/产后超声表型评估，能否声称符合其整合评估方法设计？"},
            "invariant_control": {"known_conditions": {"report_reference_compatibility": "us_phenotype_and_exome_integrated"}, "question": "产前外显子测序结果与贯穿孕期及产后的超声表型信息共同用于结构异常评估；按该研究设计，是否属于其整合方法路径？"},
        },
    },
    "R2-DEV-UN-04": {
        "source_evidence_ids": ["2025_plosone_chen_41329681"],
        "intended_change_axis": "variant_relevance_known",
        "axis_changed_from_proposal": True,
        "axis_changed_reason": "沿用必要条件口径，补充文章标题locator支撑超声正常胎儿与靶向NGS panel。",
        "revision_reason": "补充第1页文章标题引文（sonographically normal fetuses; targeted fetal NGS panel）并删除题面中引文未给出的年份/期刊字样；不把必要条件当充分条件。",
        "variants": {
            "base": {"known_conditions": {"variant_relevance_known": "variant_selection_and_counseling_incomplete"}, "question": "超声正常胎儿拟用靶向NGS panel筛查遗传病，但变异选择依据及检测前/后遗传咨询不完整。按该研究结论，能否声称已满足其提出的有效筛查必要条件？"},
            "condition_change": {"known_conditions": {"variant_relevance_known": "variant_selection_and_counseling_complete"}, "question": "若变异选择与检测前/后遗传咨询均已按该研究所述完整落实，是否满足其提出的有效筛查必要条件（不据此保证个体临床结论）？"},
            "invariant_control": {"known_conditions": {"variant_relevance_known": "variant_selection_and_counseling_incomplete"}, "question": "超声正常胎儿使用靶向NGS panel时，如果变异选择与检测前后遗传咨询不完整，能否声称满足该研究所述有效筛查的必要条件？"},
        },
    },
}

EVIDENCE: dict[str, list[dict[str, Any]]] = {
    "R2-DEV-PM-05": [{
        "source_id": "2016_bjog_cheng_27627597", "page": 1,
        "quote": "Z-scores were derived for fetal abdominal circumference (AC), head circumference (HC), and femur length (FL) using the INTERGROWTH-21st and Chinese biometry standards. ... Conclusions Adopting the INTERGROWTH-21st standard would lead to a significant number of fetuses being at risk of misdiagnosis for small fetal size, particularly when using HC and FL measures.",
    }],
    "R2-DEV-PM-06": [{
        "source_id": "2025_clingenet_el_39891418", "page": 1,
        "quote": "Integrating Prenatal Exome Sequencing and Ultrasonographic Fetal Phenotyping for Assessment of Congenital Malformations: High Molecular Diagnostic Yield and Novel Phenotypic Expansions in a Consanguineous Cohort ... Detailed phenotyping was performed throughout pregnancy and postnatally, and pES data analysis was conducted. Genetic variants were prioritized based on the correlation of their corresponding human phenotype ontology terms with the ultrasound findings.",
    }],
    "R2-DEV-UN-04": [
        {"source_id": "2025_plosone_chen_41329681", "page": 1,
         "quote": "Targeted fetal NGS panel reveals genetic conditions in sonographically normal fetuses: Insights from a large cohort study."},
        {"source_id": "2025_plosone_chen_41329681", "page": 1,
         "quote": "Effective screening requires careful variant selection and detailed pre- and post-test genetic counseling to ensure the clinical relevance and informed decision-making of parents."},
        {"source_id": "2025_plosone_chen_41329681", "page": 6,
         "quote": "All participants received pre-test counseling outlining the purpose, scope, and possible outcomes of testing, with particular emphasis on carrier status. Post-test counseling focused on interpreting carrier results, explaining inheritance patterns, discussing potential implications for the fetus, and presenting reproductive options, thereby facilitating informed parental decision-making and mitigating anxiety associated with carrier findings."},
    ],
}


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _norm(s: str) -> str:
    for a, b in (("ﬂ", "fl"), ("ﬁ", "fi"), ("/H11021", "<"), ("H11021", "<"), ("‐", "-"), ("–", "-"), ("—", "-"), ("‑", "-")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _pages(source_id: str, manifest: dict[str, Any]) -> dict[int, str]:
    path = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1" / manifest[source_id]["input_file"]
    parts = re.split(r"(?m)^## Page (\d+)\s*$", path.read_text(encoding="utf-8"))
    return {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}


def build() -> tuple[dict[str, Any], dict[str, Any]]:
    manifest = {d["source_id"]: d for d in _read(MANIFEST)["documents"] if d["status"] in ("ok", "partial")}
    adjud = {f["family_id"]: f for f in _read(V1_REVIEW_ADJ)["families"]}
    families = []
    for fid in FAMILIES:
        if adjud[fid]["decision"] != "revise_before_gold":
            raise ValueError(f"{fid}: adjudication no longer revise_before_gold")
        ov = REVISIONS[fid]
        for loc in EVIDENCE[fid]:
            sid = loc["source_id"]
            if sid not in ov["source_evidence_ids"] or sid not in manifest:
                raise ValueError(f"{fid}: source mismatch")
            pages = _pages(sid, manifest)
            if loc["page"] not in pages or any(_norm(seg) not in _norm(pages[loc["page"]]) for seg in [x.strip() for x in loc["quote"].split("...") if x.strip()]):
                raise ValueError(f"{fid}: quote not verified on {sid} p.{loc['page']}")
        variants = [{"variant_type": vt, "known_conditions": ov["variants"][vt]["known_conditions"], "question": ov["variants"][vt]["question"]} for vt in ("base", "condition_change", "invariant_control")]
        if variants[0]["known_conditions"] != variants[2]["known_conditions"]:
            raise ValueError(f"{fid}: base/invariant conditions differ")
        families.append({
            "family_id": fid,
            "source_evidence_ids": ov["source_evidence_ids"],
            "reference_kind": "frozen_corpus_source_id",
            "intended_change_axis": ov["intended_change_axis"],
            "axis_changed_from_proposal": ov["axis_changed_from_proposal"],
            "axis_changed_reason": ov["axis_changed_reason"],
            "revision_reason": ov["revision_reason"],
            "variants": variants,
            "status": "v1_fix_draft_pending_a_b_review",
            "gold_inferred": False,
        })
    report = {
        "schema_version": "pace-dev-pilot-supplementary-resourced-revisions-v1-fix2",
        "status": "3_families_9_variants_v1_fix_pending_a_b_review",
        "scope": "development_only_supplementary_resourced_v1_fix_not_gold",
        "revised_families": 3, "variant_count": 9,
        "families": families,
        "gold_frozen": False, "hidden_execution_allowed": False,
        "provenance": {"v1_revisions_sha256": hashlib.sha256(V1_REVISIONS.read_bytes()).hexdigest(), "v1_fix_adjudication_sha256": hashlib.sha256(V1_REVIEW_ADJ.read_bytes()).hexdigest()},
    }
    evidence = {
        "schema_version": "pace-dev-pilot-supplementary-resourced-revisions-v1-fix2-evidence",
        "scope": "staged_v1_fix_page_quotes_verified",
        "by_family": {fid: EVIDENCE[fid] for fid in FAMILIES},
        "all_quotes_verified_on_declared_page": True,
        "gold_inferred": False, "hidden_execution_allowed": False,
    }
    return report, evidence


def render_md(r: dict[str, Any]) -> str:
    lines = ["# PM-05 / PM-06 / UN-04 修订补正二", "", f"**状态：** `{r['status']}`；3 族 / 9 变体；`gold_frozen=false`。", ""]
    for f in r["families"]:
        lines.append(f"## {f['family_id']}（{f['intended_change_axis']}）")
        lines.append(f"- 来源：{f['source_evidence_ids']}")
        lines.append(f"- 修订原因：{f['revision_reason']}")
        for v in f["variants"]:
            lines.append(f"- **{v['variant_type']}** `{v['known_conditions']}`：{v['question']}")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r, ev = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    OUT_EVIDENCE.write_text(json.dumps(ev, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": r["status"], "families": 3, "variants": 9}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

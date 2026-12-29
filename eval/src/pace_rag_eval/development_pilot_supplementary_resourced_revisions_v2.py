"""Re-source five previously blocked supplementary families from unused frozen-v8 documents."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
V1_DRAFTS = EVAL_DIR / "reports/development-pilot-supplementary-resourced-drafts-v1.json"
MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
OUT_JSON = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2.md"
OUT_EVIDENCE = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v2-evidence.json"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-resourced-revisions-v2"
RESOURCED = (
    "R2-DEV-CE-03", "R2-DEV-CE-04", "R2-DEV-PM-03", "R2-DEV-PM-04",
    "R2-DEV-UN-03", "R2-DEV-UN-06", "R2-DEV-VC-06", "R2-DEV-VC-07",
)

SOURCES = {
    "R2-DEV-CE-03": ["ISUOG-midtrimester-2022", "ISUOG-Practice-Guidelines-ultrasound-in-screening-for-Pre-eclampisa"],
    "R2-DEV-CE-04": ["ISUOG_2018_intrapartum-ultrasound", "Ultrasound-in-Obstet-Gyne-2025-De-Robertis-ISUOG-Practice-Guidelines-pointofcare-ultrasound-in-obstetrics-and"],
    "R2-DEV-PM-03": ["Minor-ultrasound-markers-of-fetal-aneuploidy-should-we-disclose-them-to-low-risk-patients"],
    "R2-DEV-PM-04": ["Ultrasound-in-Obstet-Gyne-2024-Khalil-ISUOG-Practice-Guidelines-performance-of-thirdtrimester-obstetric"],
    "R2-DEV-VC-06": ["2025_intjgynaecolobstet_jing_39295216", "2025_actamedphilipp_sucaldito_41281425"],
    "R2-DEV-UN-03": ["2025_qatarmedj_adnan_41477170"],
    "R2-DEV-UN-06": ["2020_prenatdiagn_li_32812229"],
    "R2-DEV-VC-07": ["2026_pediatrradiol_libzon_42611074"],
}

OVERRIDES: dict[str, dict[str, Any]] = {
    "R2-DEV-CE-03": {
        "intended_change_axis": "duplicate_origin_control", "axis_changed_from_proposal": False,
        "revision_reason": "补充第二份独立ISUOG指南来源，使condition_change的两份独立指南记录分支有真实来源支持；base仍为同一2022中孕期指南的同页首DOI重复记录。",
        "variants": {
            "base": {"known_conditions": {"duplicate_origin_control": "same_origin_duplicate_record"}, "question": "同一份ISUOG 2022常规中孕期超声指南被保存为两条记录（含同页首DOI的同文重复版）。按证据独立性原则，这两条记录应计为几个独立来源？"},
            "condition_change": {"known_conditions": {"duplicate_origin_control": "independent_guideline_records"}, "question": "若两条记录分别来自ISUOG 2022中孕期超声指南和ISUOG 2018子痫前期筛查指南，各自载有独立条款，按来源独立性原则应计为一个还是两个来源？"},
            "invariant_control": {"known_conditions": {"duplicate_origin_control": "same_origin_duplicate_record"}, "question": "ISUOG 2022中孕期指南原文与同页首DOI重复PDF同时存在；作为证据来源，应算一份还是两份？"},
        },
    },
    "R2-DEV-CE-04": {
        "intended_change_axis": "duplicate_origin_control", "axis_changed_from_proposal": False,
        "revision_reason": "补充独立的2025 ISUOG即时超声指南来源，使condition_change的独立指南分支由冻结引文支持；base保持2018产时超声同文重复记录。",
        "variants": {
            "base": {"known_conditions": {"duplicate_origin_control": "same_article_duplicate_two_files"}, "question": "同一份ISUOG 2018产时超声指南的原文PDF与同页首DOI重复版同时存在；作为证据来源应算一份还是两份？"},
            "condition_change": {"known_conditions": {"duplicate_origin_control": "independent_guideline_articles"}, "question": "若两条记录分别来自ISUOG 2018产时超声指南与ISUOG 2025即时超声指南，各自载有独立条款，按来源独立性应计为一个还是两个来源？"},
            "invariant_control": {"known_conditions": {"duplicate_origin_control": "same_article_duplicate_two_files"}, "question": "ISUOG 2018产时超声指南原文及同DOI重复版同时作为两份记录出现；按证据独立性应如何计数？"},
        },
    },
    "R2-DEV-PM-03": {
        "intended_change_axis": "population_risk_scope", "axis_changed_from_proposal": True,
        "axis_changed_reason": "改用low-risk EIF披露研究，轴聚焦极低风险与最高风险人群范围。",
        "revision_reason": "从SMFM摘要重选到2025 Minor ultrasound markers研究；其摘要直接给出very low risk可考虑不披露EIF，并明确排除highest risk组。",
        "variants": {
            "base": {"known_conditions": {"population_risk_scope": "very_low_risk_after_sequential_screening"}, "question": "孕妇已完成序贯筛查且very low a priori risk，超声发现孤立性心内强回声灶（EIF）。按该研究结论，能否直接把“极低风险者可考虑不披露该类软指标”的表述用于本例？"},
            "condition_change": {"known_conditions": {"population_risk_scope": "highest_risk_group"}, "question": "若孕妇属于最高风险组（1 in <1250），能否把同一研究“very low risk可不披露EIF”的结论直接套用于本例？"},
            "invariant_control": {"known_conditions": {"population_risk_scope": "very_low_risk_after_sequential_screening"}, "question": "序贯筛查后处于极低风险、发现孤立EIF的孕妇，按该研究结论是否可考虑不披露该软指标？"},
        },
    },
    "R2-DEV-PM-04": {
        "intended_change_axis": "transabdominal_brain_visualization_limited", "axis_changed_from_proposal": True,
        "axis_changed_reason": "改用ISUOG第三孕期指南中经腹无法看清胎儿脑解剖时需经阴道途径的明确条款。",
        "revision_reason": "原CNS part 1第7页摘要不支持入路选择规则；改用2024第三孕期超声指南第3页明确条款。",
        "variants": {
            "base": {"known_conditions": {"transabdominal_brain_visualization_limited": True}, "question": "按ISUOG 2024第三孕期超声指南，若经腹途径无法看清胎儿脑部解剖，是否明确需要采用经阴道途径？"},
            "condition_change": {"known_conditions": {"transabdominal_brain_visualization_limited": False}, "question": "若经腹途径即可看清所需胎儿脑部解剖，同一指南条款是否仍要求改用经阴道途径？"},
            "invariant_control": {"known_conditions": {"transabdominal_brain_visualization_limited": True}, "question": "经腹途径不能显示所需胎儿脑解剖时，依据该ISUOG第三孕期指南，应使用哪一种补充途径？"},
        },
    },
    "R2-DEV-VC-06": {
        "intended_change_axis": "nt_population_scope", "axis_changed_from_proposal": True,
        "axis_changed_reason": "增加一般人群NT筛查证据作为比较对象来源，保留孤立NT队列与一般筛查人群范围比较轴。",
        "revision_reason": "补充2025 NT-alone系统综述的一般人群/低资源设置结论，使base的general_screening_population比较对象有冻结引文支撑；同时保留孤立NT 3.0–3.4 mm队列。",
        "variants": {
            "base": {"known_conditions": {"nt_population_scope": "general_screening_population"}, "question": "把孤立性NT 3.0–3.4 mm队列的结果，与一般人群/低资源设置下NT-alone筛查的结论相比较：按范围一致性，这属于跨范围差异还是同范围真冲突？"},
            "condition_change": {"known_conditions": {"nt_population_scope": "isolated_NT_3.0_3.4_cohort"}, "question": "若把比较对象限定为同一孤立性NT 3.0–3.4 mm队列，是否仍属于跨范围比较而不能作同范围讨论？"},
            "invariant_control": {"known_conditions": {"nt_population_scope": "general_screening_population"}, "question": "孤立NT 3.0–3.4 mm队列结果与一般人群NT筛查结论相比，应判为范围差异还是同范围真冲突？"},
        },
    },
    "R2-DEV-UN-03": {
        "intended_change_axis": "population_specific_nt_standard_known", "axis_changed_from_proposal": True,
        "axis_changed_reason": "原prior cfDNA missing-condition轴不被新来源支持；改用来源明确的population-specific NT参考标准缺失轴。",
        "revision_reason": "重选到2025 Qatar increased NT队列；第2页指出不同人群NT参数差异显著、全球标准可能缺乏精确性，理解人群特异性NT值对准确筛查至关重要。",
        "variants": {
            "base": {"known_conditions": {"population_specific_nt_standard_known": False}, "question": "某孕妇只有全球通用NT参考标准，其本地人群特异性NT参考值未知。按2025 Qatar研究所述，能否仅凭全球标准准确判定其NT测量是否增高？"},
            "condition_change": {"known_conditions": {"population_specific_nt_standard_known": True}, "question": "若已获得该本地人群的特异性NT参考值，按同一研究所述，能否用本地标准更准确地解释该NT测量？"},
            "invariant_control": {"known_conditions": {"population_specific_nt_standard_known": False}, "question": "缺乏本地人群特异性NT参考值、仅有全球标准时，按该2025 Qatar研究，能否认为全球标准足以准确解释该人群的NT测量？"},
        },
    },
    "R2-DEV-UN-06": {
        "intended_change_axis": "ultrasound_soft_marker_type_known", "axis_changed_from_proposal": True,
        "axis_changed_reason": "改写到2020 Prenat Diagn软指标CMA研究；轴改为已知软指标类型（MVM vs其他USM）的充分信息对照。",
        "revision_reason": "原NIPT+软指标来源仅有Objective；重选到2020 Prenat Diagn研究，其摘要明确MVM可一线CMA、其他USM的CMA考虑与正常超声相同。",
        "variants": {
            "base": {"known_conditions": {"ultrasound_soft_marker_type_known": "isolated_mild_ventriculomegaly"}, "question": "孕中期胎儿仅有轻度脑室增宽（MVM）这一超声软指标，其他信息完整。按2020 Prenat Diagn研究结论，是否合理把CMA作为一线检测提供给该胎儿？"},
            "condition_change": {"known_conditions": {"ultrasound_soft_marker_type_known": "other_ultrasound_soft_marker"}, "question": "若已知软指标不是MVM而是其他孕中期超声软指标（其他信息同样完整），按同一研究结论，考虑CMA是否应与正常超声妊娠相同？"},
            "invariant_control": {"known_conditions": {"ultrasound_soft_marker_type_known": "isolated_mild_ventriculomegaly"}, "question": "孕中期已确认仅有MVM且无其他异常信息缺失；依据该研究，CMA处于一线检测还是可按正常超声处理？"},
        },
    },
    "R2-DEV-VC-07": {
        "intended_change_axis": "syndromic_megalencephaly_scope", "axis_changed_from_proposal": True,
        "axis_changed_reason": "改用2026 Pediatric Radiology syndromic megalencephaly系统综述；轴比较syndromic megalencephaly与isolated macrocephaly/general人群范围。",
        "revision_reason": "原KBG来源仅支持ANKRD11病因，不支持父母检测/表型外推；重选到2026 syndromic megalencephaly MRI综述，摘要明确其影像与isolated macrocephaly重叠。",
        "variants": {
            "base": {"known_conditions": {"megalencephaly_scope": "isolated_macrocephaly_general_population"}, "question": "把分子确诊的syndromic megalencephaly胎儿MRI影像特征，直接用于一般孤立性大头畸形人群的评估；按范围一致性，这属于跨范围差异还是同范围真冲突？"},
            "condition_change": {"known_conditions": {"megalencephaly_scope": "molecularly_confirmed_syndromic_megalencephaly"}, "question": "若比较对象限定为分子确诊的syndromic megalencephaly胎儿，按该综述是否仍属于跨范围比较而不能在同范围内讨论其影像-基因关联？"},
            "invariant_control": {"known_conditions": {"megalencephaly_scope": "isolated_macrocephaly_general_population"}, "question": "将syndromic megalencephaly的MRI特征外推到isolated macrocephaly人群，应判为范围差异还是同范围真冲突？"},
        },
    },
}

EVIDENCE: dict[str, list[dict[str, Any]]] = {
    "R2-DEV-CE-03": [
        {"source_id": "ISUOG-midtrimester-2022", "page": 1, "quote": "ISUOG Practice Guidelines (updated): performance of the routine mid-trimester fetal ultrasound scan"},
        {"source_id": "ISUOG-Practice-Guidelines-ultrasound-in-screening-for-Pre-eclampisa", "page": 1, "quote": "ISUOG Practice Guidelines: role of ultrasound in screening for and follow-up of pre-eclampsia"},
    ],
    "R2-DEV-CE-04": [
        {"source_id": "ISUOG_2018_intrapartum-ultrasound", "page": 1, "quote": "ISUOG Practice Guidelines: intrapartum ultrasound"},
        {"source_id": "Ultrasound-in-Obstet-Gyne-2025-De-Robertis-ISUOG-Practice-Guidelines-pointofcare-ultrasound-in-obstetrics-and", "page": 1, "quote": "ISUOG Practice Guidelines: point-of-care ultrasound in obstetrics and gynecology"},
    ],
    "R2-DEV-PM-03": [
        {"source_id": "Minor-ultrasound-markers-of-fetal-aneuploidy-should-we-disclose-them-to-low-risk-patients", "page": 1, "quote": "OBJECTIVE: Second-trimester markers of Down syndrome (DS) can be used to adjust risk. ... CONCLUSION: ... Due to the high prevalence of minor sonographic markers of DS, non-disclosure of such findings to women at very low risk may be reasonable."},
    ],
    "R2-DEV-PM-04": [
        {"source_id": "Ultrasound-in-Obstet-Gyne-2024-Khalil-ISUOG-Practice-Guidelines-performance-of-thirdtrimester-obstetric", "page": 3, "quote": "In some cases, anatomy of the brain cannot be seen by the transabdominal route and a transvaginal approach is required."},
    ],
    "R2-DEV-VC-06": [
        {"source_id": "2025_intjgynaecolobstet_jing_39295216", "page": 1, "quote": "Invasive genetic testing for isolated increased nuchal translucency of 3.0–3.4 mm: Results from cohort analysis with 604 fetuses"},
        {"source_id": "2025_actamedphilipp_sucaldito_41281425", "page": 2, "quote": "Despite this, it is a useful screening test for Down syndrome in low-resource settings where other strategies may not be available or accessible. Furthermore, interpretation of NT results must take into consideration its limited sensitivity as this may lead to missed cases."},
    ],
    "R2-DEV-UN-03": [
        {"source_id": "2025_qatarmedj_adnan_41477170", "page": 2, "quote": "It is well recognized that the ranges of various parameters can differ significantly across populations due to genetic, ethnic, and environmental factors. Global standards may therefore provide NT reference ranges that lack the precision to accurately predict the prevalence of anomalies in different populations. Understanding population-specific NT values is crucial for accurate prenatal screening and the early detection of potential pregnancy complications."},
    ],
    "R2-DEV-UN-06": [
        {"source_id": "2020_prenatdiagn_li_32812229", "page": 1, "quote": "In the prospective cohort study, the diagnostic yields of CMA over non-invasive prenatal testing (NIPT) and karyotyping were significantly higher in fetuses with mild ventriculomegaly (MVM) than those in local control cohorts with normal ultrasound. However, the yields of CMA over NIPT and karyotyping in fetuses with other USMs were similar to controls. ... Conclusion: It is reasonable to offer CMA as a first-tier test to fetuses with MVM. However, for fetuses with other USMs, the considerations to perform CMA should not differ from pregnancies with normal ultrasound."},
    ],
    "R2-DEV-VC-07": [
        {"source_id": "2026_pediatrradiol_libzon_42611074", "page": 1, "quote": "Prenatal recognition remains challenging because imaging findings overlap with those of isolated macrocephaly, while genotype–phenotype correlations are incompletely understood. ... The available evidence indicates that ventriculomegaly, malformations of cortical development, asymmetric lateral ventricles, hemimegalencephaly, and enlarged extra-axial spaces represent the most frequently reported prenatal MRI abnormalities, although their prevalence varies among genetic subgroups."},
    ],
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _norm(s: str) -> str:
    for a, b in (("ﬂ", "fl"), ("ﬁ", "fi"), ("‐", "-"), ("–", "-"), ("—", "-"), ("‑", "-")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _source_pages(source_id: str, manifest_by_id: dict[str, Any]) -> dict[int, str]:
    path = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1" / manifest_by_id[source_id]["input_file"]
    parts = re.split(r"(?m)^## Page (\d+)\s*$", path.read_text(encoding="utf-8"))
    return {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}


def build() -> tuple[dict[str, Any], dict[str, Any]]:
    v1 = {f["family_id"]: f for f in _read(V1_DRAFTS)["families"]}
    manifest_by_id = {d["source_id"]: d for d in _read(MANIFEST)["documents"] if d["status"] in ("ok", "partial")}
    families = []
    for fid in RESOURCED:
        base = v1[fid]
        override = OVERRIDES[fid]
        sources = SOURCES[fid]
        if len(sources) != len(set(sources)):
            raise ValueError(f"{fid}: duplicate source assignment")
        pages_by_source = {sid: _source_pages(sid, manifest_by_id) for sid in sources}
        for loc in EVIDENCE[fid]:
            sid = loc["source_id"]
            if sid not in sources or loc["page"] not in pages_by_source[sid]:
                raise ValueError(f"{fid}: locator source/page mismatch")
            page_norm = _norm(pages_by_source[sid][loc["page"]])
            segments = [s.strip() for s in loc["quote"].split("...") if s.strip()]
            if not segments or any(_norm(seg) not in page_norm for seg in segments):
                raise ValueError(f"{fid}: quote not found on {sid} p.{loc['page']}")
        variants = []
        for vt in ("base", "condition_change", "invariant_control"):
            ov = override["variants"][vt]
            variants.append({"variant_type": vt, "known_conditions": ov["known_conditions"], "question": ov["question"]})
        if variants[0]["known_conditions"] != variants[2]["known_conditions"]:
            raise ValueError(f"{fid}: base/invariant conditions differ")
        families.append({
            "family_id": fid,
            "source_evidence_ids": sources,
            "reference_kind": "frozen_corpus_source_id",
            "intended_change_axis": override["intended_change_axis"],
            "axis_changed_from_proposal": override.get("axis_changed_from_proposal", base.get("axis_changed_from_proposal", False)),
            "axis_changed_reason": override.get("axis_changed_reason", base.get("axis_changed_reason")),
            "revision_reason": override["revision_reason"],
            "variants": variants,
            "status": "resourced_revision_v2_pending_a_b_review",
            "gold_inferred": False,
        })
    report = {
        "schema_version": SCHEMA_VERSION,
        "status": "8_families_24_variants_resourced_revision_v2_pending_a_b_review",
        "scope": "development_only_supplementary_resourced_revision_v2_not_gold",
        "revised_families": len(families),
        "variant_count": sum(len(f["variants"]) for f in families),
        "families": families,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "v1_drafts_sha256": hashlib.sha256(V1_DRAFTS.read_bytes()).hexdigest(),
            "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        },
    }
    evidence = {
        "schema_version": "pace-dev-pilot-supplementary-resourced-revisions-v2-evidence",
        "scope": "staged_revision_v2_page_quotes_verified",
        "by_family": {fid: EVIDENCE[fid] for fid in RESOURCED},
        "all_quotes_verified_on_declared_page": True,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
    }
    return report, evidence


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 8 个阻塞补充开发族重新选源修订 v2",
        "",
        f"**状态：** `{report['status']}`；{report['revised_families']} 族 / {report['variant_count']} 变体；`gold_frozen=false`。",
        "",
    ]
    for fam in report["families"]:
        lines.append(f"## {fam['family_id']}（{fam['intended_change_axis']}）")
        lines.append(f"- 来源：{fam['source_evidence_ids']}")
        lines.append(f"- 修订原因：{fam['revision_reason']}")
        if fam.get("axis_changed_from_proposal"):
            lines.append(f"- 轴变更：{fam.get('axis_changed_reason')}")
        for v in fam["variants"]:
            lines.append(f"- **{v['variant_type']}** `{v['known_conditions']}`：{v['question']}")
        lines.append("")
    lines += ["## 边界", "", "- 仍待独立 A/B 复核，未生成 gold，不授权隐藏执行。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    report, evidence = build()
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_markdown(report), encoding="utf-8")
    OUT_EVIDENCE.write_text(json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "families": report["revised_families"], "variants": report["variant_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

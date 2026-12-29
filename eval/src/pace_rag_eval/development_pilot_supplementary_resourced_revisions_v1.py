"""Prepare revised drafts for 8 re-sourced supplementary families after A/B review.

Does not overwrite the reviewed v1 drafts or platform tasks.  Each revised family
keeps its assigned frozen-v8 source but fixes the specific review issues:
equivalent invariant wording, one-endpoint interval change, source-page quotes,
or an axis value that the cited page actually supports.
"""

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
OUT_JSON = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-v1.md"
OUT_EVIDENCE = EVAL_DIR / "reports/development-pilot-supplementary-resourced-revisions-evidence-v1.json"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-resourced-revisions-v1"

REVISED = (
    "R2-DEV-GA-03", "R2-DEV-GA-04", "R2-DEV-GA-06",
    "R2-DEV-CE-05", "R2-DEV-CE-06",
    "R2-DEV-PM-05", "R2-DEV-PM-06", "R2-DEV-UN-04",
)

OVERRIDES: dict[str, dict[str, Any]] = {
    "R2-DEV-GA-03": {
        "intended_change_axis": "gestational_age_days",
        "axis_changed_from_proposal": False,
        "revision_reason": "限定为尚无更早早孕扫描时的首次扫描建议窗口；invariant改为与base相同的窗口成员判断，避免退化为仅问下界达标。",
        "variants": {
            "base": {
                "known_conditions": {"gestational_age_days": 76, "prior_first_trimester_scan_done": False},
                "question": "尚无更早早孕期超声扫描，现孕周为10周6天。按ISUOG 2023指南，该孕周是否落在其建议的首次扫描窗口（11+0至14+0周）内？",
            },
            "condition_change": {
                "known_conditions": {"gestational_age_days": 77, "prior_first_trimester_scan_done": False},
                "question": "尚无更早早孕期超声扫描，现孕周为11周0天。按同一ISUOG 2023指南，该孕周是否落在11+0至14+0周的首次扫描窗口内？",
            },
            "invariant_control": {
                "known_conditions": {"gestational_age_days": 76, "prior_first_trimester_scan_done": False},
                "question": "尚无更早早孕期超声扫描，孕周为10+6。依据ISUOG 2023指南，该孕周是否落在11+0至14+0周首次扫描建议窗口内？",
            },
        },
    },
    "R2-DEV-GA-04": {
        "intended_change_axis": "gestational_age_interval_days",
        "axis_changed_from_proposal": False,
        "revision_reason": "condition_change只移动区间上界（99→96），保留下界95，满足单一原子端点变化要求。",
        "variants": {
            "base": {
                "known_conditions": {"gestational_age_interval_days": [95, 99]},
                "question": "某研究拟纳入孕周13周4天至14周1天（95–99天）。按该研究声明的11–13+6周（77–97天）后窝评估窗口，该区间能否整体归入？",
            },
            "condition_change": {
                "known_conditions": {"gestational_age_interval_days": [95, 96]},
                "question": "若仍从13周4天开始，只把区间上界改为13周5天（95–96天），是否能整体落在同一11–13+6周研究窗口内？",
            },
            "invariant_control": {
                "known_conditions": {"gestational_age_interval_days": [95, 99]},
                "question": "研究声明的孕周窗口为11–13+6周；孕周13周4天至14周1天的区间是否完全属于该声明窗口？",
            },
        },
    },
    "R2-DEV-GA-06": {
        "intended_change_axis": "gestational_age_interval_days",
        "axis_changed_from_proposal": False,
        "revision_reason": "引用从第10页标题改为第27页纳入标准中的实际孕期窗口（11+0–13+6和/或18+0–23+6），使第一/第二孕期归属直接由来源支持。",
        "variants": {
            "base": {
                "known_conditions": {"gestational_age_interval_days": [84, 97]},
                "question": "一项Cochrane系统综述纳入的筛查孕周包括11+0–13+6和18+0–23+6。若筛查区间为12周0天至13周6天（84–97天），按该综述属第一孕期还是第二孕期窗口？",
            },
            "condition_change": {
                "known_conditions": {"gestational_age_interval_days": [154, 167]},
                "question": "若筛查区间改为22周0天至23周6天（154–167天），按同一Cochrane综述的纳入窗口，属第一孕期还是第二孕期？",
            },
            "invariant_control": {
                "known_conditions": {"gestational_age_interval_days": [84, 97]},
                "question": "筛查孕周范围为12+0至13+6（84–97天）；按该Cochrane综述列出的11+0–13+6与18+0–23+6窗口，应归入哪一孕期？",
            },
        },
    },
    "R2-DEV-CE-05": {
        "intended_change_axis": "evidence_budget_tradeoff",
        "axis_changed_from_proposal": False,
        "revision_reason": "改用第2页明确列出four-chamber/outflow-tract/great-vessel views的引文，并把三类切面限定为四腔心、流出道、大血管（三血管/三血管气管）切面；修正invariant表述。",
        "variants": {
            "base": {
                "known_conditions": {"evidence_budget_tradeoff": "two_slot_evidence_budget"},
                "question": "只讨论切面覆盖（不计fetal situs）：ISUOG 2023心脏筛查要求涵盖四腔心、流出道及大血管（三血管/三血管气管）三类切面；若证据预算只能保留其中两类，能否声称完整覆盖这三类切面要求？",
            },
            "condition_change": {
                "known_conditions": {"evidence_budget_tradeoff": "three_slot_evidence_budget"},
                "question": "若证据预算可逐项保留并核对四腔心、流出道及大血管（三血管/三血管气管）三类切面，能否在这三项均满足的前提下声称完整覆盖该指南的切面要求？",
            },
            "invariant_control": {
                "known_conditions": {"evidence_budget_tradeoff": "two_slot_evidence_budget"},
                "question": "仅有两个证据槽位应对ISUOG 2023指南要求的四腔心、流出道及大血管（三血管/三血管气管）三类切面；能否声称已完整覆盖？",
            },
        },
    },
    "R2-DEV-CE-06": {
        "intended_change_axis": "evidence_budget_tradeoff",
        "axis_changed_from_proposal": False,
        "revision_reason": "把三维度改为第1页引文明确列出的三条路径：异常超声→母体血清学、感染筛查/母体症状→靶向超声、确诊后超声评估预后与进一步处理；用引文定义完整性。",
        "variants": {
            "base": {
                "known_conditions": {"evidence_budget_tradeoff": "two_slot_evidence_budget"},
                "question": "按ISUOG 2020先天性感染指南第1页列出的三条路径（异常超声触发母体血清学、感染筛查/母体症状触发靶向超声、确诊后超声评估预后与进一步处理），若证据预算只能覆盖其中两条，能否声称完整覆盖该指南所述的超声作用？",
            },
            "condition_change": {
                "known_conditions": {"evidence_budget_tradeoff": "three_slot_evidence_budget"},
                "question": "若证据预算可逐项覆盖上述三条路径，能否在三条均核对后声称完整覆盖该指南所述的超声作用？",
            },
            "invariant_control": {
                "known_conditions": {"evidence_budget_tradeoff": "two_slot_evidence_budget"},
                "question": "证据预算只够覆盖ISUOG 2020先天性感染指南所列三条作用路径中的两条；能否把该评估说成完整覆盖？",
            },
        },
    },
    "R2-DEV-PM-05": {
        "intended_change_axis": "reference_range_declared",
        "axis_changed_from_proposal": True,
        "axis_changed_reason": "原caliper/mixed-reference分支不被引文支持；改为来源明确的“参考范围是否声明及一致使用”轴。",
        "revision_reason": "改用第1页 controversies/reference ranges与第4页no universal agreement引文；condition_change由混合标准改为未声明参考范围，避免声称指南禁止混用。",
        "variants": {
            "base": {
                "known_conditions": {"reference_range_declared": "named_consistent_reference_range"},
                "question": "胎儿生长评估声明采用某一已命名且在本次评估中一致使用的参考范围/生长曲线。按ISUOG SGA/FGR指南，能否在该参考体系内作一致的方法学解读（同时承认参考范围选择尚无普遍共识）？",
            },
            "condition_change": {
                "known_conditions": {"reference_range_declared": "reference_range_not_declared"},
                "question": "若胎儿生长评估未声明所用的参考范围/生长曲线，按同一ISUOG SGA/FGR指南，能否确认生物测量与参考标准的方法学一致性？",
            },
            "invariant_control": {
                "known_conditions": {"reference_range_declared": "named_consistent_reference_range"},
                "question": "一次胎儿生长评估已声明并在内部一致使用同一参考范围/生长曲线；依据ISUOG SGA/FGR指南，应如何表述其方法学一致性及普遍共识限制？",
            },
        },
    },
    "R2-DEV-PM-06": {
        "intended_change_axis": "report_reference_compatibility",
        "axis_changed_from_proposal": False,
        "revision_reason": "改用第1页摘要中“Detailed phenotyping was performed throughout pregnancy and postnatally, and pES data analysis was conducted”与基因-超声表型关联引文，问题限定为是否符合该研究整合方法设计，不推断临床效能。",
        "variants": {
            "base": {
                "known_conditions": {"report_reference_compatibility": "us_phenotype_and_exome_integrated"},
                "question": "2025 Clin Genet研究在244例结构异常胎儿中整合产前外显子测序与贯穿孕期及产后的详细超声表型评估。按该研究的方法设计，同时报告外显子结果与纵向超声表型是否属于其整合路径？",
            },
            "condition_change": {
                "known_conditions": {"report_reference_compatibility": "exome_only_without_us_phenotype"},
                "question": "若仅报告外显子测序结果，不结合该研究所述的孕期/产后超声表型评估，能否声称符合该研究的整合评估方法设计？",
            },
            "invariant_control": {
                "known_conditions": {"report_reference_compatibility": "us_phenotype_and_exome_integrated"},
                "question": "产前外显子测序结果与贯穿孕期及产后的超声表型信息共同用于结构异常评估；按2025 Clin Genet研究设计，是否属于其整合方法路径？",
            },
        },
    },
    "R2-DEV-UN-04": {
        "intended_change_axis": "variant_relevance_known",
        "axis_changed_from_proposal": True,
        "axis_changed_reason": "condition_change改为是否满足“有效筛查必要条件”而非保证可直接下临床结论，以匹配引文requires表述。",
        "revision_reason": "保留第1页结论引文并补充第6页检测前后咨询原文；题面从“可直接下临床结论”改为“是否满足有效筛查必要条件”，不再把必要条件当充分条件。",
        "variants": {
            "base": {
                "known_conditions": {"variant_relevance_known": "variant_selection_and_counseling_incomplete"},
                "question": "超声正常胎儿拟用靶向NGS panel筛查遗传病，但变异选择依据及检测前/后遗传咨询不完整。按2025 PLOS One研究的结论，能否声称已满足其提出的有效筛查必要条件？",
            },
            "condition_change": {
                "known_conditions": {"variant_relevance_known": "variant_selection_and_counseling_complete"},
                "question": "若变异选择与检测前/后遗传咨询均已按该研究所述完整落实，是否满足其提出的有效筛查必要条件（不据此保证个体临床结论）？",
            },
            "invariant_control": {
                "known_conditions": {"variant_relevance_known": "variant_selection_and_counseling_incomplete"},
                "question": "超声正常胎儿使用靶向NGS panel时，如果变异选择与检测前后遗传咨询不完整，能否声称满足该2025 PLOS One研究所述有效筛查的必要条件？",
            },
        },
    },
}

EVIDENCE: dict[str, list[dict[str, Any]]] = {
    "R2-DEV-GA-03": [{
        "source_id": "ISUOG-11-14w-2023", "page": 1,
        "quote": "If an earlier first-trimester ultrasound scan has not been done, it is advisable to offer the first scan when gestational age is estimated to be between 11 + 0 and 14 + 0 weeks’ gestation, as this provides an opportunity to achieve the aforementioned aims, i.e.",
    }],
    "R2-DEV-GA-04": [{
        "source_id": "2025_jultrasoundmed_liu_40186435", "page": 1,
        "quote": "Assessment of Fetal Posterior Fossa Anomalies at 11 –13+6 Gestational Weeks in the Midsagittal Cranial Plane by Three-Dimensional Multiplanar Sonography",
    }],
    "R2-DEV-GA-06": [{
        "source_id": "2024_cochranedatabasesystrev_buijtendijk_38721874", "page": 27,
        "quote": "The scan was performed between 11 + 0 and 13 + 6 and/or 18 + 0 and 23 + 6 weeks’ gestation.",
        "quote_normalization": "font-spacing and hyphenation normalized from PDF text layer",
    }],
    "R2-DEV-CE-05": [{
        "source_id": "ISUOG-fetal-cardiac-screening-2023", "page": 2,
        "quote": "The cardiac screening examination should include the fetal situs and the four-chamber, outﬂow-tract and great-vessel views. ... The cardiac screening examination is performed optimally between 18 and 22 weeks’ gestation (GOOD PRACTICE POINT). ... right ventricular outﬂow-tract view and the three-vessel view variants; and (V) three-vessel-and-trachea view.",
    }],
    "R2-DEV-CE-06": [{
        "source_id": "ISUOG-Practice-Guidelines-role-of-ultrasound-in-congenital-infection", "page": 1,
        "quote": "In some cases, the initial ﬁnding of abnormal ultrasound features may trigger maternal serological testing for congenital infection; in others, either infection screening or the mother’s symptomatology may lead to targeted ultrasound scans with the aim of detecting fetal sequelae. Once congenital infection is diagnosed, ultrasound can be used to help determine the fetal prognosis and to guide further investigation and management.",
    }],
    "R2-DEV-PM-05": [{
        "source_id": "ISUOG-Practice-Guidelines-diagnosis-and-management-of-small-for-gestational-age-fetus-and-fetal-growth-restriction", "page": 1,
        "quote": "Controversies in relation to reference ranges and other issues related to the assessment of fetal biometry are described in this Guideline.",
    }, {
        "source_id": "ISUOG-Practice-Guidelines-diagnosis-and-management-of-small-for-gestational-age-fetus-and-fetal-growth-restriction", "page": 4,
        "quote": "there is no universal agreement on which indices, thresholds and/or reference ranges to use.",
    }],
    "R2-DEV-PM-06": [{
        "source_id": "2025_clingenet_39891418" if False else "2025_clingenet_el_39891418", "page": 1,
        "quote": "Integrating Prenatal Exome Sequencing and Ultrasonographic Fetal Phenotyping for Assessment of Congenital Malformations: High Molecular Diagnostic Yield and Novel Phenotypic Expansions in a Consanguineous Cohort ... Detailed phenotyping was performed throughout pregnancy and postnatally, and pES data analysis was conducted. Genetic variants were prioritized based on the correlation of their corresponding human phenotype ontology terms with the ultrasound findings.",
    }],
    "R2-DEV-UN-04": [{
        "source_id": "2025_plosone_chen_41329681", "page": 1,
        "quote": "Effective screening requires careful variant selection and detailed pre- and post-test genetic counseling to ensure the clinical relevance and informed decision-making of parents.",
    }, {
        "source_id": "2025_plosone_chen_41329681", "page": 6,
        "quote": "All participants received pre-test counseling outlining the purpose, scope, and possible outcomes of testing, with particular emphasis on carrier status. Post-test counseling focused on interpreting carrier results, explaining inheritance patterns, discussing potential implications for the fetus, and presenting reproductive options, thereby facilitating informed parental decision-making and mitigating anxiety associated with carrier findings.",
    }],
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _norm(s: str) -> str:
    s = s.replace("ﬂ", "fl").replace("ﬁ", "fi").replace("‐", "-").replace("–", "-").replace("—", "-").replace("‑", "-")
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _source_pages(source_id: str, manifest_by_id: dict[str, Any]) -> dict[int, str]:
    text_path = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1" / manifest_by_id[source_id]["input_file"]
    parts = re.split(r"(?m)^## Page (\d+)\s*$", text_path.read_text(encoding="utf-8"))
    return {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}


def build() -> tuple[dict[str, Any], dict[str, Any]]:
    v1 = {f["family_id"]: f for f in _read(V1_DRAFTS)["families"]}
    manifest_by_id = {d["source_id"]: d for d in _read(MANIFEST)["documents"] if d["status"] in ("ok", "partial")}
    revised = []
    for fid in REVISED:
        base = v1[fid]
        override = OVERRIDES[fid]
        if set(override["variants"]) != {"base", "condition_change", "invariant_control"}:
            raise ValueError(f"{fid}: incomplete overrides")
        src = base["source_evidence_ids"][0]
        pages = _source_pages(src, manifest_by_id)
        for loc in EVIDENCE[fid]:
            if loc["source_id"] != src or loc["page"] not in pages:
                raise ValueError(f"{fid}: locator page/source mismatch")
            page_norm = _norm(pages[loc["page"]])
            segments = [s.strip() for s in loc["quote"].split("...") if s.strip()]
            if not segments or any(_norm(seg) not in page_norm for seg in segments):
                raise ValueError(f"{fid}: quote not found on page {loc['page']}")
        variants = []
        for vt in ("base", "condition_change", "invariant_control"):
            ov = override["variants"][vt]
            variants.append({
                "variant_type": vt,
                "known_conditions": ov["known_conditions"],
                "question": ov["question"],
            })
        if variants[0]["known_conditions"] != variants[2]["known_conditions"]:
            raise ValueError(f"{fid}: base/invariant conditions differ")
        revised.append({
            "family_id": fid,
            "source_evidence_ids": base["source_evidence_ids"],
            "reference_kind": base["reference_kind"],
            "intended_change_axis": override["intended_change_axis"],
            "axis_changed_from_proposal": override.get("axis_changed_from_proposal", base.get("axis_changed_from_proposal", False)),
            "axis_changed_reason": override.get("axis_changed_reason", base.get("axis_changed_reason")),
            "revision_reason": override["revision_reason"],
            "variants": variants,
            "status": "revised_draft_pending_a_b_review_v2",
            "gold_inferred": False,
        })
    report = {
        "schema_version": SCHEMA_VERSION,
        "status": "8_families_24_variants_revised_pending_a_b_review_v2",
        "scope": "development_only_supplementary_resourced_revision_not_gold",
        "revised_families": len(revised),
        "variant_count": sum(len(f["variants"]) for f in revised),
        "families": revised,
        "unrevised_resourced_status": {
            "passed_with_gold_draft": ["R2-DEV-GA-05", "R2-DEV-UN-05", "R2-DEV-VC-03"],
            "still_blocked_source_support": ["R2-DEV-CE-03", "R2-DEV-CE-04", "R2-DEV-VC-06"],
        },
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "v1_drafts_sha256": hashlib.sha256(V1_DRAFTS.read_bytes()).hexdigest(),
            "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        },
    }
    evidence_report = {
        "schema_version": "pace-dev-pilot-supplementary-resourced-revisions-evidence-v1",
        "scope": "staged_revision_page_quotes_verified_against_frozen_v8_pages",
        "by_family": {fid: EVIDENCE[fid] for fid in REVISED},
        "all_quotes_verified_on_declared_page": True,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
    }
    return report, evidence_report


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 补充开发族重新选源草稿修订 v1（8 族）",
        "",
        f"**状态：** `{report['status']}`；8 族 / 24 变体；`gold_frozen=false`、`hidden_execution_allowed=false`。",
        "",
        "保留已评审的 v1 草稿与平台任务；本文件是待 A/B v2 复核的修订稿。",
        "",
    ]
    for fam in report["families"]:
        lines.append(f"## {fam['family_id']}（{fam['intended_change_axis']}）")
        lines.append(f"- 修订原因：{fam['revision_reason']}")
        if fam.get("axis_changed_from_proposal"):
            lines.append(f"- 轴相对原提案变更：{fam.get('axis_changed_reason')}")
        for v in fam["variants"]:
            lines.append(f"- **{v['variant_type']}** `{v['known_conditions']}`：{v['question']}")
        lines.append("")
    lines += ["## 边界", "", "- 修订稿未复核、未生成新 gold；原 3 个通过族和 3 个仍阻塞族的既有状态不变。", ""]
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

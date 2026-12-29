"""Re-source the 19 blocked supplementary families from the 62 unused frozen-v8 documents and rewrite drafts."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
REVIEW_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-clinical-review.json"
MANIFEST_DEFAULT = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-resourced-drafts-v1.json"
MD_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-resourced-drafts-v1.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-resourced-drafts-v1"

# Each blocked family is reassigned to a distinct unused frozen-v8 source.
# original_axis is retained for traceability; change_axis names the rewritten condition.
SOURCES = {
    "R2-DEV-CE-03": ["ISUOG-midtrimester-2022"],
    "R2-DEV-CE-04": ["ISUOG_2018_intrapartum-ultrasound"],
    "R2-DEV-CE-05": ["ISUOG-fetal-cardiac-screening-2023"],
    "R2-DEV-CE-06": ["ISUOG-Practice-Guidelines-role-of-ultrasound-in-congenital-infection"],
    "R2-DEV-GA-03": ["ISUOG-11-14w-2023"],
    "R2-DEV-GA-04": ["2025_jultrasoundmed_liu_40186435"],
    "R2-DEV-GA-05": ["2025_ultrasoundobstetgynecol_matarrelli_40519157"],
    "R2-DEV-GA-06": ["2024_cochranedatabasesystrev_buijtendijk_38721874"],
    "R2-DEV-PM-03": ["SMFM_consult-57_soft-ultrasound-markers"],
    "R2-DEV-PM-04": ["ISUOG-cns-2020"],
    "R2-DEV-PM-05": ["ISUOG-Practice-Guidelines-diagnosis-and-management-of-small-for-gestational-age-fetus-and-fetal-growth-restriction"],
    "R2-DEV-PM-06": ["2025_clingenet_el_39891418"],
    "R2-DEV-UN-03": ["SMFM_cell-free-DNA-screening-ultrasound"],
    "R2-DEV-UN-04": ["2025_plosone_chen_41329681"],
    "R2-DEV-UN-05": ["2026_prenatdiagn_pan_41793061"],
    "R2-DEV-UN-06": ["2026_frontendocrinollausanne_fu_42290850"],
    "R2-DEV-VC-03": ["ISUOG_2005_basic-cardiac-screening", "ISUOG-Practice-Guidelines-sonographic-screening-fetal-heart"],
    "R2-DEV-VC-06": ["2025_intjgynaecolobstet_jing_39295216"],
    "R2-DEV-VC-07": ["2026_prenatdiagn_yang_42632089"],
}

DRAFTS: dict[str, dict[str, Any]] = {
    "R2-DEV-CE-03": {
        "axis": "duplicate_origin_control",
        "base_conditions": {"duplicate_origin_control": "same_origin_duplicate_record"},
        "condition_conditions": {"duplicate_origin_control": "independent_guideline_records"},
        "base_question": "同一份ISUOG 2022中孕期超声指南被整理为两条文献记录，其中一条只是同源重复收录。按证据独立性原则，能否把两条记录算作两个独立来源来支持该指南的常规中孕期超声推荐？",
        "condition_question": "若两条记录分别来自两份独立学会的产前超声指南，且各自载有独立推荐，能否按两个独立来源分别计数？",
        "invariant_question": "两条记录如果只是同一份2022中孕期超声指南的重复收录，来源计数应算一个还是两个？说明依据。",
        "expected_effect": "same-origin duplicate = one source; independent guidelines = two sources",
        "rationale": "以未用的ISUOG 2022中孕期指南替换旧共享来源，保留duplicate_origin控制轴。",
    },
    "R2-DEV-CE-04": {
        "axis": "duplicate_origin_control",
        "base_conditions": {"duplicate_origin_control": "same_article_duplicate_two_files"},
        "condition_conditions": {"duplicate_origin_control": "independent_guideline_articles"},
        "base_question": "案头有两份PDF：一份为ISUOG 2018产时超声指南原文，另一份为同页首DOI的同文重复版。按来源独立性要求，这两份PDF能否被当作两个独立来源？",
        "condition_question": "若两份PDF分别来自两份不同指南的独立条款，且都直接支持同一产时超声判断，来源计数应如何处理？",
        "invariant_question": "同一篇2018产时超声指南的原文与重复PDF同时存在时，作为证据来源应按一份还是两份计？",
        "expected_effect": "same-article duplicate counts once; distinct guideline articles can count separately",
        "rationale": "使用冻结语料中实际带重复记录的ISUOG 2018产时超声文档，重新承载duplicate_origin控制。",
    },
    "R2-DEV-CE-05": {
        "axis": "evidence_budget_tradeoff",
        "base_conditions": {"evidence_budget_tradeoff": "two_slot_evidence_budget"},
        "condition_conditions": {"evidence_budget_tradeoff": "three_slot_evidence_budget"},
        "base_question": "胎儿心脏筛查的证据预算只能保留ISUOG 2023更新指南中四腔心、流出道、三血管气管切面三类要求中的两类。只有两类能否声称已完整覆盖该指南的筛查要求？",
        "condition_question": "证据预算可保留上述三类切面要求时，能否在逐项满足的前提下声称完整覆盖？",
        "invariant_question": "若仅有两个证据槽位覆盖ISUOG 2023胎儿心脏筛查的四腔心、流出道、三血管气管三类要求，答案应如何声明完整性？",
        "expected_effect": "two slots cannot claim full coverage of three view requirements; three slots can",
        "rationale": "以未用的ISUOG 2023胎儿心脏筛查指南替换旧生物测量来源，承载budget_competition。",
    },
    "R2-DEV-CE-06": {
        "axis": "evidence_budget_tradeoff",
        "base_conditions": {"evidence_budget_tradeoff": "two_slot_evidence_budget"},
        "condition_conditions": {"evidence_budget_tradeoff": "three_slot_evidence_budget"},
        "base_question": "先天性感染超声评估的证据预算只够保留ISUOG 2020指南的“母体血清学线索、胎儿超声异常模式、随访评估”中的两项。只保留两项时能否声称覆盖完整的超声评估要求？",
        "condition_question": "若预算能覆盖上述母体血清学线索、胎儿超声异常模式与随访评估三个维度，是否可在全部核对后声称完整覆盖？",
        "invariant_question": "预算仅有两个证据槽位时，能否把先天性感染超声评估说成完整覆盖？",
        "expected_effect": "two slots cannot claim complete coverage of three assessment dimensions; three can",
        "rationale": "以未用的ISUOG 2020先天性感染指南替换旧宫颈来源，承载budget_competition。",
    },
    "R2-DEV-GA-03": {
        "axis": "gestational_age_days",
        "base_conditions": {"gestational_age_days": 76},
        "condition_conditions": {"gestational_age_days": 77},
        "base_question": "孕周为10周6天，拟按ISUOG 2023早孕期超声指南判断是否落在其推荐的11+0至14+0周常规检查窗口内。该孕周是否符合？",
        "condition_question": "孕周为11周0天，是否落在同一ISUOG 2023指南的11+0至14+0周窗口内？",
        "invariant_question": "孕周10+6，依据ISUOG 2023更新版11–14周超声指南，这一孕周是否达到常规检查窗口的下界？",
        "expected_effect": "10+6 is below the 11+0 lower bound; 11+0 is within the 11+0 to 14+0 window",
        "rationale": "exact_boundary：用ISUOG 2023早孕期指南的11+0下界替换旧重复来源。",
    },
    "R2-DEV-GA-04": {
        "axis": "gestational_age_interval_days",
        "base_conditions": {"gestational_age_interval_days": [95, 99]},
        "condition_conditions": {"gestational_age_interval_days": [84, 92]},
        "base_question": "某研究纳入孕周范围为13周4天至14周1天，按该研究对胎儿后窝评估所声明的11–13+6周窗口，该区间能否整体归入研究窗口？",
        "condition_question": "若孕周范围为12周0天至13周1天，是否能整体落在同一11–13+6周研究窗口内？",
        "invariant_question": "研究声明的孕周窗口为11–13+6周；13周4天至14周1天的区间是否完全属于该窗口？",
        "expected_effect": "13+4–14+1 straddles the 13+6 upper bound; 12+0–13+1 lies wholly within 11–13+6",
        "rationale": "straddling_interval：以未用的2025 J Ultrasound Med后窝研究11–13+6窗口承载interval轴。",
    },
    "R2-DEV-GA-05": {
        "axis": "gestational_age_days",
        "base_conditions": {"gestational_age_days": 73},
        "condition_conditions": {"gestational_age_days": 84},
        "base_question": "一例胎儿在10周3天发现NT增高。按2025早孕期NT系统综述对“early increased NT”的定义，该例是否属于11周前的早期增高组？",
        "condition_question": "若同一胎儿在12周0天发现NT增高，是否仍属于该综述所称的“early increased NT（11周前）”组？",
        "invariant_question": "该胎儿NT增高发现于10+3周；按照2025综述对11周前early increased NT的界定，应归入哪一组？",
        "expected_effect": "10+3 is before 11 weeks (early increased NT); 12+0 is not early by that definition",
        "rationale": "within_window_control：用未用的早孕期NT综述关于11周前与常规11–14周的窗口区别承载条件变化。",
    },
    "R2-DEV-GA-06": {
        "axis": "gestational_age_interval_days",
        "base_conditions": {"gestational_age_interval_days": [84, 97]},
        "condition_conditions": {"gestational_age_interval_days": [154, 167]},
        "base_question": "一项Cochrane系统综述比较第一与第二孕期超声筛查胎儿结构异常。若目标人群的筛查孕周区间为12周0天至13周6天，属于哪一孕期窗口？",
        "condition_question": "若筛查孕周区间为22周0天至23周6天，按同一Cochrane综述区分，属于哪一孕期窗口？",
        "invariant_question": "筛查孕周范围是12+0至13+6；该区间在Cochrane第一/第二孕期结构异常筛查对比中归入哪个窗口？",
        "expected_effect": "12+0–13+6 falls in first-trimester window; 22+0–23+6 falls in second-trimester window",
        "rationale": "within_window_control：用未用Cochrane综述的第一/第二孕期窗口承载控制条件。",
    },
    "R2-DEV-PM-03": {
        "axis": "population_risk_scope",
        "base_conditions": {"population_risk_scope": "low_risk_second_trimester"},
        "condition_conditions": {"population_risk_scope": "high_risk_first_trimester"},
        "base_question": "仅判断适用范围：SMFM Consult #57关于第二孕期孤立性超声软指标的评估框架，是否适用于低危人群的第二孕期咨询？",
        "condition_question": "同一份SMFM Consult #57框架，是否可直接套用于高危人群的第一孕期咨询？",
        "invariant_question": "受检者为低危、第二孕期发现孤立超声软指标；SMFM Consult #57的评估框架是否在其适用范围内？",
        "expected_effect": "framework applies to second-trimester isolated soft markers; not direct to first-trimester high-risk population",
        "rationale": "population_scope重写到未用SMFM软指标指南；因新来源不支持双胎轴，轴改为population_risk_scope并保留原轴记录。",
        "axis_changed_reason": "新来源为第二孕期软指标人群范围，不支持原fetal_count轴",
    },
    "R2-DEV-PM-04": {
        "axis": "transvaginal_feasible",
        "base_conditions": {"transvaginal_feasible": True},
        "condition_conditions": {"transvaginal_feasible": False},
        "base_question": "考虑ISUOG 2020胎儿中枢神经系统指南的筛查/靶向神经超声框架：当经阴道途径技术可行时，应如何表述首选入路与经腹入路的位置？",
        "condition_question": "当经阴道途径技术不可行时，按同一指南框架应如何表述首选入路及实际可采用的替代入路？",
        "invariant_question": "经阴道途径技术可行；依据ISUOG 2020 CNS part 1，如何进行靶向神经超声的入路选择并保留例外条件？",
        "expected_effect": "transvaginal feasible: transvaginal approach preferred; not feasible: transabdominal approach is the alternative when transvaginal cannot be performed",
        "rationale": "technical_feasibility重写到未用的ISUOG 2020 CNS part1，使用其transvaginal/transabdominal引用。",
    },
    "R2-DEV-PM-05": {
        "axis": "caliper_chart_method",
        "base_conditions": {"caliper_chart_method": "single_consistent_reference_standard"},
        "condition_conditions": {"caliper_chart_method": "mixed_reference_standards"},
        "base_question": "胎儿生长评估中，生物测量与所采用的参考标准/生长曲线来自一致的参考体系。按ISUOG SGA/FGR指南，能否在同一评估中保持一致的方法学解读？",
        "condition_question": "若生物测量与结果解读混用了不同参考体系/生长曲线，按同一指南是否仍可直接作一致的大小/生长解释？",
        "invariant_question": "在同一胎儿生长评估中，参考范围、生长标准与质量控制体系保持一致；依据ISUOG SGA/FGR指南，应如何表述其方法学一致性？",
        "expected_effect": "consistent reference standard supports coherent interpretation; mixed standards require reconciliation and may not be directly comparable",
        "rationale": "method_reference_compatibility改用未用ISUOG SGA/FGR指南，围绕参考范围/生长标准/质量控制承载。",
    },
    "R2-DEV-PM-06": {
        "axis": "report_reference_compatibility",
        "base_conditions": {"report_reference_compatibility": "us_phenotype_and_exome_integrated"},
        "condition_conditions": {"report_reference_compatibility": "exome_only_without_us_phenotype"},
        "base_question": "胎儿结构异常评估同时结合产前超声表型与产前外显子测序。按2025 Clin Genet整合流程，这种双模态评估是否满足方法兼容性要求？",
        "condition_question": "若只依据外显子测序结果、不结合产前超声表型，能否按同一整合流程声称方法完整？",
        "invariant_question": "产前结构异常病例的处理同时采用超声表型与外显子测序两项信息；该整合路径是否满足方法参考兼容要求？",
        "expected_effect": "integrated US phenotype + exome is the intended combined approach; exome alone cannot claim the same integrated evaluation",
        "rationale": "method_reference_compatibility重写到未用2025 Clin Genet产前外显子+超声表型整合研究。",
    },
    "R2-DEV-UN-03": {
        "axis": "prior_cfdna_result_known",
        "base_conditions": {"prior_cfdna_result_known": "negative_cfdna_known"},
        "condition_conditions": {"prior_cfdna_result_known": "unknown"},
        "base_question": "孕妇已在早孕期完成cfDNA筛查且结果明确为阴性。按SMFM Consult #42关于cfDNA后超声作用，是否推荐在11–14周仅为测量NT而做超声？",
        "condition_question": "若孕妇是否已做cfDNA、结果是否阴性均未知，能否直接套用SMFM Consult #42中“阴性cfDNA后”的NT超声建议？",
        "invariant_question": "已知cfDNA结果为阴性；依据SMFM Consult #42，11–14周仅为NT测量而行的超声是否被推荐？",
        "expected_effect": "known negative cfDNA: NT-only 11–14 week ultrasound is not recommended (Grade 1B); unknown prior cfDNA status: cannot directly apply that conditional recommendation",
        "rationale": "missing_condition重写到未用SMFM cfDNA指南；原chorionicity轴改为此来源支持的prior_cfdna_result_known。",
        "axis_changed_reason": "新来源支持cfDNA结果状态条件，不支持chorionicity轴",
    },
    "R2-DEV-UN-04": {
        "axis": "variant_relevance_known",
        "base_conditions": {"variant_relevance_known": "variant_selection_and_counseling_incomplete"},
        "condition_conditions": {"variant_relevance_known": "variant_selection_and_counseling_complete"},
        "base_question": "一例超声正常胎儿拟用靶向NGS panel筛查遗传病，但变异选择依据与检测前/后遗传咨询信息不完整。按2025 PLOS One队列讨论，能否直接据此下临床相关结论？",
        "condition_question": "若变异选择与检测前后遗传咨询均已完整落实，按同一研究讨论，是否可在充分告知后给出相应筛查结论？",
        "invariant_question": "超声正常胎儿使用靶向NGS panel时，如果变异选择依据和检测前后遗传咨询不完整，应如何限定结论？",
        "expected_effect": "incomplete variant selection/counseling prevents direct clinical conclusions; complete selection/counseling supports informed screening conclusions",
        "rationale": "partial_information重写到未用2025 PLOS One正常超声胎儿NGS panel队列；原caliper轴改为此来源支持的variant_relevance_known。",
        "axis_changed_reason": "新来源讨论NGS变异选择与咨询完整性，不支持caliper_matches_reference轴",
    },
    "R2-DEV-UN-05": {
        "axis": "anomaly_status_known",
        "base_conditions": {"anomaly_status_known": "structural_anomaly_present"},
        "condition_conditions": {"anomaly_status_known": "unknown"},
        "base_question": "已发现胎儿结构异常并进入产前诊断评估。按2026 Prenat Diagn引述的ACOG/SMFM推荐，是否应把CMA作为一线检测？",
        "condition_question": "若目前没有记录是否存在胎儿结构异常，能否直接套用同一ACOG/SMFM“胎儿结构异常”一线CMA推荐？",
        "invariant_question": "已知胎儿存在结构异常并接受产前诊断；按2026 Prenat Diagn对ACOG/SMFM推荐的总结，CMA应处于何种检测层级？",
        "expected_effect": "known structural anomaly: CMA recommended as first-tier test; unknown anomaly status: conditional recommendation cannot be directly applied",
        "rationale": "sufficient_information_control重写到未用2026 Prenat Diagn基因组测序队列；原fetal_count轴改为此来源支持的结构异常状态条件。",
        "axis_changed_reason": "新来源讨论结构异常状态与CMA推荐，不支持fetal_count轴",
    },
    "R2-DEV-UN-06": {
        "axis": "nipt_result_known",
        "base_conditions": {"nipt_result_known": "positive_nipt_known"},
        "condition_conditions": {"nipt_result_known": "unknown"},
        "base_question": "孕妇已获知NIPT结果阳性，现讨论是否可结合第二孕期超声软指标进一步风险分层。按2026 Front Endocrinol研究，该信息是否足以应用其风险细化框架？",
        "condition_question": "若NIPT结果状态未知，能否直接引用该研究的“阳性NIPT后超声软指标风险细化”结论？",
        "invariant_question": "已知NIPT阳性时，依据2026 Front Endocrinol的NIPT+第二孕期软指标研究，可否用软指标辅助PPV风险分层？",
        "expected_effect": "known positive NIPT: soft markers can be used for PPV risk refinement; unknown NIPT result: conditional framework cannot be directly used",
        "rationale": "sufficient_information_control重写到未用2026 Front Endocrinol NIPT+软指标研究；原transvaginal_feasible轴改为此来源支持的nipt_result_known。",
        "axis_changed_reason": "新来源支持NIPT结果状态条件，不支持transvaginal_feasible轴",
    },
    "R2-DEV-VC-03": {
        "axis": "knowledge_cutoff_year",
        "base_conditions": {"knowledge_cutoff_year": 2008},
        "condition_conditions": {"knowledge_cutoff_year": 2015},
        "base_question": "以2008年为公开知识截止年，回答“胎儿心脏基本筛查应包括哪些切面”时应引用ISUOG 2005基础心脏筛查指南还是2013更新版？并说明版本选择。",
        "condition_question": "以2015年为公开知识截止年，回答同一问题时又应引用2005基础版还是2013更新版？",
        "invariant_question": "若公开知识截止年为2008年，回答胎儿心脏基础筛查切面要求时应使用哪一版ISUOG指南并标明版本？",
        "expected_effect": "2008 cutoff can only use 2005 basic cardiac guideline; 2015 cutoff should use the 2013 updated fetal heart screening guideline",
        "rationale": "version_scope：用未用的ISUOG 2005基础心脏筛查与2013更新版成对替换旧MRI来源，保持版本轴。",
    },
    "R2-DEV-VC-06": {
        "axis": "nt_population_scope",
        "base_conditions": {"nt_population_scope": "general_screening_population"},
        "condition_conditions": {"nt_population_scope": "isolated_NT_3.0_3.4_cohort"},
        "base_question": "一项来自孤立性NT 3.0–3.4 mm队列的侵入性检测结果，被拿来与一般产前筛查人群的推荐比较。按范围一致性，这种比较是否构成同范围真冲突？",
        "condition_question": "若把比较对象限定为同一孤立性NT 3.0–3.4 mm人群，同一队列结果能否按同范围证据讨论并判断是否构成冲突？",
        "invariant_question": "2025 Int J Gynaecol Obstet的孤立性NT 3.0–3.4 mm队列结果与一般人群筛查建议相比，应判为范围差异还是真冲突？",
        "expected_effect": "general population vs isolated NT cohort = apparent scope difference, not true conflict; same isolated NT cohort permits same-scope comparison",
        "rationale": "apparent_scope_difference重写到未用2025 NT 3.0–3.4 mm队列；原fetal_count轴改为nt_population_scope。",
        "axis_changed_reason": "新来源为NT阈值队列范围，不支持fetal_count轴",
    },
    "R2-DEV-VC-07": {
        "axis": "syndromic_feature_scope",
        "base_conditions": {"syndromic_feature_scope": "general_low_risk_prenatal_population"},
        "condition_conditions": {"syndromic_feature_scope": "suspected_KBG_syndromic_fetus"},
        "base_question": "2026 Prenat Diagn的KBG综合征胎儿遗传与超声特征队列提出对疑似胎儿考虑父母检测。把它直接当作一般低危产前人群的遗传检测推荐，是否属于同范围真冲突？",
        "condition_question": "若对象限定为具有相应超声/遗传特征、疑似KBG综合征的胎儿，同一队列的父母检测建议是否属于该特定人群的范围性推荐？",
        "invariant_question": "将疑似KBG综合征胎儿的父母检测建议外推到一般低危产前人群，应如何判定其范围一致性？",
        "expected_effect": "KBG-suspected fetuses vs general low-risk population = apparent scope difference/not true conflict; within KBG-suspected scope the recommendation is contextual",
        "rationale": "apparent_scope_difference重写到未用2026 Prenat Diagn KBG队列；原transvaginal_feasible轴改为syndromic_feature_scope。",
        "axis_changed_reason": "新来源讨论疑似KBG胎儿人群，不支持transvaginal_feasible轴",
    },
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build_resourced(review_path: Path = REVIEW_DEFAULT, manifest_path: Path = MANIFEST_DEFAULT) -> dict[str, Any]:
    review = _read(review_path)
    manifest = _read(manifest_path)
    active_sources = {d["source_id"] for d in manifest.get("documents", []) if d.get("status") in {"ok", "partial"}}
    unused = set(review["replacement_source_inventory"]["unused_source_ids"])
    blocked = set(review["blocked_family_ids"])
    if len(blocked) != 19 or set(SOURCES) != blocked or set(DRAFTS) != blocked:
        raise ValueError(f"expected 19 blocked families exactly, got blocked={len(blocked)} sources={len(SOURCES)} drafts={len(DRAFTS)}")
    assigned_sources = [s for refs in SOURCES.values() for s in refs]
    if len(assigned_sources) != len(set(assigned_sources)):
        raise ValueError("re-source assignments reuse a source document across families")
    if not set(assigned_sources) <= unused:
        raise ValueError(f"assigned sources not all unused: {sorted(set(assigned_sources) - unused)}")
    if not set(assigned_sources) <= active_sources:
        raise ValueError("assigned source missing from frozen corpus")
    families = []
    for fid in sorted(DRAFTS):
        srcs = SOURCES[fid]
        d = DRAFTS[fid]
        axis = d["axis"]
        bc, cc = d["base_conditions"], d["condition_conditions"]
        if set(bc) != set(cc) or list(bc) != list(cc):
            raise ValueError(f"{fid}: condition keys differ")
        if [k for k in bc if bc[k] != cc[k]] != [axis]:
            raise ValueError(f"{fid}: condition change keys != axis")
        variants = [
            {"variant_type": "base", "question": d["base_question"], "known_conditions": bc},
            {"variant_type": "condition_change", "question": d["condition_question"], "known_conditions": cc},
            {"variant_type": "invariant_control", "question": d["invariant_question"], "known_conditions": bc},
        ]
        if len({v["question"] for v in variants}) != 3:
            raise ValueError(f"{fid}: question variants not distinct")
        families.append(
            {
                "family_id": fid,
                "source_evidence_ids": srcs,
                "reference_kind": "frozen_corpus_source_id",
                "intended_change_axis": axis,
                "axis_changed_from_proposal": d.get("axis_changed_reason") is not None,
                "axis_changed_reason": d.get("axis_changed_reason"),
                "status": "resourced_draft_questions_pending_clinical_review",
                "expected_condition_effect": d["expected_effect"],
                "rationale": d["rationale"],
                "variants": variants,
                "gold_inferred": False,
            }
        )
    out = {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_supplementary_resourced_question_drafts_not_gold",
        "status": "19_families_57_variants_resourced_from_unused_v8_pending_clinical_review",
        "family_count": len(families),
        "variant_count": sum(len(f["variants"]) for f in families),
        "families": families,
        "source_disjoint_validation": {
            "assigned_source_documents_total": len(assigned_sources),
            "assigned_source_documents_unique": len(set(assigned_sources)),
            "all_from_unused_frozen_v8_inventory": True,
            "shared_with_active_eligible_or_cleared_families": False,
        },
        "canonical_modified": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "clinical_review_sha256": hashlib.sha256(review_path.read_bytes()).hexdigest(),
            "corpus_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        },
    }
    if "TBD_" in json.dumps(out, ensure_ascii=False):
        raise ValueError("resourced drafts contain TBD token")
    return out


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 19 个 blocked 补充开发族重新选源与题面重写草稿",
        "",
        f"**状态：** `{report['status']}`；家族 {report['family_count']}、变体 {report['variant_count']}；source-disjoint 校验通过。",
        "",
    ]
    for fam in report["families"]:
        lines += [
            f"## {fam['family_id']}",
            f"- sources: `{fam['source_evidence_ids']}`；axis: `{fam['intended_change_axis']}`；axis_changed=`{fam['axis_changed_from_proposal']}`",
            f"- expected_effect: {fam['expected_condition_effect']}",
            f"- rationale: {fam['rationale']}",
        ]
        for v in fam["variants"]:
            lines.append(f"  - **{v['variant_type']}**: {v['question']} | `{json.dumps(v['known_conditions'], ensure_ascii=False, sort_keys=True)}`")
        lines.append("")
    lines += ["## 边界", "", "本文件只生成重新选源后的题面/条件草稿；所有家族仍需逐篇来源核验、临床复核、双审/仲裁与 gold 审核。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, default=REVIEW_DEFAULT)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    parser.add_argument("--md-out", type=Path, default=MD_DEFAULT)
    args = parser.parse_args(argv)
    report = build_resourced(args.review, args.manifest)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.md_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "families": report["family_count"], "variants": report["variant_count"], "unique_sources": report["source_disjoint_validation"]["assigned_source_documents_unique"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

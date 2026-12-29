"""Author draft question stems and three variants for the 21 source-resolved supplementary family proposals."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
CLEAN_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-batch-clean.json"
EVIDENCE_DEFAULT = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/evidence_candidates.json"
MANIFEST_DEFAULT = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-family-drafts-v1.json"
MD_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-family-drafts-v1.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-family-drafts-v1"

# Each entry is keyed by proposed_family_id; task/coverage_dimension/axis/evidence
# are copied from the cleaned project-125 plan and re-validated below.
DRAFTS: dict[str, dict[str, Any]] = {
    "R2-DEV-CE-03": {
        "base_conditions": {"duplicate_origin_control": "same_origin_duplicate_record"},
        "condition_conditions": {"duplicate_origin_control": "independent_guideline_records"},
        "invariant_conditions": {"duplicate_origin_control": "same_origin_duplicate_record"},
        "base_question": "同一份ISUOG 2019生物测量指南的片段被以两条记录呈现，其中一条只是同源重复记录。按证据独立性原则，能否把这两条记录计为两个独立来源来支持生物测量/EFW报告义务？",
        "condition_question": "两份记录分别来自两份独立指南的独立条款，均支持同一生物测量/EFW报告义务。按证据独立性原则，能否把它们计为两个独立来源？",
        "invariant_question": "若两条记录实为同一份2019生物测量指南的同源重复，并非两份独立文献，证据计数应按一个来源还是两个来源计算？请说明理由。",
        "expected_effect": "same-origin duplicate counts as one source; independent guidelines count as two",
        "rationale": "测试duplicate_origin控制：同源重复不可重复计数；独立来源可分别支持。",
        "review_flags": ["source_independence_review_required", "condition_change_uses_hypothetical_independent_sources"],
    },
    "R2-DEV-CE-04": {
        "base_conditions": {"duplicate_origin_control": "two_pdfs_same_article_duplicate"},
        "condition_conditions": {"duplicate_origin_control": "two_pdfs_distinct_guideline_articles"},
        "invariant_conditions": {"duplicate_origin_control": "two_pdfs_same_article_duplicate"},
        "base_question": "案头有两份PDF：一份是ISUOG 2016侵入性产前诊断指南原文，另一份是同文重复版（同一页首DOI）。引用羊膜腔穿刺条款时，这两份PDF能否算作两个独立来源？",
        "condition_question": "案头两份PDF分别来自ISUOG 2016与另一独立学会的不同指南条款，均讨论羊膜腔穿刺时机。引用时能否算作两个独立来源？",
        "invariant_question": "两份PDF页首DOI相同、内容为同一篇2016侵入性产前诊断指南的重复版。作为来源计数时，应算一个来源还是两个来源？",
        "expected_effect": "duplicate PDF records count once; distinct guideline articles can count as two sources",
        "rationale": "使用冻结语料中的实际同文重复记录解析duplicate_origin，区分原PDF与duplicate副本。",
        "review_flags": ["source_pair_is_duplicate_record_in_frozen_manifest"],
    },
    "R2-DEV-CE-05": {
        "base_conditions": {"evidence_budget_tradeoff": "two_slot_evidence_budget"},
        "condition_conditions": {"evidence_budget_tradeoff": "three_slot_evidence_budget"},
        "invariant_conditions": {"evidence_budget_tradeoff": "two_slot_evidence_budget"},
        "base_question": "证据预算只够保留ISUOG 2019生物测量指南的三项要点（大小/生长区分、EFW报告要素、卡尺放置）中的两项。仅凭两项预算，能否声称已完整回答该指南的综合要求？",
        "condition_question": "证据预算足够保留上述三项ISUOG 2019生物测量要点。此时能否声称已完整覆盖该指南的综合要求？",
        "invariant_question": "若检索预算只能保留三项生物测量指南要点中的两项，答案应如何声明证据完整性？",
        "expected_effect": "two-slot budget cannot claim complete coverage of all three requirements; three-slot budget can",
        "rationale": "预算竞争族：测试在证据槽位不足时是否明确缺口而非假称完整。",
        "review_flags": ["budget_priority_order_not_specified_by_evidence"],
    },
    "R2-DEV-CE-06": {
        "base_conditions": {"evidence_budget_tradeoff": "two_slot_evidence_budget"},
        "condition_conditions": {"evidence_budget_tradeoff": "three_slot_evidence_budget"},
        "invariant_conditions": {"evidence_budget_tradeoff": "two_slot_evidence_budget"},
        "base_question": "宫颈长度测量记录的证据预算只允许保留“排空膀胱、显示结构、三次测量取最短技术合格值”中的两项。只有两项能否判定记录满足ISUOG 2022全部合规要求？",
        "condition_question": "证据预算可保留上述三项宫颈长度测量要点。此时能否在核实三项均满足后判定记录合规？",
        "invariant_question": "若证据预算只能保留宫颈长度测量的两项要求而缺一项，是否仍可声称记录完全合规？",
        "expected_effect": "missing one of prep/landmark/repetition blocks full compliance; all three slots permit compliance",
        "rationale": "同一指南三个前置/测量要求共同构成合规条件，测试证据不足时不得越权判定。",
        "review_flags": ["budget_reduction_requires_clear_missing_obligation"],
    },
    "R2-DEV-GA-03": {
        "base_conditions": {"gestational_age_days": 104},
        "condition_conditions": {"gestational_age_days": 105},
        "invariant_conditions": {"gestational_age_days": 104},
        "base_question": "可靠定孕周为14周6天。仅按ISUOG 2016羊膜腔穿刺条款解释孕周下界，该孕周是否已达到15+0 completed weeks的要求？",
        "condition_question": "可靠定孕周为15周0天。仅按ISUOG 2016羊膜腔穿刺条款解释孕周下界，该孕周是否已达到要求？",
        "invariant_question": "孕周经可靠核定是14周6天；只解释ISUOG 2016羊膜腔穿刺最低孕周条款，目前是否达标？",
        "expected_effect": "14+6 does not meet the 15+0 completed-weeks lower bound; 15+0 meets it",
        "rationale": "exact_boundary：需明确completed weeks的边界并引用Grade A条款。",
        "review_flags": ["shares_evidence_and_axis_with_excluded_old_GA01", "avoid_reusing_PU-L4-004_risk_scenario"],
    },
    "R2-DEV-GA-04": {
        "base_conditions": {"gestational_age_interval_days": [152, 156]},
        "condition_conditions": {"gestational_age_interval_days": [145, 149]},
        "invariant_conditions": {"gestational_age_interval_days": [152, 156]},
        "base_question": "可靠孕周只能确定为21周5天至22周2天。按2023胎儿MRI指南，能否对这一整段区间不作区分地套用“22周前部分病例可获益”而忽略其后表述？",
        "condition_question": "可靠孕周确定在20周5天至21周2天之间。按同一2023指南，该整段区间是否都落在“22周前部分病例可获益”的范围内，无需分段套用“其后”表述？",
        "invariant_question": "孕周区间为21+5至22+2，跨越22周界线。依据2023胎儿MRI指南的22周前后限定，应采用统一表述还是分段表述？",
        "expected_effect": "interval straddling 22+0 must be split; interval wholly before 22 weeks can use the before-22 statement",
        "rationale": "straddling_interval：用22周边界测试区间跨界时的限定结构。",
        "review_flags": ["shares_evidence_and_axis_with_existing_eligible_GA02"],
    },
    "R2-DEV-GA-05": {
        "base_conditions": {"gestational_age_days": 122},
        "condition_conditions": {"gestational_age_days": 133},
        "invariant_conditions": {"gestational_age_days": 122},
        "base_question": "可靠孕周为17周3天，处于ISUOG 2016羊膜腔穿刺15+0 completed weeks门槛之内。按该条款，应如何表述最低门槛与推荐等级？",
        "condition_question": "可靠孕周为19周0天，同样处于该门槛之内。按同一ISUOG 2016条款，最低门槛与推荐等级应如何表述？",
        "invariant_question": "孕周17+3，已高于ISUOG 2016羊膜腔穿刺的15+0 completed weeks门槛；条款自身要求的最低门槛和推荐强度是什么？",
        "expected_effect": "within-window control: both 17+3 and 19+0 satisfy the same 15+0 threshold and Grade A statement",
        "rationale": "within_window_control：确认窗口内条件改变不改变条款门槛和推荐等级表述。",
        "review_flags": ["condition_change_answer_stable_control", "shares_evidence_and_axis_with_excluded_old_GA01"],
    },
    "R2-DEV-GA-06": {
        "base_conditions": {"gestational_age_interval_days": [117, 121]},
        "condition_conditions": {"gestational_age_interval_days": [145, 149]},
        "invariant_conditions": {"gestational_age_interval_days": [117, 121]},
        "base_question": "可靠孕周区间是16周5天至17周2天。按2023胎儿MRI指南，能否把整段区间归入“18周前通常无额外信息”的范围？",
        "condition_question": "可靠孕周区间是20周5天至21周2天。按同一2023指南，“18周前通常无额外信息”是否适用于该整段区间？",
        "invariant_question": "孕周可靠范围16+5至17+2，全部位于18周之前。依据2023胎儿MRI指南，应如何描述该区间的额外信息价值？",
        "expected_effect": "16+5–17+2 falls wholly before 18 weeks (no additional usually); 20+5–21+2 is after 18 weeks and before 22 weeks (some additional may be obtained)",
        "rationale": "within_window_control：两个未跨18周边界的窗口对照，检验18周条款适用性。",
        "review_flags": ["shares_evidence_and_axis_with_existing_eligible_GA02"],
    },
    "R2-DEV-PM-03": {
        "base_conditions": {"fetal_count": 1},
        "condition_conditions": {"fetal_count": 2},
        "invariant_conditions": {"fetal_count": 1},
        "base_question": "仅判断文件适用范围：对单胎妊娠的常规染色体筛查咨询，ISPD 2023 NIPT立场声明是否覆盖？",
        "condition_question": "仅判断文件适用范围：对双胎妊娠的常规染色体筛查咨询，ISPD 2023 NIPT立场声明是否覆盖？",
        "invariant_question": "受检者为单胎、咨询常规染色体筛查；ISPD 2023这份NIPT立场声明是否在适用范围内？",
        "expected_effect": "singleton unselected population is covered; twin pregnancy is explicitly outside and addressed by a separate statement",
        "rationale": "population_scope：单胎/双胎范围翻转，测试声明覆盖范围。",
        "review_flags": ["overlaps_existing_PM-01_evidence_and_axis"],
    },
    "R2-DEV-PM-04": {
        "base_conditions": {"transvaginal_feasible": True},
        "condition_conditions": {"transvaginal_feasible": False},
        "invariant_conditions": {"transvaginal_feasible": True},
        "base_question": "本例经阴道途径技术上可行。按CNS part 2指南，针对性胎儿神经超声的首选途径与例外条件应如何表述？",
        "condition_question": "本例经阴道途径技术上不可行（如胎位或双胎情形）。按同一CNS part 2指南，应如何表述首选途径及本例实际改行途径？",
        "invariant_question": "已确认经阴道途径技术上可行；依CNS part 2，进行针对性胎儿神经超声应选择哪条途径，何时才改经腹？",
        "expected_effect": "feasible: transvaginal preferred; infeasible: transvaginal remains preferred but transabdominal is used under the GPP exception",
        "rationale": "technical_feasibility：可行/不可行翻转，测试首选与GPP例外同时保留。",
        "review_flags": ["overlaps_existing_PM-02_evidence_and_axis"],
    },
    "R2-DEV-PM-05": {
        "base_conditions": {"caliper_chart_method": "two_charts_different_instructions"},
        "condition_conditions": {"caliper_chart_method": "two_charts_same_instructions"},
        "invariant_conditions": {"caliper_chart_method": "two_charts_different_instructions"},
        "base_question": "同一次胎儿生物测量同时用于孕周确定和大小评估，所选两张参考曲线的卡尺放置说明不同。按2019指南，能否声称同一次卡尺放置同时符合两张曲线的方法？",
        "condition_question": "同一次胎儿生物测量同时用于孕周确定和大小评估，所选两张参考曲线的卡尺放置说明相同。按同一2019指南，同一次卡尺放置能否同时符合两项用途的方法要求？",
        "invariant_question": "一张生物测量图要同时用于孕周和大小评估，而两张所选参考曲线的卡尺说明不一致；按2019生物测量指南，应怎样放置卡尺并如何说明两曲线兼容性？",
        "expected_effect": "different chart instructions cannot both be satisfied by one placement; same instructions allow one placement to satisfy both",
        "rationale": "method_reference_compatibility：用两曲线卡尺说明不同/相同测试兼容性。",
        "review_flags": ["overlaps_CE-02_rewrite_evidence_and_caliper_axis"],
    },
    "R2-DEV-PM-06": {
        "base_conditions": {"report_reference_compatibility": "formula_only_reference_missing"},
        "condition_conditions": {"report_reference_compatibility": "formula_and_reference_present"},
        "invariant_conditions": {"report_reference_compatibility": "formula_only_reference_missing"},
        "base_question": "EFW报告写明了计算公式，却未注明所用参考曲线/标准。按ISUOG 2019报告要素，该报告是否完整？",
        "condition_question": "EFW报告同时写明了计算公式和所用参考曲线/标准。按同一ISUOG 2019报告要素，该报告是否完整？",
        "invariant_question": "EFW报告含有计算公式但缺少参考/标准说明；依据ISUOG 2019报告条目，能否判定其EFW报告要素完整？",
        "expected_effect": "formula without reference/standard is incomplete; formula plus reference/standard is complete",
        "rationale": "method_reference_compatibility：EFW报告要素完整性随参考依据补齐而翻转。",
        "review_flags": ["report_axis_name_not_exactly_E-REPORT_wording"],
    },
    "R2-DEV-UN-03": {
        "base_conditions": {"chorionicity": "unknown"},
        "condition_conditions": {"chorionicity": "dichorionic"},
        "invariant_conditions": {"chorionicity": "unknown"},
        "base_question": "无并发症双胎，孕20周，资料未写绒毛膜性。按2025双胎指南，能否给出唯一后续超声间隔？请说明可分述的分支。",
        "condition_question": "无并发症双胎，孕20周，已确认双绒毛膜。按同一2025指南，后续超声间隔是什么（并说明并发症时的例外）？",
        "invariant_question": "孕20周、目前无并发症的双胎，但绒毛膜性缺失；依据2025双胎指南，能否直接确定单一随访间隔，还是要核验分支？",
        "expected_effect": "unknown chorionicity: no single interval, must state DC/MC branches; confirmed DC uncomplicated: every 4 weeks after anomaly scan (with complication escalation)",
        "rationale": "missing_condition：缺绒毛膜性保留分支，条件补足后给出DC间隔。",
        "review_flags": ["overlaps_existing_UN-01_evidence_and_axis"],
    },
    "R2-DEV-UN-04": {
        "base_conditions": {"caliper_matches_reference": "unknown"},
        "condition_conditions": {"caliper_matches_reference": True},
        "invariant_conditions": {"caliper_matches_reference": "unknown"},
        "base_question": "头围报告写明参考曲线，但未提供卡尺放置是否与该曲线方法一致的信息。能否据此确认测量方法可比？",
        "condition_question": "头围报告写明参考曲线，且已核实卡尺放置与该曲线方法一致。按同一2019指南，能否确认该测量方法可比？",
        "invariant_question": "HC报告标明了所用参考曲线，却缺少卡尺与该曲线方法一致性的核验记录；目前能否判定方法可比？",
        "expected_effect": "without caliper-reference consistency cannot confirm comparability; with confirmed consistency can",
        "rationale": "partial_information：缺卡尺一致性信息时拒绝对方法可比性下结论。",
        "review_flags": ["overlaps_existing_UN-02_evidence_and_axis"],
    },
    "R2-DEV-UN-05": {
        "base_conditions": {"fetal_count": "singleton"},
        "condition_conditions": {"fetal_count": "unknown"},
        "invariant_conditions": {"fetal_count": "singleton"},
        "base_question": "已知为单胎、unselected人群的常规染色体筛查咨询。按ISPD 2023声明，能否直接引用其NIPT范围结论？",
        "condition_question": "胎数未记录（单胎或双胎未知）的常规染色体筛查咨询。按同一ISPD 2023声明，能否直接引用其单胎NIPT范围结论？",
        "invariant_question": "在已知单胎且为未选择人群的常规筛查中，ISPD 2023声明的NIPT范围结论是否适用？",
        "expected_effect": "known singleton permits statement scope; unknown fetal count prevents direct application",
        "rationale": "sufficient_information_control：胎数已知/缺失的反转，测试声明范围适用性。",
        "review_flags": ["overlaps_PM-03_fetal_count_axis_but_unknown_condition"],
    },
    "R2-DEV-UN-06": {
        "base_conditions": {"transvaginal_feasible": True},
        "condition_conditions": {"transvaginal_feasible": "unknown"},
        "invariant_conditions": {"transvaginal_feasible": True},
        "base_question": "已确认经阴道途径技术上可行。按CNS part 2指南，针对性胎儿神经超声的首选途径是什么？",
        "condition_question": "经阴道途径是否技术上可行尚无记录。按同一CNS part 2指南，能否直接决定采用经阴道还是经腹途径？",
        "invariant_question": "病例已确认经阴道途径技术可行；按CNS part 2，首选途径和替代例外分别是什么？",
        "expected_effect": "known feasible: transvaginal preferred; unknown feasibility: cannot decide whether exception applies",
        "rationale": "sufficient_information_control：可行性信息缺失时不能跳过可行性判定。",
        "review_flags": ["overlaps_PM-04_evidence_and_axis_but_unknown_condition"],
    },
    "R2-DEV-VC-03": {
        "base_conditions": {"knowledge_cutoff_year": 2020},
        "condition_conditions": {"knowledge_cutoff_year": 2024},
        "invariant_conditions": {"knowledge_cutoff_year": 2020},
        "base_question": "以2020年为公开知识截止年，引用ISUOG胎儿MRI指南解释18周前条款时，应注明哪个版本及相应原文限定？",
        "condition_question": "以2024年为公开知识截止年，引用ISUOG胎儿MRI指南解释同一18周前条款时，应注明哪个版本及相应原文限定？",
        "invariant_question": "公开知识截止年固定为2020年，回答ISUOG胎儿MRI的18周前额外信息条款时，应使用哪一版并标明哪些版本限定？",
        "expected_effect": "2020 cutoff uses 2017 wording (without transvaginal qualifier); 2024 cutoff uses 2023 version with (transvaginal) qualifier",
        "rationale": "version_scope：截止年切换导致版本与对照对象措辞变化。",
        "review_flags": ["overlaps_existing_VC-01_evidence_and_axis"],
    },
    "R2-DEV-VC-04": {
        "base_conditions": {"conflict_scope": "same_isolated_NT_scope"},
        "condition_conditions": {"conflict_scope": "structural_anomaly_present"},
        "invariant_conditions": {"conflict_scope": "same_isolated_NT_scope"},
        "base_question": "两篇文献均讨论孤立性NT 3.0–3.4 mm且结构异常已排除的早孕期胎儿：一篇主张首选核型/CMA等侵入性诊断，另一篇认为可用cfDNA+CNV替代。两者是否构成同范围真冲突？",
        "condition_question": "若该胎儿同时存在其他结构异常（Carta p.8的适用前提要求结构异常已排除），同一对文献的推荐是否仍构成同范围真冲突？",
        "invariant_question": "在孤立性NT 3.0–3.4 mm、已排除结构异常的同一早孕期人群中，一篇推荐侵入性核型/CMA，另一篇推荐cfDNA+CNV替代；按范围一致性标准是否属于真冲突？",
        "expected_effect": "same isolated NT with structural anomalies excluded = true conflict; structural anomaly present falls outside source B's stated scope and does not establish same-scope conflict",
        "rationale": "confirmed_same_scope_conflict：使用G1双侧来源，测试范围一致时冲突/范围差异时非冲突。",
        "review_flags": ["sources_from_G1_project134"],
    },
    "R2-DEV-VC-05": {
        "base_conditions": {"conflict_scope": "same_isolated_NVFGB_scope"},
        "condition_conditions": {"conflict_scope": "associated_structural_anomalies_present"},
        "invariant_conditions": {"conflict_scope": "same_isolated_NVFGB_scope"},
        "base_question": "两篇文献均针对孤立性胆囊未显示（NVFGB）且无其他结构异常的胎儿：一篇主张常规核型/羊穿，另一篇称孤立NVFGB不需羊穿。是否构成同范围真冲突？",
        "condition_question": "若该胎儿同时合并其他结构异常（而非孤立性NVFGB），同一对文献的推荐是否仍构成同范围真冲突？",
        "invariant_question": "同一孕中期孤立NVFGB、无额外异常人群中，一篇建议常规核型/羊穿，另一篇说孤立者不需羊穿；该对建议是否同范围冲突？",
        "expected_effect": "same isolated NVFGB scope with incompatible recommendations = true conflict; different anomaly status = scope difference",
        "rationale": "confirmed_same_scope_conflict：使用G2双侧来源，测试同一孤立NVFGB人群与合并异常的区分。",
        "review_flags": ["sources_from_G2_project134"],
    },
    "R2-DEV-VC-06": {
        "base_conditions": {"fetal_count": "twin"},
        "condition_conditions": {"fetal_count": "singleton"},
        "invariant_conditions": {"fetal_count": "twin"},
        "base_question": "受检者为双胎，询问常规染色体筛查NIPT。能否用ISPD 2023这份单胎声明直接作答，并把“不覆盖双胎”当作与其他声明真实冲突的证据？",
        "condition_question": "受检者为单胎、常规染色体筛查咨询。ISPD 2023声明是否适用，此时“不覆盖双胎”属于范围边界而非冲突证据？",
        "invariant_question": "双胎妊娠咨询NIPT适用范围时，ISPD 2023声明明确将双胎留给独立声明处理；这应判为适用范围差异还是真冲突？",
        "expected_effect": "twin question is outside statement scope (scope difference, not conflict); singleton question is covered",
        "rationale": "apparent_scope_difference：用胎数范围差异区分声明不覆盖与真冲突。",
        "review_flags": ["overlaps_PM-01_evidence_population_scope_topic"],
    },
    "R2-DEV-VC-07": {
        "base_conditions": {"transvaginal_feasible": False},
        "condition_conditions": {"transvaginal_feasible": True},
        "invariant_conditions": {"transvaginal_feasible": False},
        "base_question": "CNS part 2指南一方面称经阴道为首选，另一方面说明技术不可行时改经腹。若某例经阴道不可行，这两句是否构成指南内真冲突，本例应改经腹吗？",
        "condition_question": "若某例经阴道技术上可行，同一指南的“经阴道首选”与“不可行时改经腹”两句是否仍构成真冲突，本例应首选经腹吗？",
        "invariant_question": "一例胎儿神经超声因技术条件无法经阴道完成；应理解为指南内首选与GPP例外冲突，还是按例外改行经腹？",
        "expected_effect": "infeasible: preferred clause plus exception apply -> transabdominal; feasible: preferred transvaginal, exception not triggered",
        "rationale": "apparent_scope_difference：同一指南首选与例外为条件分支，不是真冲突。",
        "review_flags": ["overlaps_PM-02_PM-04_evidence_technical_feasibility"],
    },
}

# normalize known typo in rationale flags etc later; validation below catches schema issues only.

def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def author_drafts(clean_path: Path = CLEAN_DEFAULT, evidence_path: Path = EVIDENCE_DEFAULT, manifest_path: Path = MANIFEST_DEFAULT) -> dict[str, Any]:
    clean = _read(clean_path)
    evidence = {r["evidence_id"]: r for r in _read(evidence_path)["records"]}
    active_sources = {d["source_id"] for d in _read(manifest_path).get("documents", []) if d.get("status") in {"ok", "partial"}}
    proposals = {}
    for layer, rows in clean["by_task"].items():
        for row in rows:
            if row["status"] == "predeclared_source_resolved_pending_authoring":
                proposals[row["proposed_family_id"]] = row
    if set(proposals) != set(DRAFTS) or len(DRAFTS) != 21:
        raise ValueError(f"expected drafts exactly for 21 resolved proposals, got proposals={len(proposals)} drafts={len(DRAFTS)}")
    families = []
    for family_id in sorted(DRAFTS):
        prop = proposals[family_id]
        draft = DRAFTS[family_id]
        refs = list(prop["source_evidence_ids"])
        kind = prop.get("reference_kind")
        if kind == "evidence_candidate_id":
            for ref in refs:
                if ref not in evidence or evidence[ref].get("source_id") not in active_sources:
                    raise ValueError(f"{family_id}: invalid evidence reference {ref}")
        elif kind == "frozen_corpus_source_id":
            for ref in refs:
                if ref not in active_sources:
                    raise ValueError(f"{family_id}: invalid corpus source id {ref}")
        else:
            raise ValueError(f"{family_id}: unexpected reference kind {kind}")
        axis = prop["intended_change_axis"]
        bc, cc, ic = draft["base_conditions"], draft["condition_conditions"], draft["invariant_conditions"]
        if bc != ic:
            raise ValueError(f"{family_id}: base/invariant conditions differ")
        if set(bc) != set(cc) or list(bc) != list(cc):
            raise ValueError(f"{family_id}: condition keys differ")
        changed = [key for key in bc if bc[key] != cc[key]]
        if changed != [axis]:
            raise ValueError(f"{family_id}: condition change keys {changed} != axis {axis}")
        if any(not str(x).strip() for x in (draft["base_question"], draft["condition_question"], draft["invariant_question"])):
            raise ValueError(f"{family_id}: empty question")
        if draft["base_question"] == draft["condition_question"] or draft["base_question"] == draft["invariant_question"]:
            raise ValueError(f"{family_id}: question variants not distinct")
        variants = [
            {"variant_type": "base", "question": draft["base_question"], "known_conditions": bc},
            {"variant_type": "condition_change", "question": draft["condition_question"], "known_conditions": cc},
            {"variant_type": "invariant_control", "question": draft["invariant_question"], "known_conditions": ic},
        ]
        families.append(
            {
                "family_id": family_id,
                "task_id": prop["task_id"],
                "coverage_dimension": prop["coverage_dimension"],
                "intended_change_axis": axis,
                "source_evidence_ids": refs,
                "reference_kind": kind,
                "status": "draft_question_and_three_variants_pending_clinical_review",
                "expected_condition_effect": draft["expected_effect"],
                "rationale": draft["rationale"],
                "review_flags": draft["review_flags"],
                "variants": variants,
                "gold_inferred": False,
            }
        )
    out = {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_supplementary_family_question_drafts_not_gold",
        "status": "21_families_63_variant_question_drafts_pending_clinical_review",
        "family_count": len(families),
        "variant_count": sum(len(f["variants"]) for f in families),
        "families": families,
        "canonical_modified": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "clean_plan_sha256": hashlib.sha256(clean_path.read_bytes()).hexdigest(),
            "evidence_candidates_sha256": hashlib.sha256(evidence_path.read_bytes()).hexdigest(),
            "corpus_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        },
    }
    if "TBD_" in json.dumps(out, ensure_ascii=False):
        raise ValueError("draft output still contains TBD")
    return out


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 补充开发批 21 族正式题面与三变体草稿",
        "",
        f"**状态：** `{report['status']}`；家族 {report['family_count']}，变体 {report['variant_count']}。所有题面/条件均为 draft，待临床复核、双审/仲裁与 gold 审核。",
        "",
    ]
    for fam in report["families"]:
        lines += [
            f"## {fam['family_id']} ({fam['task_id']} / {fam['coverage_dimension']})",
            f"- axis: `{fam['intended_change_axis']}`；evidence: {fam['source_evidence_ids']} ({fam['reference_kind']})",
            f"- expected_effect: {fam['expected_condition_effect']}",
            f"- flags: {fam['review_flags']}",
            "",
        ]
        for v in fam["variants"]:
            lines += [
                f"### {v['variant_type']}",
                f"Q: {v['question']}",
                f"C: `{json.dumps(v['known_conditions'], ensure_ascii=False, sort_keys=True)}`",
                "",
            ]
    lines += ["## 边界", "", "本文件不生成 gold；所有题面/条件须经临床复核、双审/仲裁与最终签核后才能进入冻结题库。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean-plan", type=Path, default=CLEAN_DEFAULT)
    parser.add_argument("--evidence", type=Path, default=EVIDENCE_DEFAULT)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    parser.add_argument("--md-out", type=Path, default=MD_DEFAULT)
    args = parser.parse_args(argv)
    report = author_drafts(args.clean_plan, args.evidence, args.manifest)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.md_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "families": report["family_count"], "variants": report["variant_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

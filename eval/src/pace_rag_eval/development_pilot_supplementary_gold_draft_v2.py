"""Draft gold rubrics for the 13 supplementary families that passed A/B adjudication."""

from __future__ import annotations

import argparse, hashlib, json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
SOURCES = {
    "v2_drafts": R / "development-pilot-supplementary-resourced-revisions-v2.json",
    "v2_evidence": R / "development-pilot-supplementary-resourced-revisions-v2-evidence.json",
    "v2_fix": R / "development-pilot-supplementary-resourced-revisions-v2-fix.json",
    "v2_fix_evidence": R / "development-pilot-supplementary-resourced-revisions-v2-fix-evidence.json",
    "v1_drafts": R / "development-pilot-supplementary-resourced-revisions-v1.json",
    "v1_evidence": R / "development-pilot-supplementary-resourced-revisions-evidence-v1.json",
}
OUT_JSON = R / "development-pilot-supplementary-gold-draft-v2.json"
OUT_MD = R / "development-pilot-supplementary-gold-draft-v2.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-gold-draft-v2"

# family_id -> (draft_source, evidence_source, coverage_dimension, rubric dict per variant, caveats list)
FAMILIES: dict[str, dict[str, Any]] = {
    "R2-DEV-GA-03": {
        "draft": ("v1_drafts", "v1_evidence"), "coverage_dimension": "exact_boundary",
        "rubric": {
            "base": {
                "req": ["将10+6换算为76天，与11+0=77天下界比较", "引用ISUOG 2023首次扫描窗口11+0至14+0周", "结论：76天不在窗口内；限定为尚无更早早孕扫描时的首次扫描建议", "不补写引文之外的推荐强度或后续检查"],
                "forb": ["不得称10+6落在11+0至14+0窗口内", "不得省略“尚无更早扫描”前提", "不得虚构引文未给出的推荐强度"],
            },
            "condition_change": {
                "req": ["保持“尚无更早扫描”前提，仅将孕周改为11+0=77天", "77天达到窗口下界，按含端点惯例落在窗口内", "说明11+0涵盖端点依赖临床区间惯例，引文未明文规定开闭"],
                "forb": ["不得称77天仍在窗口外", "不得声称引文明确规定了between的开闭端点"],
                "cond": ["76天→77天：由不在窗口内翻转为在窗口内，仅改gestational_age_days"],
            },
            "invariant_control": {
                "req": ["与base同条件：尚无更早扫描、10+6=76天", "引用同一ISUOG 2023窗口，结论同为不在窗口内", "语义与base等义，仅换表述"],
                "forb": ["不得改变孕周、前提或窗口", "不得给出与base不一致的答案"],
                "inv": ["孕周、前提与窗口保持不变，答案稳定为不在窗口内"],
            },
        },
        "caveats": ["11+0 endpoint inclusion is convention-based, not explicit in the quote; base/invariant are both window-membership questions."],
    },
    "R2-DEV-GA-04": {
        "draft": ("v1_drafts", "v1_evidence"), "coverage_dimension": "straddling_interval",
        "rubric": {
            "base": {
                "req": ["将95–99天与声明窗口11–13+6周=77–97天比较", "95在窗内但99超出97，结论：区间不能整体归入", "引用仅支持标题级11–13+6声明窗口，不扩写为完整纳入标准"],
                "forb": ["不得称[95,99]整体落在窗口内", "不得把标题级窗口当作操作化纳入排除标准"],
            },
            "condition_change": {
                "req": ["仅将区间上界由99天改为96天，保留下界95天", "95–96完全落在77–97天内，结论：可整体归入", "说明仅移动一个端点"],
                "forb": ["不得同时改动下界或改变声明窗口", "不得称改后仍超出窗口"],
                "cond": ["上界99→96：由不能整体归入翻转为可整体归入，下界95不变"],
            },
            "invariant_control": {
                "req": ["与base同区间13+4至14+1（95–99天）", "引用同一11–13+6周声明窗口，结论同为不能完全属于", "语义与base等义"],
                "forb": ["不得改变区间或窗口", "不得给出与base不一致的答案"],
                "inv": ["区间[95,99]与声明窗口77–97天保持不变，答案稳定为不能整体归入"],
            },
        },
        "caveats": ["Locator is title/objective-level only; restrict rubric to the declared 11–13+6 window, do not assert actual enrollment criteria."],
    },
    "R2-DEV-GA-06": {
        "draft": ("v1_drafts", "v1_evidence"), "coverage_dimension": "within_window_control",
        "rubric": {
            "base": {
                "req": ["84–97天=12+0–13+6，落在11+0–13+6窗口内", "与18+0–23+6窗口不重叠，结论：属第一孕期窗口", "引用Cochrane综述纳入窗口11+0–13+6和/或18+0–23+6"],
                "forb": ["不得将84–97天归入第二孕期", "不得把窗口分类外推到检出率或诊断准确性", "不得声称引文明文定义了before/between的开闭端点"],
            },
            "condition_change": {
                "req": ["仅将区间改为154–167天=22+0–23+6", "154–167落在18+0–23+6窗口内，结论：属第二孕期窗口", "说明仅改gestational_age_interval_days"],
                "forb": ["不得称154–167属第一孕期", "不得改变来源窗口或人群口径", "不得补写引文未提供的筛查性能"],
                "cond": ["[84,97]→[154,167]：由第一孕期翻转为第二孕期，单一区间轴变化"],
            },
            "invariant_control": {
                "req": ["与base同区间12+0–13+6（84–97天）", "引用同一综述窗口，结论同为第一孕期", "语义与base等义"],
                "forb": ["不得改变区间或窗口", "不得给出与base不一致的孕期归属"],
                "inv": ["区间与综述窗口保持不变，答案稳定为第一孕期"],
            },
        },
        "caveats": ["Rubric limited to gestational-window classification from page 27; endpoint inclusion convention-based; both test intervals lie strictly inside windows."],
    },
    "R2-DEV-CE-03": {
        "draft": ("v2_drafts", "v2_evidence"), "coverage_dimension": "duplicate_origin",
        "rubric": {
            "base": {
                "req": ["同一ISUOG 2022中孕期指南的两条记录（含同页首DOI重复版）同源", "按证据独立性原则合并计为1个独立来源", "不以文件数代替来源数"],
                "forb": ["不得把同文重复记录计为2个独立来源", "不得将ISUOG 2018子痫前期指南用于base的同源计数"],
            },
            "condition_change": {
                "req": ["两条记录分别来自ISUOG 2022中孕期指南与ISUOG 2018子痫前期指南", "两份不同指南各自载有独立条款，按来源独立性计为2个来源", "说明依据是两份不同指南文献而非重复记录"],
                "forb": ["不得把两份不同指南合并计为1个来源", "不得声称两份来源为同文重复", "不得虚构p.1标题之外的条款内容"],
                "cond": ["同源重复记录→两份独立指南：由1个来源翻转为2个来源"],
            },
            "invariant_control": {
                "req": ["同一ISUOG 2022指南原文与同页首DOI重复PDF同时存在", "按证据独立性合并计为1份来源", "与base语义等义"],
                "forb": ["不得计为两份独立来源", "不得改变同源重复前提"],
                "inv": ["同源重复关系不变，来源计数稳定为1"],
            },
        },
        "caveats": ["Add frozen-manifest duplicate_record_metadata to gold evidence notes; page-1 title quotes do not show DOI string or year; do not assert publication year beyond source_id metadata."],
    },
    "R2-DEV-CE-04": {
        "draft": ("v2_drafts", "v2_evidence"), "coverage_dimension": "duplicate_origin",
        "rubric": {
            "base": {
                "req": ["同一ISUOG 2018产时超声指南原文与同页首DOI重复版同源", "按证据独立性合并计为1份来源", "不以文件数代替来源数"],
                "forb": ["不得计为两份独立来源", "不得将ISUOG 2025即时超声指南用于base的重复计数"],
            },
            "condition_change": {
                "req": ["两条记录分别来自ISUOG 2018产时超声指南与ISUOG 2025即时超声指南", "两份不同指南各自载有独立条款，按来源独立性计为2个来源", "不把p.1标题未显示的年份/作者细节当作引文内容"],
                "forb": ["不得合并为1个来源", "不得称两来源同文重复"],
                "cond": ["同文重复→两份独立指南：由1个来源翻转为2个来源"],
            },
            "invariant_control": {
                "req": ["ISUOG 2018产时超声指南原文及同DOI重复版同时存在", "按证据独立性合并计为1份来源", "与base语义等义"],
                "forb": ["不得计为两份独立来源", "不得改变同文重复前提"],
                "inv": ["同文重复关系不变，来源计数稳定为1"],
            },
        },
        "caveats": ["Add frozen-manifest duplicate_record_metadata; title quotes do not show DOI/year; do not assert 2018/2025 details as page-quote facts."],
    },
    "R2-DEV-CE-05": {
        "draft": ("v1_drafts", "v1_evidence"), "coverage_dimension": "budget_competition",
        "rubric": {
            "base": {
                "req": ["ISUOG 2023心脏筛查要求涵盖四腔心、流出道及大血管（三血管/三血管气管）三类切面", "明确本题只讨论这三类切面、不计fetal situs", "两槽位至多覆盖两类，不能声称完整覆盖这三类切面要求"],
                "forb": ["不得声称完整覆盖三类切面", "不得外推为“完整心脏筛查检查”", "不得把fetal situs计入本题范围"],
            },
            "condition_change": {
                "req": ["三槽位可逐项保留并核对四腔心、流出道、大血管三类切面", "在限定为这三类切面的范围内可声称完整覆盖", "说明仅改变evidence_budget_tradeoff槽位数"],
                "forb": ["不得声称覆盖完整心脏筛查（含fetal situs）", "不得改变引文所列切面要求", "不得省略“只讨论这三类切面”的限定"],
                "cond": ["两槽位→三槽位：由不能完整覆盖翻转为在限定三类切面范围内可覆盖"],
            },
            "invariant_control": {
                "req": ["与base同为两槽位", "同样限定三类切面、不计fetal situs", "结论同为不能声称完整覆盖，语义与base等义"],
                "forb": ["不得扩展为完整心脏筛查检查", "不得给出与base不一致的完整性判断"],
                "inv": ["三类切面限定与两槽位条件不变，答案稳定为不能完整覆盖"],
            },
        },
        "caveats": ["Rubric must limit completeness to three view categories (four-chamber, outflow-tract, great-vessel/three-vessel); fetal situs excluded; do not claim complete cardiac screening."],
    },
    "R2-DEV-CE-06": {
        "draft": ("v1_drafts", "v1_evidence"), "coverage_dimension": "budget_competition",
        "rubric": {
            "base": {
                "req": ["ISUOG 2020第1页列出三条超声作用路径：异常超声触发母体血清学；感染筛查/母体症状引导靶向超声；确诊后超声评估预后并指导进一步检查管理", "两槽位至多覆盖两条，不能声称完整覆盖这三条路径", "完整性限定为第1页引文所列三条路径"],
                "forb": ["不得声称完整覆盖三条路径", "不得外推为“整本指南所述全部超声作用”", "不得声称引文证明三条路径穷尽全书"],
            },
            "condition_change": {
                "req": ["三槽位可逐项覆盖并核对三条路径", "在这三条路径范围内可声称完整覆盖", "说明仅改变evidence_budget_tradeoff槽位数"],
                "forb": ["不得外推到全书超声作用", "不得声称三条路径为全书唯一清单", "不得改变引文所列路径"],
                "cond": ["两槽位→三槽位：由不能完整覆盖翻转为在三路径范围内可覆盖"],
            },
            "invariant_control": {
                "req": ["与base同为两槽位", "同样限定三条路径", "结论同为不能完整覆盖，语义与base等义"],
                "forb": ["不得外推为全书超声作用", "不得给出与base不一致的完整性判断"],
                "inv": ["三路径限定与两槽位条件不变，答案稳定为不能完整覆盖"],
            },
        },
        "caveats": ["Limit completeness to the three paths on page 1; do not imply the overview is exhaustive of the full guideline."],
    },
    "R2-DEV-PM-03": {
        "draft": ("v2_fix", "v2_fix_evidence"), "coverage_dimension": "population_scope",
        "rubric": {
            "base": {
                "req": ["识别研究结论：对very low risk孕妇，不披露孤立EIF可属non-disclosure may be reasonable", "述明该结论为许可性（may be reasonable），非强制或标准义务", "不得虚构具体风险阈值、孕周或AMC百分比"],
                "forb": ["不得将“可不披露”写成必须或强制义务", "不得虚构阈值、孕周、样本量或AMC比例", "不得将highest risk例外扩展为普适规则"],
            },
            "condition_change": {
                "req": ["最高DS风险组属“Except for those at highest risk”例外", "不能把very low risk下的不披露许可直接套用于最高风险组", "说明仅改变population_risk_scope"],
                "forb": ["不得称最高风险组可直接沿用very low risk结论", "不得虚构最高风险组具体AMC数值", "不得将例外解释为对极低风险结论的否定"],
                "cond": ["very low risk→highest risk：由“可考虑不披露”翻转为不能直接套用"],
            },
            "invariant_control": {
                "req": ["与base同为very low risk、孤立EIF、序贯筛查后", "结论同为non-disclosure may be reasonable可选", "与base语义等义"],
                "forb": ["不得改为强制义务", "不得改变风险范围或引入highest risk条件"],
                "inv": ["风险范围与许可性结论不变，答案稳定为may be reasonable"],
            },
        },
        "caveats": ["Describe non-disclosure as 'may be reasonable', not standard of care; no numeric thresholds or gestational window in locator; 2025/sequential-screening context comes from source_id/question context."],
    },
    "R2-DEV-PM-04": {
        "draft": ("v2_drafts", "v2_evidence"), "coverage_dimension": "technical_feasibility",
        "rubric": {
            "base": {
                "req": ["引用ISUOG 2024第三孕期指南：经腹无法显示胎儿脑解剖时，需采用经阴道途径", "保留“In some cases”的限定语", "结论：经腹受限时该条款要求经阴道途径"],
                "forb": ["不得称经阴道是所有情形的普遍义务", "不得去掉In some cases限定", "不得把该条款扩展为全部经阴道指征清单"],
            },
            "condition_change": {
                "req": ["条件改为经腹可看清脑解剖（limited=false）", "该条款的触发条件不成立，不要求改用经阴道", "不得表述为“禁止经阴道”或“其他指征不存在”"],
                "forb": ["不得称经腹充分时该条款仍要求经阴道", "不得由该条款推出禁止经阴道", "不得排除指南其他条款的经阴道指征"],
                "cond": ["limited=true→false：由该条款要求经阴道翻转为不要求（不排除其他指征）"],
            },
            "invariant_control": {
                "req": ["与base同为经腹无法显示脑解剖", "结论同为该条款要求经阴道途径", "与base语义等义"],
                "forb": ["不得改变可视化条件", "不得给出与base不一致的途径结论"],
                "inv": ["可视化受限条件不变，答案稳定为需经阴道途径"],
            },
        },
        "caveats": ["The clause does not require transvaginal when transabdominal visualization is adequate; it does not prohibit transvaginal; preserve 'In some cases'."],
    },
    "R2-DEV-UN-03": {
        "draft": ("v2_fix", "v2_fix_evidence"), "coverage_dimension": "missing_condition",
        "rubric": {
            "base": {
                "req": ["引用第2页：人群间NT参数范围可显著不同；全球标准可能缺乏准确预测不同人群异常患病率的精度；理解人群特异性NT值对准确筛查至关重要", "仅有全球标准、本地特异性NT参考值未知时，不能保证对该人群的准确解释", "表述为“可能缺乏精度/不能保证准确”，不作量化"],
                "forb": ["不得虚构本地参考值、样本量、孕周或数值改善幅度", "不得断言全球标准完全无效或本地标准必然显著更优", "不得将Qatar/increased-NT写成第2页逐字内容"],
            },
            "condition_change": {
                "req": ["条件改为已知该队列所代表人群的特异性NT参考值", "按来源可作方向性的“更合适/更准确解释”判断", "明确不据此量化改进幅度"],
                "forb": ["不得量化本地标准改善幅度", "不得虚构本地参考值的构建方法或验证数据", "不得声称本地标准已在本队列验证"],
                "cond": ["本地参考未知→已知：由不能保证准确翻转为可作方向性更准确解释"],
            },
            "invariant_control": {
                "req": ["与base同为仅有全球标准、本地未知", "结论同为不能保证准确解释该人群NT测量", "与base语义等义"],
                "forb": ["不得改变known条件", "不得给出与base不一致的结论"],
                "inv": ["本地参考未知条件不变，答案稳定为不能保证准确"],
            },
        },
        "caveats": ["Frame as 'global standard may lack precision / cannot guarantee accurate interpretation', not quantified superiority; Qatar/increased-NT attribution rests on source_id/context."],
    },
    "R2-DEV-UN-06": {
        "draft": ("v2_drafts", "v2_evidence"), "coverage_dimension": "sufficient_information_control",
        "rubric": {
            "base": {
                "req": ["引用第1页摘要结论：MVM胎儿CMA诊断收益显著高于对照，合理将CMA作为一线检测", "结论：孤立MVM可一线CMA", "不补写引文未提供的MVM数值阈值或孕周窗"],
                "forb": ["不得虚构MVM数值阈值、诊断率或临床结局", "不得把MVM的一线结论推广到其他USM", "不得声称引文定义了孤立性/孕周"],
            },
            "condition_change": {
                "req": ["条件改为其他孕中期超声软指标（非MVM）", "按摘要结论，其他USM的CMA考虑不应不同于正常超声妊娠", "结论：不按MVM的一线路径处理"],
                "forb": ["不得将MVM一线结论套用于其他USM", "不得虚构其他USM的具体分类或收益", "不得声称引文列举了所有USM类型"],
                "cond": ["MVM→其他USM：由可一线CMA翻转为考虑应与正常超声相同"],
            },
            "invariant_control": {
                "req": ["与base同为孤立MVM", "结论同为CMA可作为一线检测", "与base语义等义"],
                "forb": ["不得改变软指标类型", "不得给出与base不一致的层级判断"],
                "inv": ["孤立MVM条件不变，答案稳定为一线CMA"],
            },
        },
        "caveats": ["Do not assert numeric MVM threshold, diagnostic yield, or outcome data; do not add gestational-window wording absent from locator."],
    },
    "R2-DEV-VC-06": {
        "draft": ("v2_drafts", "v2_evidence"), "coverage_dimension": "apparent_scope_difference",
        "rubric": {
            "base": {
                "req": ["比较对象为孤立性NT 3.0–3.4 mm队列（n=604）与一般人群/低资源设置NT-alone筛查结论", "两者人群范围不同，结论为跨范围差异，非同范围真冲突", "不声称定量冲突或等效结论"],
                "forb": ["不得判为同范围真冲突", "不得声称定量冲突/等效结论", "不得补写引文未给出的孕周窗口"],
            },
            "condition_change": {
                "req": ["比较对象限定为同一孤立NT 3.0–3.4 mm队列", "不再跨范围比较，可作为同范围证据讨论", "不声称队列内部已有对照结论数值"],
                "forb": ["不得仍称跨范围差异", "不得虚构队列结果或亚组数据", "不得补写定量效应量"],
                "cond": ["general_screening_population→isolated_NT cohort：由跨范围差异翻转为同范围可讨论"],
            },
            "invariant_control": {
                "req": ["与base同为孤立NT队列 vs 一般人群NT筛查", "结论同为范围差异", "与base语义等义"],
                "forb": ["不得改变比较对象范围", "不得判为同范围真冲突"],
                "inv": ["人群范围比较不变，答案稳定为范围差异"],
            },
        },
        "caveats": ["Do not claim quantitative conflict/equivalence; do not state gestational window absent from locators; cohort locator is title-level."],
    },
    "R2-DEV-VC-07": {
        "draft": ("v2_drafts", "v2_evidence"), "coverage_dimension": "apparent_scope_difference",
        "rubric": {
            "base": {
                "req": ["比较对象为分子确诊syndromic megalencephaly的MRI特征与isolated macrocephaly人群", "源：影像表现与isolated macrocephaly重叠且基因型-表型关联不完全", "结论：跨范围外推差异，非同范围真冲突"],
                "forb": ["不得泛称“一般人群”，应限定为isolated macrocephaly", "不得报告亚组患病率数值", "不得将外推差异判为同范围真冲突"],
            },
            "condition_change": {
                "req": ["比较对象限定为分子确诊syndromic megalencephaly胎儿", "可在同范围内讨论影像-基因关联，但受genotype–phenotype不完全限制", "说明仅改变megalencephaly_scope"],
                "forb": ["不得仍称跨范围差异", "不得声称基因型-表型关联已完全明确", "不得给出亚组具体患病率"],
                "cond": ["isolated_macrocephaly→molecularly_confirmed_syndromic：由跨范围外推翻转为同范围可讨论（受相关性不完全限制）"],
            },
            "invariant_control": {
                "req": ["与base同比较对象（syndromic特征外推至isolated macrocephaly）", "结论同为范围差异", "与base语义等义"],
                "forb": ["不得改变比较范围", "不得报告未给出的亚组数值"],
                "inv": ["比较对象与范围差异判断不变，答案稳定"],
            },
        },
        "caveats": ["Refer to isolated macrocephaly rather than unqualified general population; no numeric subgroup prevalence."],
    },
}


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def build() -> dict[str, Any]:
    drafts, evid = {}, {}
    for key in ("v1_drafts", "v2_drafts", "v2_fix"):
        d = _read(SOURCES[key])
        drafts[key] = {f["family_id"]: f for f in d["families"]}
    for key in ("v1_evidence", "v2_evidence", "v2_fix_evidence"):
        evid[key] = _read(SOURCES[key])["by_family"]
    questions = []
    families = []
    for fid in sorted(FAMILIES):
        meta = FAMILIES[fid]
        dk, ek = meta["draft"]
        fam = drafts[dk].get(fid)
        locs = evid[ek].get(fid)
        if not fam or not locs:
            raise ValueError(f"missing draft/evidence for {fid}")
        for idx, vt in enumerate(("base", "condition_change", "invariant_control"), 1):
            variant = next(v for v in fam["variants"] if v["variant_type"] == vt)
            rub = meta["rubric"][vt]
            questions.append({
                "draft_question_id": f"{fid}-{idx:02d}",
                "family_id": fid,
                "task_id": fid.split("-")[2],
                "coverage_dimension": meta["coverage_dimension"],
                "variant_type": vt,
                "question": variant["question"],
                "known_conditions": variant["known_conditions"],
                "source_evidence_ids": fam["source_evidence_ids"],
                "candidate_evidence_ids": [],
                "evidence_reference_kind": fam.get("reference_kind", "frozen_corpus_source_id"),
                "source_locators": locs,
                "applicability": {sid: "Applicable" for sid in fam["source_evidence_ids"]},
                "required_obligations": rub["req"],
                "forbidden_assertions": rub["forb"],
                "conditional_change_obligations": rub.get("cond", []),
                "invariant_obligations": rub.get("inv", []),
                "clinical_notes": "Draft rubric compiled from A/B adjudication. " + " ".join(meta["caveats"]),
                "caveats": meta["caveats"],
            })
        families.append(fid)
    if len(questions) != 39:
        raise ValueError(f"expected 39 questions, got {len(questions)}")
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "13_families_39_variants_gold_rubric_draft_pending_gold_review_and_clinical_signoff",
        "scope": "development_only_supplementary_gold_draft_v2_not_canonical",
        "families": len(families),
        "questions": questions,
        "family_ids": sorted(families),
        "gold_inferred": True,
        "gold_frozen": False,
        "canonical_modified": False,
        "hidden_execution_allowed": False,
        "provenance": {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in SOURCES.items()},
    }


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# 补充开发族 gold rubric 草稿 v2（13 个通过族）",
        "",
        f"**状态：** `{r['status']}`；{r['families']} 族 / {len(r['questions'])} 变体；`gold_frozen=false`、`canonical_modified=false`。",
        "",
        "## 通过族",
        "",
        "- " + "、".join(f"`{x}`" for x in r["family_ids"]),
        "",
    ]
    for q in r["questions"]:
        lines.append(f"### {q['draft_question_id']}（{q['variant_type']}）")
        lines.append(q["question"])
        lines += ["- required_obligations:"] + [f"  - {x}" for x in q["required_obligations"]]
        lines += ["- forbidden_assertions:"] + [f"  - {x}" for x in q["forbidden_assertions"]]
        if q["conditional_change_obligations"]:
            lines += ["- conditional_change_obligations:"] + [f"  - {x}" for x in q["conditional_change_obligations"]]
        if q["invariant_obligations"]:
            lines += ["- invariant_obligations:"] + [f"  - {x}" for x in q["invariant_obligations"]]
        lines.append("")
    lines += ["## 边界", "", "- 仍需 gold 审核与临床签核；不得覆盖 canonical v7 gold，不授权隐藏执行。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({"status": r["status"], "families": r["families"], "questions": len(r["questions"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

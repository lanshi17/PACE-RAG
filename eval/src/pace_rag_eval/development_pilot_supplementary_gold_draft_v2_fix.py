"""Fix the 10 gold-review-flagged items from the 13-family gold draft (project 161)."""

from __future__ import annotations

import argparse, hashlib, json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
DRAFT = R / "development-pilot-supplementary-gold-draft-v2.json"
OUT_JSON = R / "development-pilot-supplementary-gold-draft-v2-fix.json"
OUT_MD = R / "development-pilot-supplementary-gold-draft-v2-fix.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-gold-draft-v2-fix"

DUPLICATE_META = {
    "R2-DEV-CE-03": {
        "source_id": "ISUOG-midtrimester-2022",
        "page": None,
        "locator_type": "duplicate_record_metadata",
        "quote": "duplicate record: ISUOG_2022_routine-mid-trimester-scan.pdf duplicate_of ISUOG-Practice-Guidelines-routine-mid-trimester-fetal-ultrasound.pdf reason=same-page1-doi DOI=10.1002/uog.24888",
    },
    "R2-DEV-CE-04": {
        "source_id": "ISUOG_2018_intrapartum-ultrasound",
        "page": None,
        "locator_type": "duplicate_record_metadata",
        "quote": "duplicate record: ISUOG-Practice-Guidelines-intrapartum-ultrasound.pdf duplicate_of ISUOG_2018_intrapartum-ultrasound.pdf reason=same-page1-doi DOI=10.1002/uog.19072",
    },
}
VC07_ADDED_SENTENCE = "This review summarizes the current literature on fetal magnetic resonance imaging (MRI) findings in molecularly confirmed syndromic megalencephaly and discusses their relationship with the underlying genetic pathways."

PATCHES: dict[tuple[str, str], dict[str, Any]] = {
    ("R2-DEV-CE-03", "base"): {
        "req": ["同一ISUOG 2022中孕期指南的原文与同页首DOI重复版（manifest记录：same-page1-doi，DOI 10.1002/uog.24888）同源", "按证据独立性原则合并计为1个独立来源", "不以文件数代替来源数"],
        "forb": ["不得把同文重复记录计为2个独立来源", "不得将ISUOG 2018子痫前期指南用于base的同源计数"],
        "caveats": ["duplicate_record_metadata is supplied from the frozen manifest; page-1 title quote alone does not show the DOI."],
    },
    ("R2-DEV-CE-03", "condition_change"): {
        "req": ["两条记录分别来自ISUOG 2022中孕期超声指南与ISUOG子痫前期筛查指南（两份不同指南）", "按来源独立性计为2个来源", "依据是两份不同指南文献，而不是年份或条款正文"],
        "forb": ["不得把两份不同指南合并计为1个来源", "不得声称两份来源为同文重复", "不得引用p.1标题引文未显示的发表年份（如2018）作为来源事实"],
        "cond": ["同源重复记录→两份不同独立指南：由1个来源翻转为2个来源"],
        "caveats": ["page-1 title quotes do not display publication year or clause text; rubric must not assert '2018' or 'independent clauses' from the quote."],
    },
    ("R2-DEV-CE-03", "invariant_control"): {
        "req": ["同一ISUOG 2022指南原文与同页首DOI重复PDF同时存在（manifest记录：same-page1-doi，DOI 10.1002/uog.24888）", "按证据独立性合并计为1份来源", "与base语义等义"],
        "forb": ["不得计为两份独立来源", "不得改变同源重复前提"],
        "inv": ["同源重复关系不变，来源计数稳定为1"],
        "caveats": ["duplicate_record_metadata is supplied from the frozen manifest; page-1 title quote alone does not show the DOI."],
    },
    ("R2-DEV-CE-04", "base"): {
        "req": ["同一ISUOG 2018产时超声指南原文与同页首DOI重复版（manifest记录：same-page1-doi，DOI 10.1002/uog.19072）同源", "按证据独立性合并计为1份来源", "不以文件数代替来源数"],
        "forb": ["不得计为两份独立来源", "不得将ISUOG 2025即时超声指南用于base的重复计数"],
        "caveats": ["duplicate_record_metadata is supplied from the frozen manifest; page-1 title quote alone does not show the DOI/year."],
    },
    ("R2-DEV-CE-04", "invariant_control"): {
        "req": ["ISUOG 2018产时超声指南原文及同DOI重复版同时存在（manifest记录：same-page1-doi，DOI 10.1002/uog.19072）", "按证据独立性合并计为1份来源", "与base语义等义"],
        "forb": ["不得计为两份独立来源", "不得改变同文重复前提"],
        "inv": ["同文重复关系不变，来源计数稳定为1"],
        "caveats": ["duplicate_record_metadata is supplied from the frozen manifest; page-1 title quote alone does not show the DOI/year."],
    },
    ("R2-DEV-GA-06", "base"): {
        "req": ["84–97天=12+0–13+6，落在11+0–13+6窗口内（按声明窗口端点包含惯例）", "与18+0–23+6窗口不重叠，常规归为第一孕期窗口", "引用Cochrane综述纳入窗口11+0–13+6和/或18+0–23+6，并注明第一/第二孕期为临床常规映射而非引文明确定义"],
        "forb": ["不得将84–97天归入第二孕期", "不得把窗口分类外推到检出率或诊断准确性", "不得声称引文明文定义了before/between的开闭端点"],
        "caveats": ["97 days (13+6) is the declared upper endpoint; string 'strictly inside' is inaccurate. State 'within declared window under endpoint inclusion convention'. First/second trimester labels are clinical convention, not defined in the quote."],
    },
    ("R2-DEV-GA-06", "condition_change"): {
        "req": ["仅将区间改为154–167天=22+0–23+6", "154–167落在18+0–23+6窗口内（按声明窗口端点包含惯例，167天为23+6上端点），常规归为第二孕期窗口", "明确第一/第二孕期为临床常规映射，引文未直接定义该术语"],
        "forb": ["不得称154–167属第一孕期", "不得改变来源窗口或人群口径", "不得补写引文未提供的筛查性能"],
        "cond": ["[84,97]→[154,167]：由第一孕期翻转为第二孕期，单一区间轴变化"],
        "caveats": ["167 days (23+6) is the declared upper endpoint; string 'strictly inside' is inaccurate. Endpoint inclusion convention does not change the window attribution here. First/second trimester labels are clinical convention."],
    },
    ("R2-DEV-VC-06", "invariant_control"): {
        "req": ["本题为不变控制：与base同条件、同比较对象（孤立NT 3.0–3.4 mm队列 vs 一般人群/低资源NT-alone筛查）", "结论同为范围差异，非同范围真冲突", "不依赖未提供的base题目文本即可自洽作答；本题与base使用同一组冻结来源"],
        "forb": ["不得改变比较对象范围", "不得判为同范围真冲突", "不得虚构未给出的定量效应量"],
        "inv": ["人群范围比较不变，答案稳定为范围差异"],
        "caveats": ["Obligations made self-contained: no reference to unseen base question text; same source locators as base are supplied."],
    },
    ("R2-DEV-VC-07", "base"): {
        "req": ["比较对象为分子确诊syndromic megalencephaly（molecularly confirmed syndromic megalencephaly）的胎儿MRI特征与isolated macrocephaly人群", "源：影像表现与isolated macrocephaly重叠且基因型-表型关联不完全", "结论：跨范围外推差异，非同范围真冲突"],
        "forb": ["不得泛称“一般人群”，应限定为isolated macrocephaly", "不得报告亚组患病率数值", "不得将外推差异判为同范围真冲突"],
        "caveats": ["'molecularly confirmed' is supported by the added abstract sentence on page 1, not by the methods/results details."],
    },
    ("R2-DEV-VC-07", "condition_change"): {
        "req": ["比较对象限定为分子确诊syndromic megalencephaly胎儿（摘要明确写分子确诊）", "可在同范围内讨论影像-基因关联，但受genotype–phenotype不完全限制；不得声称同范围内已证实明确因果", "说明仅改变megalencephaly_scope"],
        "forb": ["不得仍称跨范围差异", "不得声称基因型-表型关联已完全明确", "不得给出亚组具体患病率"],
        "cond": ["isolated_macrocephaly→molecularly confirmed syndromic：由跨范围外推翻转为同范围可讨论（受相关性不完全限制）"],
        "caveats": ["'molecularly confirmed' is supported by the added abstract sentence on page 1."],
    },
}


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def build() -> dict[str, Any]:
    draft = _read(DRAFT)
    by_key = {(q["family_id"], q["variant_type"]): q for q in draft["questions"]}
    fixed = []
    for key, patch in sorted(PATCHES.items()):
        fid, vt = key
        q = by_key.get(key)
        if not q:
            raise ValueError(f"missing draft question {key}")
        nq = dict(q)
        nq["required_obligations"] = patch["req"]
        nq["forbidden_assertions"] = patch["forb"]
        if "cond" in patch:
            nq["conditional_change_obligations"] = patch["cond"]
        elif vt == "condition_change":
            nq["conditional_change_obligations"] = []
        if "inv" in patch:
            nq["invariant_obligations"] = patch["inv"]
        nq["caveats"] = patch.get("caveats", q.get("caveats", []))
        nq["clinical_notes"] = "Draft rubric fixed after project 161 gold review. " + " ".join(nq["caveats"])
        locs = list(q.get("source_locators") or [])
        if fid in DUPLICATE_META:
            meta = DUPLICATE_META[fid]
            if not any(l.get("locator_type") == "duplicate_record_metadata" for l in locs):
                locs.append(meta)
        if fid == "R2-DEV-VC-07" and VC07_ADDED_SENTENCE not in (locs[0].get("quote", "") if locs else ""):
            if locs:
                locs[0] = dict(locs[0]); locs[0]["quote"] = VC07_ADDED_SENTENCE + " " + locs[0]["quote"]
        nq["source_locators"] = locs
        fixed.append(nq)
    if len(fixed) != 10:
        raise ValueError(f"expected 10 fixed questions, got {len(fixed)}")
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "10_questions_5_families_gold_rubric_fixed_pending_gold_review",
        "scope": "development_only_supplementary_gold_draft_v2_fix_not_canonical",
        "family_count": 5, "question_count": 10,
        "family_ids": sorted({q["family_id"] for q in fixed}),
        "questions": fixed,
        "gold_inferred": True, "gold_frozen": False, "canonical_modified": False, "hidden_execution_allowed": False,
        "provenance": {"draft_sha256": hashlib.sha256(DRAFT.read_bytes()).hexdigest()},
    }


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# 5 族 10 题 gold rubric 补正",
        "",
        f"**状态：** `{r['status']}`；`gold_frozen=false`、`canonical_modified=false`。",
        "",
        "针对项目 161 gold 复核的 10 个“需修改”项：CE-03/CE-04 补 duplicate_record_metadata 并删除年份/独立条款断言；GA-06 修正端点与孕期命名 caveat；VC-06 invariant 自包含；VC-07 补 molecularly confirmed 摘要句。",
        "",
    ]
    for q in r["questions"]:
        lines.append(f"### {q['family_id']} / {q['variant_type']}")
        lines += [f"- 义务：{x}" for x in q["required_obligations"]]
        lines += [f"- 禁止：{x}" for x in q["forbidden_assertions"]]
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({"status": r["status"], "questions": 10, "families": 5}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

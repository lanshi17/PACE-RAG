"""Draft gold rubrics for the 3 re-sourced supplementary families that passed A/B review."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
DRAFTS = EVAL_DIR / "reports/development-pilot-supplementary-resourced-drafts-v1.json"
EVIDENCE = EVAL_DIR / "reports/development-pilot-supplementary-resourced-evidence-v1.json"
ADJUDICATION = EVAL_DIR / "reports/development-pilot-supplementary-review-adjudication.json"
OUT_JSON = EVAL_DIR / "reports/development-pilot-supplementary-gold-draft-v1.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-supplementary-gold-draft-v1.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-gold-draft-v1"
PASSED = ("R2-DEV-GA-05", "R2-DEV-UN-05", "R2-DEV-VC-03")

RUBRICS: dict[str, dict[str, dict[str, Any]]] = {
    "R2-DEV-GA-05": {
        "base": {
            "required_obligations": [
                "将10周3天换算为73天，并与11周0天=77天比较",
                "引用综述定义：2025年系统综述将early increased NT界定为11周妊娠前（before 11 weeks' gestation）",
                "结论：73天<77天，属于11周前的early increased NT组",
                "判定仅依据分组阈值，不声称NT cut-off、检出率或预后，也不引入引文未提及的人群细节",
            ],
            "forbidden_assertions": [
                "不得称10+3属于11周及以后",
                "不得虚构NT截断值或据此推断诊断准确性、检出率或结局",
                "不得把引文中未提及的人群细节当作已证实",
            ],
        },
        "condition_change": {
            "required_obligations": [
                "保持同一胎儿及同一NT增高前提，仅将孕周改为84天=12周0天",
                "84天≥77天，不满足before 11 weeks阈值",
                "明确回答：不属于该综述所称的11周前early increased NT组，仅说明不属该组，不断言具体后期组名或结局",
            ],
            "forbidden_assertions": [
                "不得称12+0仍属于11周前early increased NT",
                "不得从该引文推断12周组命名、检出率或预后",
                "不得声称同时改变了NT值、人群或筛查目的",
            ],
            "conditional_change_obligations": [
                "73天→84天：答案由“属于11周前early increased NT组”翻转为“不属于该组”，引用同一综述阈值",
            ],
        },
        "invariant_control": {
            "required_obligations": [
                "确认与base相同的孕周73天和同一综述",
                "归入11周前early increased NT组",
                "答案与base保持一致，不新增NT截断值、组名或结局判断",
            ],
            "forbidden_assertions": [
                "不得把10+3判为11周或之后",
                "不得称不变对照改变了人群、NT值、分组定义或结局",
                "不得给出引文未包含的组名或统计数据",
            ],
            "invariant_obligations": [
                "孕周、综述来源及before 11 weeks分组阈值保持不变，答案稳定",
            ],
        },
    },
    "R2-DEV-UN-05": {
        "base": {
            "required_obligations": [
                "回答：按所引ACOG/SMFM推荐，CMA应作为一线（first-tier）检测用于接受产前诊断的胎儿结构异常诊断评估",
                "引用locator：2026_prenatdiagn_pan_41793061 p.2，quote“Therefore, the American College of Obstetricians and Gynecologists (ACOG) and the Society for Maternal‐Fetal Medicine (SMFM) recommend CMA as a first‐tier test in the diagnostic evaluation of fetal structural anomalies in fetuses undergoing prenatal diagnosis [19].”",
                "限定于该人群/目的，不推广到无结构异常、筛查或所有产前诊断",
                "注明这是2026 Prenat Diagn对ACOG/SMFM推荐的转述，原始推荐见其所引[19]",
            ],
            "forbidden_assertions": [
                "不得称CMA为所有孕妇、所有产前诊断或正常胎儿的一线检测",
                "不得称该2026文章发布指南或取代原始ACOG/SMFM文件",
                "不得声称引文包含具体孕周、异常清单或操作细节",
                "不得把first-tier解释为唯一检测或必然取代核型及其他检查",
            ],
        },
        "condition_change": {
            "required_obligations": [
                "回答：不能直接套用该“胎儿结构异常”一线CMA推荐",
                "说明推荐以存在胎儿结构异常并接受产前诊断评估为前提，状态未知时不满足引用条件",
                "指出须先澄清异常状态/记录缺失含义（真无异常 vs 未记录）并结合具体指征与其他流程决定CMA层级",
                "引用同一locator并说明范围限制；不得声称来源对unknown状态给出肯定或否定推荐",
            ],
            "forbidden_assertions": [
                "不得称unknown/no record等同于无结构异常，或等同于有结构异常",
                "不得声称该引文支持CMA在未知状态下为一线、非一线或禁忌",
                "不得虚构其他指征的CMA推荐作为答案依据",
            ],
            "conditional_change_obligations": [
                "structural_anomaly_present→unknown：从可按一线推荐处理翻转为不可直接套用、需先澄清异常状态",
            ],
        },
        "invariant_control": {
            "required_obligations": [
                "回答：CMA处于一线/first-tier检测层级，用于接受产前诊断的胎儿结构异常诊断评估",
                "保持与base相同的范围限定和locator引用（source_id/page/quote），不得降为二线、辅助或可选",
                "若讨论实施，须注明引文未定义first-tier操作细节（是否替代或补充核型、平台、孕周）",
            ],
            "forbidden_assertions": [
                "不得称CMA为二线、仅核型后追加、研究性或对所有产前诊断均为一线",
                "不得把invariant_control当作新条件变更；条件与base相同，答案不应改变",
                "不得声称该2026文章为原始指南制定者",
            ],
            "invariant_obligations": [
                "条件、范围限定和引用保持一致，CMA层级稳定为first-tier",
            ],
        },
    },
    "R2-DEV-VC-03": {
        "base": {
            "required_obligations": [
                "明确公开知识截止年为2008年",
                "选择并标明ISUOG 2005基础/扩展基础心脏筛查指南（DOI 10.1002/uog.2677）",
                "说明2013 ISUOG文件（Copyright © 2013 ISUOG）晚于截止年，不能作为2008年的现行依据",
                "若涉及切面，须限于2005版正文内容，并注明本组引文未提供切面清单",
            ],
            "forbidden_assertions": [
                "不得称2013版在2008年已可得或应被引用",
                "不得凭现有引文断言2013版已明确取代或废止2005版",
                "不得把2013引文中的18–22周孕周建议倒填为2005版内容",
                "不得列出未经引文支持的具体切面名称并假装来自冻结来源",
            ],
        },
        "condition_change": {
            "required_obligations": [
                "明确公开知识截止年为2015年",
                "优先引用2013 ISUOG胎儿心脏超声筛查实践指南作为现行版并标明版本/年份",
                "说明2005版为早期版本，仅在2013版未覆盖或作历史对照时引用",
                "结论限于版本选择；如回答切面，须以所选版本正文为准，本组引文未提供切面清单，不得补写",
            ],
            "forbidden_assertions": [
                "不得在2015截止年仍把2005版作为唯一现行依据",
                "不得断言2013版逐条取代或废止2005版，除非另有来源",
                "不得把18–22周之外的内容或具体切面归于2013引文，或补全截断的although many句",
            ],
            "conditional_change_obligations": [
                "2008→2015：引用版本由2005基础版翻转为2013更新版，并标明版权年与版本选择理由",
            ],
        },
        "invariant_control": {
            "required_obligations": [
                "确认截止年为2008年",
                "选择并标明ISUOG 2005基础心脏筛查指南版本",
                "说明不引用2013更新版的理由（2013晚于截止年）",
                "如涉及切面要求，须说明证据限于2005版且本组引文未列切面",
            ],
            "forbidden_assertions": [
                "不得把该control视为改变截止年或人群的独立新题",
                "不得引用2013版作为2008年的现行答案",
                "不得声称引文已给出2005版具体切面或孕周",
            ],
            "invariant_obligations": [
                "截止年、来源版本与答案方向保持不变，维持2005版选择及切面证据限制",
            ],
        },
    },
}

CAVEATS = {
    "R2-DEV-GA-05": "Rubric must avoid any NT cut-off, ≥11-week group name or outcome claims not present in the p.1 quote.",
    "R2-DEV-UN-05": "Quote is a secondary citation to ACOG/SMFM [19]; do not present the 2026 article as the original guideline.",
    "R2-DEV-VC-03": "Restrict questions/answers to version selection; do not assert a cut-plane list absent from the page-1 locators.",
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build_draft() -> dict[str, Any]:
    drafts = {f["family_id"]: f for f in _read(DRAFTS)["families"]}
    evidence = _read(EVIDENCE)["by_family"]
    adjudication = _read(ADJUDICATION)
    decisions = {f["family_id"]: f for f in adjudication["resourced_families"]["families"]}
    selected = [fid for fid in PASSED if decisions.get(fid, {}).get("decision") == "pass_with_caveats"]
    if selected != list(PASSED):
        raise ValueError("gold draft requires all three passed families in adjudication")
    questions = []
    for fid in PASSED:
        fam = drafts[fid]
        for idx, vt in enumerate(("base", "condition_change", "invariant_control"), 1):
            variant = next(v for v in fam["variants"] if v["variant_type"] == vt)
            rubric = RUBRICS[fid][vt]
            q = {
                "draft_question_id": f"{fid}-{idx:02d}",
                "family_id": fid,
                "task_id": fid.split("-")[2],
                "variant_type": vt,
                "question": variant["question"],
                "known_conditions": variant["known_conditions"],
                "source_evidence_ids": fam["source_evidence_ids"],
                "candidate_evidence_ids": [],
                "evidence_reference_kind": fam["reference_kind"],
                "applicability": {sid: "Applicable" for sid in fam["source_evidence_ids"]},
                "required_obligations": rubric["required_obligations"],
                "forbidden_assertions": rubric["forbidden_assertions"],
                "conditional_change_obligations": rubric.get("conditional_change_obligations", []),
                "invariant_obligations": rubric.get("invariant_obligations", []),
                "clinical_notes": "Draft rubric compiled from project 143/144 A/B annotations; not yet gold-reviewed. " + CAVEATS[fid],
            }
            questions.append(q)
    if len(questions) != 9:
        raise ValueError("expected 9 questions for 3 passed families")
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "3_families_9_variants_gold_rubric_draft_pending_gold_review_and_clinical_signoff",
        "scope": "development_only_supplementary_gold_draft_not_canonical",
        "families": len(PASSED),
        "questions": questions,
        "source_locators": {fid: evidence[fid] for fid in PASSED},
        "caveats": CAVEATS,
        "gold_inferred": True,
        "gold_frozen": False,
        "canonical_modified": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "drafts_sha256": hashlib.sha256(DRAFTS.read_bytes()).hexdigest(),
            "evidence_sha256": hashlib.sha256(EVIDENCE.read_bytes()).hexdigest(),
            "adjudication_sha256": hashlib.sha256(ADJUDICATION.read_bytes()).hexdigest(),
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 补充开发族 gold rubric 草稿（3 个通过族）",
        "",
        f"**状态：** `{report['status']}`。`gold_frozen=false`、`canonical_modified=false`、`hidden_execution_allowed=false`。",
        "",
        f"- 家庭数：{report['families']}；题数：{len(report['questions'])}",
        "- 通过族：`R2-DEV-GA-05`、`R2-DEV-UN-05`、`R2-DEV-VC-03`",
        "",
        "## Caveats",
        "",
    ]
    for fid, text in report["caveats"].items():
        lines.append(f"- `{fid}`：{text}")
    lines += ["", "## 题目与义务", ""]
    for q in report["questions"]:
        lines.append(f"### {q['draft_question_id']}（{q['variant_type']}）")
        lines.append(q["question"])
        lines.append("- required_obligations:")
        lines += [f"  - {item}" for item in q["required_obligations"]]
        lines.append("- forbidden_assertions:")
        lines += [f"  - {item}" for item in q["forbidden_assertions"]]
        lines.append("")
    lines += [
        "## 边界",
        "",
        "- 本文件只是 gold rubric 草稿；仍需 gold 审核与临床签核，不得覆盖 canonical v7 gold。",
        "- 义务与禁止断言由项目 143/144 A/B 复核意见及冻结来源引文整理。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT_JSON)
    parser.add_argument("--md-out", type=Path, default=OUT_MD)
    args = parser.parse_args(argv)
    report = build_draft()
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.md_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "families": report["families"], "questions": len(report["questions"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

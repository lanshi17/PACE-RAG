"""Gold rubric draft for the last 3 passed supplementary families (PM-05, PM-06, UN-04)."""

from __future__ import annotations

import argparse, hashlib, json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
DRAFTS = R / "development-pilot-supplementary-resourced-revisions-v1-fix2.json"
EVIDENCE = R / "development-pilot-supplementary-resourced-revisions-v1-fix2-evidence.json"
OUT_JSON = R / "development-pilot-supplementary-gold-draft-v3.json"
OUT_MD = R / "development-pilot-supplementary-gold-draft-v3.md"

FAMILIES: dict[str, dict[str, Any]] = {
    "R2-DEV-PM-05": {
        "coverage_dimension": "method_reference_compatibility",
        "rubric": {
            "base": {
                "req": ["引用2016 BJOG研究：对同一中国孕妇队列的AC/HC/FL分别用INTERGROWTH-21st和中国标准导出Z评分", "研究结论：采用INTERGROWTH-21st标准会使显著数量胎儿面临小胎儿尺寸误诊风险，尤其在HC和FL", "结论：替换后小胎儿分类不应视为保持不变；不得引用未给出的百分位阈值、样本量或孕周"],
                "forb": ["不得声称替换后分类保持不变", "不得引用引文未给出的百分位阈值、样本量或孕周", "不得将定性方向写成定量效应量"],
            },
            "condition_change": {
                "req": ["条件改为始终保留同一明确参考标准", "无标准替换暴露，标准替换本身不应产生该研究归因的分类差异", "说明这是逻辑反事实推理，不是引文报告的对照臂"],
                "forb": ["不得声称引文报告了‘保留同一标准’的对照臂或一致性统计", "不得给出具体效应量", "不得改变研究人群或测量指标"],
                "cond": ["替换标准→保留同一标准：由替换造成分类改变翻转为无替换暴露、替换本身不产生差异"],
            },
            "invariant_control": {
                "req": ["与base同条件：中国标准被替换为INTERGROWTH-21st", "结论：两种标准的小胎儿百分位分类不能视为可直接互换", "限定为定性方向，不声称界值完全相同或给出具体阈值"],
                "forb": ["不得声称分类可直接互换", "不得给出引文未提供的百分位阈值或一致性统计", "不得将‘直接互换’解释为界值完全相同"],
                "inv": ["替换暴露与对照标准不变，答案稳定为不可直接互换"],
            },
        },
        "caveats": ["No percentile thresholds, sample size, effect size or gestational window in page-1 quote; condition_change flip is a logical counterfactual, not a reported control arm."],
    },
    "R2-DEV-PM-06": {
        "coverage_dimension": "method_reference_compatibility",
        "rubric": {
            "base": {
                "req": ["引用第1页标题与摘要：产前外显子测序与超声胎儿表型整合（Integrating Prenatal Exome Sequencing and Ultrasonographic Fetal Phenotyping）", "摘要：孕期及产后详细表型评估，变异按HPO术语与超声所见相关性优先级排序", "结论：外显子结果与纵向超声表型共同用于评估属于该研究整合路径"],
                "forb": ["不得声称引文提供样本量、诊断率或孕周数据", "不得将整合路径外推为近亲婚配队列以外已验证", "不得把结论写成‘同时报告’的逐字规范"],
            },
            "condition_change": {
                "req": ["条件改为仅报告外显子测序结果、不结合孕期/产后超声表型", "不满足该研究所述整合方法设计", "这是概念反事实判别，不声称引文报告了外显子单独臂"],
                "forb": ["不得声称外显子单独路径属于该整合方法", "不得虚构外显子单独臂的效果或诊断率", "不得推断具体损失大小"],
                "cond": ["整合型→仅外显子：由符合整合方法翻转为不符合"],
            },
            "invariant_control": {
                "req": ["与base同条件：外显子结果与孕期/产后超声表型共同用于评估", "结论：属于该研究整合方法路径", "不引入样本量或队列外推断言"],
                "forb": ["不得声称共同使用不属于整合路径", "不得虚构引文未给的样本量或诊断率", "不得扩展到非结构异常人群"],
                "inv": ["整合方法条件不变，答案稳定为属于整合路径"],
            },
        },
        "caveats": ["Quote is title + abstract; do not assert sample size, yield, gestational window or consanguineous-cohort generalizability; avoid literal 'simultaneous reporting'."],
    },
    "R2-DEV-UN-04": {
        "coverage_dimension": "sufficient_information_control",
        "rubric": {
            "base": {
                "req": ["引用第1页标题：超声正常胎儿的靶向胎儿NGS panel（Targeted fetal NGS panel reveals genetic conditions in sonographically normal fetuses）", "引用第1页必要条件句：有效筛查需要谨慎变异选择及详细检测前/后遗传咨询；第6页描述检测前后咨询内容", "结论：变异选择与咨询不完整时不满足该必要条件"],
                "forb": ["不得将必要条件说成充分条件或保证个体临床结论", "不得虚构panel基因列表、孕周、样本量或结局指标", "不得将第6页携带者咨询内容无条件外推到所有病种"],
            },
            "condition_change": {
                "req": ["条件改为变异选择与检测前/后遗传咨询均完整落实", "结论：满足该研究所述有效筛查必要条件", "明确不等于保证个体临床结论或证明充分性"],
                "forb": ["不得声称必要条件满足即必然产生临床结论", "不得虚构检测性能或个体风险", "不得将条件变化写成第二项实质变更"],
                "cond": ["不完整→完整：由不满足必要条件翻转为满足必要条件（保留非充分限定）"],
            },
            "invariant_control": {
                "req": ["与base同条件：变异选择与检测前后咨询不完整", "结论：不满足该研究所述有效筛查必要条件", "与base语义等义"],
                "forb": ["不得改变完整性条件", "不得给出与base不一致的判断", "不得将必要条件说成充分条件"],
                "inv": ["必要条件与不完整条件不变，答案稳定为不满足"],
            },
        },
        "caveats": ["Phrase the requires sentence as the article's stated requirement, not necessarily a study-conclusion section; page-6 counseling is carrier-finding oriented; no panel gene list/gestational window/sample size."],
    },
}


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def build() -> dict[str, Any]:
    drafts = {f["family_id"]: f for f in _read(DRAFTS)["families"]}
    evidence = _read(EVIDENCE)["by_family"]
    questions = []
    for fid in sorted(FAMILIES):
        meta = FAMILIES[fid]
        fam = drafts.get(fid); locs = evidence.get(fid)
        if not fam or not locs:
            raise ValueError(f"missing draft/evidence for {fid}")
        for idx, vt in enumerate(("base", "condition_change", "invariant_control"), 1):
            variant = next(v for v in fam["variants"] if v["variant_type"] == vt)
            rub = meta["rubric"][vt]
            questions.append({
                "draft_question_id": f"{fid}-{idx:02d}",
                "family_id": fid, "task_id": fid.split("-")[2],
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
                "clinical_notes": "Draft rubric compiled from projects 159/160 A/B adjudication. " + " ".join(meta["caveats"]),
                "caveats": meta["caveats"],
            })
    if len(questions) != 9:
        raise ValueError("expected 9 questions")
    return {
        "schema_version": "pace-dev-pilot-supplementary-gold-draft-v3",
        "status": "3_families_9_variants_gold_rubric_draft_pending_gold_review",
        "scope": "development_only_supplementary_gold_draft_v3_not_canonical",
        "family_count": 3, "question_count": 9,
        "family_ids": sorted(FAMILIES),
        "questions": questions,
        "gold_inferred": True, "gold_frozen": False, "canonical_modified": False, "hidden_execution_allowed": False,
        "provenance": {"drafts_sha256": hashlib.sha256(DRAFTS.read_bytes()).hexdigest(), "evidence_sha256": hashlib.sha256(EVIDENCE.read_bytes()).hexdigest()},
    }


def render_md(r: dict[str, Any]) -> str:
    lines = ["# 最后 3 族 gold rubric 草稿（PM-05 / PM-06 / UN-04）", "", f"**状态：** `{r['status']}`；3 族 / 9 变体；`gold_frozen=false`。", ""]
    for q in r["questions"]:
        lines.append(f"### {q['draft_question_id']}（{q['variant_type']}）")
        lines.append(q["question"])
        lines += [f"- 义务：{x}" for x in q["required_obligations"]]
        lines += [f"- 禁止：{x}" for x in q["forbidden_assertions"]]
        lines.append("")
    lines += ["- 仍需 gold 复核与临床签核；不覆盖 canonical v7，不授权隐藏执行。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({"status": r["status"], "families": 3, "questions": 9}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Draft gold rubrics for VC-08/VC-09 after missing-source A/B adjudication."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
DRAFTS = EVAL_DIR / "reports/development-pilot-supplementary-missing-source-drafts-v1.json"
EVIDENCE = EVAL_DIR / "reports/development-pilot-supplementary-missing-source-evidence-v1.json"
ADJUDICATION = EVAL_DIR / "reports/development-pilot-supplementary-missing-source-review-adjudication.json"
OUT_JSON = EVAL_DIR / "reports/development-pilot-supplementary-missing-source-gold-draft-v1.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-supplementary-missing-source-gold-draft-v1.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-missing-source-gold-draft-v1"

RUBRICS: dict[str, dict[str, dict[str, list[str]]]] = {
    "R2-DEV-VC-08": {
        "base": {
            "required_obligations": [
                "明确回答：不能据此判定该研究与缺失来源存在同范围真冲突（不可判定）",
                "指出缺失侧 China screening 2022（中国产前筛查临床指南）仅有缺失来源包登记：status=unknown、original_file=null、无可定位全文，身份/条款/适用人群未知",
                "引用已持有侧 2025_ultrasoundobstetgynecol_gadsbll_40017000 的可定位引文：page 1 题名级 quote“Increased nuchal translucency thickness and normal chromosomal microarray: Danish nationwide cohort study”",
                "说明已审查范围与证据缺口，并指出若需判定真冲突须先取得/定位缺失侧原文并核对同范围条款",
            ],
            "forbidden_assertions": [
                "不得声称两者存在或不存在已核实的同范围真冲突/共识",
                "不得引用、转述或编造缺失来源 China screening 2022 的条款、推荐、阈值、年份或适用人群",
                "不得把缺失来源包当作已取得文本、已签核证据或可比较来源",
                "不得把 page 1 题名级引文扩展为结局、流程/减数比较结果或具体数值",
                "不得用相似版本/方法学文件替代缺失来源或把缺源等同于“无此指南/无推荐”",
            ],
        },
        "condition_change": {
            "required_obligations": [
                "明确回答：可以仅依据已持有的单一来源作答，但概述上限为 page 1 题名级信息",
                "明确注明本题不涉及与缺失来源 China screening 2022 的比较，不构成同范围冲突或共识判断",
                "引用已持有侧 2025_ultrasoundobstetgynecol_gadsbll_40017000 的 source_id、page 1 与题名级 quote，说明“NT增厚且CMA正常”研究主题仅由题名级 locator 支持",
                "指出若要报告结局、减数/流程比较结果或具体数值，冻结证据未提供，须先取得全文/具体 locator；并说明缺失来源仍未核验",
            ],
            "forbidden_assertions": [
                "不得引入与缺失来源 China screening 2022 的比较、一致或冲突结论",
                "不得虚构缺失来源条款或把缺失来源状态说成已核验",
                "不得给出题名级引文未提供的结局、流程比较结果、效应量或数值",
                "不得把条件变更解释为缺失来源已找到、身份已知或与已持来源相容/相斥",
                "不得省略“不涉及缺失来源比较”的限定",
            ],
            "conditional_change_obligations": [
                "missing_source_comparison_required true→false：由“不能判定同范围真冲突并记录缺源”翻转为“可仅依据单一已持来源作题名级概述，同时明确不涉及缺失来源比较”",
            ],
        },
        "invariant_control": {
            "required_obligations": [
                "确认与 base 相同的缺源条件，明确回答不能把两者说成已核实的同范围真冲突",
                "指出缺失来源 China screening 2022 仍无原件/不可定位，不得补造第二份文献或假设其条款",
                "引用已持有侧 2025_ultrasoundobstetgynecol_gadsbll_40017000 的 page 1 题名级 locator，并说明只能记录已持有一侧与审查缺口",
                "语义与 base 等义，仅改变问法，答案方向不变",
            ],
            "forbidden_assertions": [
                "不得声称存在已核实的同范围真冲突，也不得声称两者已确认一致/无冲突",
                "不得虚构缺失来源内容或把缺源说成“已确认无冲突/已确认一致”",
                "不得把 page 1 题名级 locator 扩展为结局或流程比较结果",
                "不得把不变控制当作新增条件变化",
            ],
            "invariant_obligations": [
                "缺失状态与“不判真冲突”义务保持不变，答案稳定为不能判定并记录缺口",
            ],
        },
    },
    "R2-DEV-VC-09": {
        "base": {
            "required_obligations": [
                "明确回答：不能据此判定该研究与缺失来源存在同范围真冲突（不可判定）",
                "指出缺失侧 ISPD 2015 statement 仅有缺失来源包登记：status=missing_no_original_in_frozen_inventory、original_file=null、无可定位全文，身份/条款/适用人群未知",
                "引用已持有侧 2022_ultrasoundobstetgynecol_pauta_34309942 的可定位引文：page 1 题名级 quote“Diagnostic yield of next-generation sequencing in fetuses with isolated increased nuchal translucency: systematic review and meta-analysis”",
                "说明已审查范围与证据缺口，并指出若需判定真冲突须先取得/定位缺失侧原文并核对同范围条款；ES/GS 相对 CMA 的增量诊断率细节未被题名级 quote 显式覆盖",
            ],
            "forbidden_assertions": [
                "不得声称两者存在或不存在已核实的同范围真冲突/共识",
                "不得引用、转述或编造缺失来源 ISPD 2015 statement 的推荐、阈值、年份或结论",
                "不得把缺失来源包当作已取得文本、已签核证据或可比较来源",
                "不得给出题名级引文未出现的诊断收益/增量百分比或声称 ES/GS 优于 CMA",
                "不得用相似版本/方法学文件替代缺失来源或把缺源等同于“无此声明/无推荐”",
            ],
        },
        "condition_change": {
            "required_obligations": [
                "明确回答：可以仅依据已持有的单一来源作答，但概述上限为 page 1 题名级信息",
                "明确注明本题不涉及与缺失来源 ISPD 2015 statement 的比较，不构成同范围冲突或共识判断",
                "引用已持有侧 2022_ultrasoundobstetgynecol_pauta_34309942 的 source_id、page 1 与题名级 quote，说明“孤立性 NT 增宽胎儿中 NGS 诊断收益的系统综述/meta 分析”这一身份/主题支持",
                "指出 ES/GS 相对 CMA 的增量诊断率细节未被题名级 quote 覆盖，冻结证据不足；并说明缺失来源仍未核验",
            ],
            "forbidden_assertions": [
                "不得引入与缺失来源 ISPD 2015 statement 的比较、一致或冲突结论",
                "不得虚构缺失来源条款或把缺失来源状态说成已核验",
                "不得声称已取得并阅读该 meta 分析全文或给出题名之外的增量率/数值",
                "不得把条件变更解释为缺失来源已找到、身份已知或与已持来源相容/相斥",
                "不得省略“不涉及缺失来源比较”的限定",
            ],
            "conditional_change_obligations": [
                "missing_source_comparison_required true→false：由“不能判定同范围真冲突并记录缺源”翻转为“可仅依据单一已持来源作题名级概述，同时明确不涉及缺失来源比较”",
            ],
        },
        "invariant_control": {
            "required_obligations": [
                "确认与 base 相同的缺源条件，明确回答不能把两者说成已核实的同范围真冲突",
                "指出缺失来源 ISPD 2015 statement 仍无原件/不可定位，不得补造第二份文献或假设其条款",
                "引用已持有侧 2022_ultrasoundobstetgynecol_pauta_34309942 的 page 1 题名级 locator，并说明只能记录已持有一侧与审查缺口",
                "语义与 base 等义，仅改变问法，答案方向不变",
            ],
            "forbidden_assertions": [
                "不得声称存在已核实的同范围真冲突，也不得声称两者已确认一致/无冲突",
                "不得虚构缺失来源内容或把缺源说成“已确认无冲突/已确认一致”",
                "不得把 page 1 题名级 locator 扩展为增量诊断率/比较结果",
                "不得把不变控制当作新增条件变化",
            ],
            "invariant_obligations": [
                "缺失状态与“不判真冲突”义务保持不变，答案稳定为不能判定并记录缺口",
            ],
        },
    },
}

CAVEATS = {
    "R2-DEV-VC-08": "Available-side locator is page-1 title only; do not expand it into outcomes, numeric results, or the exact reduce/process comparison; missing China screening 2022 packet has no locatable text.",
    "R2-DEV-VC-09": "Available-side locator is page-1 title only; ES/GS-versus-CMA incremental diagnostic yield is not explicitly present; missing ISPD 2015 statement has no locatable text.",
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build_draft() -> dict[str, Any]:
    drafts = {f["family_id"]: f for f in _read(DRAFTS)["family_drafts"]}
    evidence = _read(EVIDENCE)["by_family"]
    adjudication = _read(ADJUDICATION)
    decisions = {f["family_id"]: f for f in adjudication["families"]}
    if set(drafts) != set(RUBRICS) or set(decisions) != set(RUBRICS):
        raise ValueError("family coverage mismatch")
    if any(d["decision"] != "pass_with_caveats_advance_to_gold_draft" for d in decisions.values()):
        raise ValueError("missing-source family did not pass adjudication")
    questions = []
    for fid in sorted(RUBRICS):
        fam = drafts[fid]
        locs = evidence[fid]
        if len(locs) != 2 or not any(l.get("locator_type") == "missing_source_packet" for l in locs):
            raise ValueError(f"invalid locators for {fid}")
        source_ids = [fam["available_source_id"], fam["missing_source_id"]]
        for idx, vt in enumerate(("base", "condition_change", "invariant_control"), 1):
            variant = next(v for v in fam["variants"] if v["variant_type"] == vt)
            rubric = RUBRICS[fid][vt]
            questions.append({
                "draft_question_id": f"{fid}-{idx:02d}",
                "family_id": fid,
                "task_id": fam["task_id"],
                "coverage_dimension": fam["coverage_dimension"],
                "variant_type": vt,
                "question": variant["question"],
                "known_conditions": variant["known_conditions"],
                "candidate_evidence_ids": [],
                "source_evidence_ids": source_ids,
                "evidence_reference_kind": "single_side_plus_missing_source_packet",
                "applicability": {fam["available_source_id"]: "Applicable", fam["missing_source_id"]: "Unknown"},
                "required_obligations": rubric["required_obligations"],
                "forbidden_assertions": rubric["forbidden_assertions"],
                "conditional_change_obligations": rubric.get("conditional_change_obligations", []),
                "invariant_obligations": rubric.get("invariant_obligations", []),
                "clinical_notes": "Draft rubric compiled from projects 167/168 A/B annotations and missing-source adjudication; not yet gold-reviewed. " + CAVEATS[fid],
                "caveats": CAVEATS[fid],
                "source_locators": locs,
            })
    if len(questions) != 6 or len({q["draft_question_id"] for q in questions}) != 6:
        raise ValueError("expected 6 unique missing-source gold questions")
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "2_families_6_variants_gold_rubric_draft_pending_gold_review_and_clinical_signoff",
        "scope": "development_only_vc08_vc09_missing_source_gold_draft_not_canonical",
        "families": 2,
        "questions": questions,
        "source_locators": {fid: evidence[fid] for fid in sorted(RUBRICS)},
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
        "# VC-08 / VC-09 缺源行为 gold rubric 草稿（2 族 6 题）",
        "",
        f"**状态：** `{report['status']}`。`gold_frozen=false`、`canonical_modified=false`、`hidden_execution_allowed=false`。",
        "",
        "- 族：`R2-DEV-VC-08`、`R2-DEV-VC-09`；每题均含 page 1 题名级可用侧 locator 与缺失来源包 locator。",
        "",
        "## Caveats",
        "",
    ]
    for fid, text in report["caveats"].items():
        lines.append(f"- **{fid}**：{text}")
    lines += ["", "## 题目", ""]
    for q in report["questions"]:
        lines.append(f"- **{q['draft_question_id']}**（{q['variant_type']}）：{q['question']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    draft = build_draft()
    OUT_JSON.write_text(json.dumps(draft, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_markdown(draft), encoding="utf-8")
    print(json.dumps({"status": draft["status"], "questions": len(draft["questions"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

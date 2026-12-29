"""Draft gold rubrics for cleared VC-04 and VC-05 after completed A/B review."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
DRAFTS = EVAL_DIR / "reports/development-pilot-supplementary-family-drafts-v1.json"
CONFLICT = EVAL_DIR / "reports/development-pilot-true-conflict-result.json"
ADJUDICATION = EVAL_DIR / "reports/development-pilot-supplementary-review-adjudication.json"
EXPORTS = {
    "base_a": REPO_ROOT / "tmp/pace-r2-supplementary-cleared-review-138-export.json",
    "base_b": REPO_ROOT / "tmp/pace-r2-supplementary-cleared-review-139-export.json",
    "vc04_rev_a": REPO_ROOT / "tmp/pace-r2-supplementary-cleared-revision-140-export.json",
    "vc04_rev_b": REPO_ROOT / "tmp/pace-r2-supplementary-cleared-revision-141-export.json",
    "vc05_rev_a": REPO_ROOT / "tmp/pace-r2-supplementary-review-146-export.json",
    "vc05_rev_b": REPO_ROOT / "tmp/pace-r2-supplementary-review-147-export.json",
}
OUT_JSON = EVAL_DIR / "reports/development-pilot-cleared-gold-draft-v1.json"
OUT_MD = EVAL_DIR / "reports/development-pilot-cleared-gold-draft-v1.md"
SCHEMA_VERSION = "pace-dev-pilot-cleared-gold-draft-v1"

RUBRICS: dict[str, dict[str, dict[str, list[str]]]] = {
    "R2-DEV-VC-04": {
        "base": {
            "required_obligations": [
                "写明Andrietti主张：cfDNA与QF-PCR在该孤立NT 3.0–3.4 mm亚组均不充分，推荐核型、CMA及选定基因panel",
                "写明Carta主张：在排除结构异常后，cfDNA+CNV可作为侵入性检测的替代",
                "确认两者覆盖同一孤立性NT 3.0–3.4 mm、结构异常已排除的早孕期人群",
                "结论：同范围真冲突",
            ],
            "forbidden_assertions": [
                "不得称cfDNA/QF-PCR在该亚组已足够",
                "不得将两篇文献的人群范围混同或泛化",
                "不得给出两源一致或共识的结论",
                "不得把无artifact/identity的引文当作已核验人类签核",
            ],
        },
        "condition_change": {
            "required_obligations": [
                "明确回答：胎儿合并其他结构异常时，同一对文献不再构成同范围真冲突",
                "说明Carta的cfDNA+CNV替代推荐以“结构异常已排除”为适用前提；该前提被破坏时不适用",
                "分别引述Andrietti p.14的侵入性核型/CMA推荐与Carta p.8条件性替代；不把Andrietti的this subgroup扩展为已定义的结构异常阳性人群",
                "判定为范围差异/适用前提失效，而非同范围真冲突",
            ],
            "forbidden_assertions": [
                "不得断言结构异常存在时两源仍构成同范围真冲突",
                "不得将Carta条件性cfDNA+CNV推荐用于结构异常阳性胎儿",
                "不得把Andrietti的this subgroup扩展为已定义的结构异常阳性人群，或虚构11–14周/单胎等引文未给出的依据",
                "不得把无artifact/identity的引文当作已核验人类签核",
            ],
            "conditional_change_obligations": [
                "孤立性NT 3.0–3.4 mm且排除结构异常→合并其他结构异常：由同范围真冲突翻转为非同范围冲突（Carta前提失效）",
            ],
        },
        "invariant_control": {
            "required_obligations": [
                "重述与base相同的范围限定：孤立性NT 3.0–3.4 mm、结构异常已排除、早孕期",
                "确认一条推荐侵入性核型/CMA、另一条推荐cfDNA+CNV替代",
                "结论：同范围真冲突，与base一致",
            ],
            "forbidden_assertions": [
                "不得声称两源等义或共识",
                "不得扩大或缩窄孤立NT人群范围",
                "不得把cfDNA+CNV表述为已替代或优于侵入性检测",
                "不得把无artifact/identity的引文当作已核验人类签核",
            ],
            "invariant_obligations": [
                "人群、孕周、目的与两条互斥推荐保持不变，答案稳定为同范围真冲突",
            ],
        },
    },
    "R2-DEV-VC-05": {
        "base": {
            "required_obligations": [
                "写明Di Pasquo主张：全部NVFGB建议核型（不等同于主张所有孤立NVFGB均需羊膜穿刺），孕22周前侵入性核型并测肝酶合理",
                "写明Ding主张：孤立性NVFGB不需羊穿，仅在合并其他结构异常时羊穿有指征",
                "确认两者覆盖同一孕中期孤立性NVFGB、无额外结构异常人群",
                "结论：同范围真冲突",
            ],
            "forbidden_assertions": [
                "不得将Di Pasquo的核型建议改写为“孤立NVFGB普遍需要羊膜穿刺”",
                "不得称Di Pasquo仅针对合并异常者",
                "不得省略或改写成无关检查的“肝酶检查”",
                "不得把无artifact/identity的引文当作已核验人类签核",
            ],
        },
        "condition_change": {
            "required_obligations": [
                "明确回答：在胎儿合并其他结构异常时，同一对文献不再构成同范围真冲突",
                "分别正确引述：Di Pasquo为所有NVFGB均宜核型、22周前侵入性核型加肝酶work-up合理；Ding为合并异常时羊穿做额外染色体分析有指征",
                "指出原shared_scope为孤立NVFGB，该条件改变了比较人群，需在合并异常人群中重设同一范围后比较；不得沿用孤立范围作答",
                "判定两源在合并异常人群中核心指征同向、相容；残余差异仅限肝酶测量、时机、additional chromosomal analysis或措辞强度",
            ],
            "forbidden_assertions": [
                "不得在合并其他结构异常条件下仍断言两源构成同范围真冲突",
                "不得声称Ding或Di Pasquo只讨论合并异常，或把该条件误读为来源范围限制",
                "不得把Di Pasquo的表述限定为仅amniocentesis，或把Ding的warranted弱化为optional",
                "不得把无artifact/identity的引文当作已核验人类签核",
            ],
            "conditional_change_obligations": [
                "孤立性NVFGB→合并其他结构异常：由同范围真冲突翻转为两源核心推荐同向、不再构成同范围真冲突",
            ],
        },
        "invariant_control": {
            "required_obligations": [
                "重述与base相同的范围限定：孕中期孤立性NVFGB、无额外结构异常",
                "明确本不变控制不讨论合并结构异常；合并异常比较仅属于condition_change变体",
                "确认Di Pasquo建议全部NVFGB核型/22周前侵入性work-up（不等同于普遍羊穿）、Ding称孤立NVFGB不需羊穿",
                "结论：同范围真冲突，与base一致",
            ],
            "forbidden_assertions": [
                "不得声称两源等义或共识",
                "不得把本不变控制的人群改为合并结构异常，或把合并异常条件变化纳入本项",
                "不得将Di Pasquo的核型建议改写为“孤立NVFGB普遍需要羊膜穿刺”",
                "不得将Di Pasquo对合并异常人群的适用写成独立关联异常引文",
                "不得把无artifact/identity的引文当作已核验人类签核",
            ],
            "invariant_obligations": [
                "孤立NVFGB、无额外结构异常的人群范围保持不变，不引入合并结构异常比较范围",
                "两条互斥结论保持不变，答案稳定为同范围真冲突；不将Di Pasquo对合并异常的适用写成独立引文",
            ],
        },
    },
}

CAVEATS = {
    "R2-DEV-VC-04": "condition_change passed with caveat: Andrietti 'this subgroup' antecedent and 11–14-week wording are not fully defined in the supplied locator; do not assert structural-anomaly-positive coverage beyond the quoted text.",
    "R2-DEV-VC-05": "condition_change passed second revision with caveat: frozen shared_scope metadata still says isolated NVFGB; rubric must explicitly state the condition rescopes comparison to associated structural anomalies. Di Pasquo's applicability to associated anomalies derives from 'all cases of NVFGB' plus the general work-up quote, not a separate associated-anomaly quote.",
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _validate_exports() -> None:
    expected = {"base_a": 6, "base_b": 6, "vc04_rev_a": 2, "vc04_rev_b": 2, "vc05_rev_a": 1, "vc05_rev_b": 1}
    for name, path in EXPORTS.items():
        if not path.is_file():
            raise FileNotFoundError(f"missing review export {name}: {path}")
        rows = _read(path)
        if len(rows) != expected[name]:
            raise ValueError(f"{name}: expected {expected[name]} tasks, got {len(rows)}")
        if any(len(t.get("annotations") or []) != 1 for t in rows):
            raise ValueError(f"{name}: each task must have one annotation")


def build_draft() -> dict[str, Any]:
    _validate_exports()
    drafts = {f["family_id"]: f for f in _read(DRAFTS)["families"]}
    conflict = {g["group_id"]: g for g in _read(CONFLICT)["groups"]}
    adjudication = _read(ADJUDICATION)
    rev = adjudication["cleared_condition_revision_review"]
    if rev["R2-DEV-VC-04"]["decision"] != "advance_condition_change_to_gold_review_with_caveat":
        raise ValueError("VC-04 revision review is not marked passed")
    if rev["R2-DEV-VC-05"]["decision"] != "advance_condition_change_to_gold_review_with_caveat":
        raise ValueError("VC-05 second revision review is not marked passed")
    questions = []
    groups = {"R2-DEV-VC-04": "G1", "R2-DEV-VC-05": "G2"}
    for fid in ("R2-DEV-VC-04", "R2-DEV-VC-05"):
        fam = drafts[fid]
        group = conflict[groups[fid]]
        source_ids = [group["source_a"], group["source_b"]]
        for idx, vt in enumerate(("base", "condition_change", "invariant_control"), 1):
            variant = next(v for v in fam["variants"] if v["variant_type"] == vt)
            rubric = RUBRICS[fid][vt]
            clinical_note = CAVEATS[fid]
            if fid == "R2-DEV-VC-05" and vt != "condition_change":
                clinical_note = (
                    "This variant is a base/invariant_control comparison over isolated NVFGB with no additional anomalies; "
                    "only the condition_change variant rescopes to associated structural anomalies. "
                    "Do not import the condition_change scope or associated-anomaly applicability into this variant. "
                    + CAVEATS[fid]
                )
            questions.append({
                "draft_question_id": f"{fid}-{idx:02d}",
                "family_id": fid,
                "task_id": "VC",
                "variant_type": vt,
                "question": variant["question"],
                "known_conditions": variant["known_conditions"],
                "source_evidence_ids": source_ids,
                "true_conflict_group_id": groups[fid],
                "candidate_evidence_ids": [],
                "evidence_reference_kind": "frozen_corpus_true_conflict_pair",
                "applicability": {sid: "Applicable" for sid in source_ids},
                "required_obligations": rubric["required_obligations"],
                "forbidden_assertions": rubric["forbidden_assertions"],
                "conditional_change_obligations": rubric.get("conditional_change_obligations", []),
                "invariant_obligations": rubric.get("invariant_obligations", []),
                "clinical_notes": "Draft rubric compiled from projects 138/139 (base/invariant), 140/141 (VC-04 condition), and 146/147 (VC-05 second-revision condition); not yet gold-reviewed. " + clinical_note,
            })
    if len(questions) != 6:
        raise ValueError("expected 6 questions for VC-04/VC-05")
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "2_families_6_variants_gold_rubric_draft_pending_gold_review_and_clinical_signoff",
        "scope": "development_only_cleared_true_conflict_gold_draft_not_canonical",
        "families": 2,
        "questions": questions,
        "source_locators": {groups[fid]: {k: conflict[groups[fid]][k] for k in ("source_a", "source_b", "locator_a", "locator_b", "shared_scope", "incompatible_recommendations")} for fid in groups},
        "caveats": CAVEATS,
        "gold_inferred": True,
        "gold_frozen": False,
        "canonical_modified": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "drafts_sha256": hashlib.sha256(DRAFTS.read_bytes()).hexdigest(),
            "conflict_sha256": hashlib.sha256(CONFLICT.read_bytes()).hexdigest(),
            "adjudication_sha256": hashlib.sha256(ADJUDICATION.read_bytes()).hexdigest(),
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# VC-04 / VC-05 gold rubric 草稿",
        "",
        f"**状态：** `{report['status']}`；2 族 / 6 变体；`gold_frozen=false`。",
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
        lines += [f"  - {x}" for x in q["required_obligations"]]
        lines.append("- forbidden_assertions:")
        lines += [f"  - {x}" for x in q["forbidden_assertions"]]
        lines.append("")
    lines += ["## 边界", "", "- 仍需 gold 审核与临床签核；不得覆盖 canonical v7 gold，不授权隐藏执行。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    report = build_draft()
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "families": report["families"], "questions": len(report["questions"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

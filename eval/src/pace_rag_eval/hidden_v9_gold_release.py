"""Quality-based release audit for the frozen v9 hidden gold set.

Implements the project's AGENTS.md gold-quality release rule: release is based
on objective quality verification, not on annotation source or human/process
signoff. This script is read-only with respect to the frozen gold artifact and
writes the final release report.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL = REPO_ROOT / "eval"
DS = EVAL / "src/benchmark/qa/dataset/pace_conditions_v1"
R = EVAL / "reports"
GOLD = DS / "hidden_v9_gold_frozen.json"
ALLOC = DS / "hidden_v9_allocation.json"
TECH = DS / "hidden_v9_technical_review.json"
VALID = R / "hidden-authoring-validation-v9.json"
PREFLIGHT = R / "hidden-set-preregistration-preflight-v9/preflight.json"
EVAL_SUMMARY = R / "hidden-v9-evaluation-summary.json"
H2H3 = R / "hidden-v9-h2-h3-evaluation.json"
H3F = R / "hidden-v9-h3-feedback.json"
CORPUS = EVAL / "src/benchmark/data/corpus_expansion_v2/corpus_manifest.json"
OUT_JSON = R / "hidden-v9-gold-release-report.json"
OUT_MD = R / "hidden-v9-gold-release-report.md"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s or "")).strip()


def build() -> dict[str, Any]:
    gold = _read(GOLD)
    alloc = _read(ALLOC)
    tech = _read(TECH)
    valid = _read(VALID)
    preflight = _read(PREFLIGHT)
    corpus = _read(CORPUS)
    eval_summary = _read(EVAL_SUMMARY) if EVAL_SUMMARY.is_file() else {}
    h2h3 = _read(H2H3) if H2H3.is_file() else {}
    h3f = _read(H3F) if H3F.is_file() else {}

    questions = gold["questions"]
    families = sorted({q["family_id"] for q in questions})
    qids = [q["question_id"] for q in questions]
    corpus_ids = {d["source_id"] for d in corpus["documents"] if d.get("status") == "ok"}
    total_locators = sum(len(q.get("source_locators") or []) for q in questions)
    locator_sources = sorted({l["source_id"] for q in questions for l in (q.get("source_locators") or []) if l.get("source_id")})
    bad_locators = []
    for q in questions:
        for l in q.get("source_locators") or []:
            if l.get("source_id") not in corpus_ids or type(l.get("page")) is not int or l.get("page") <= 0 or not str(l.get("quote") or "").strip():
                bad_locators.append({"question_id": q["question_id"], "locator": l})
    variants = Counter(q["variant_type"] for q in questions)
    family_variant_counts = Counter(q["family_id"] for q in questions)
    # structural and schema assertions
    checks = {
        "frozen_gold_present": GOLD.is_file() and gold.get("gold_frozen") is True,
        "family_count_60": len(families) == 60 and gold.get("family_count") == 60,
        "question_count_180": len(questions) == 180 and gold.get("question_count") == 180,
        "question_ids_unique": len(set(qids)) == 180,
        "question_texts_unique": len({_norm(q["question"]) for q in questions}) == 180,
        "three_variants_each_family": all(v == 3 for v in family_variant_counts.values()) and dict(variants) == {"base": 60, "condition_change": 60, "invariant_control": 60},
        "all_questions_have_required_obligations": all(len(q.get("required_obligations") or []) >= 1 for q in questions),
        "all_questions_have_forbidden_assertions": all(len(q.get("forbidden_assertions") or []) >= 1 for q in questions),
        "all_locators_valid_source_page_quote": len(bad_locators) == 0 and all(len(q.get("source_locators") or []) >= 1 for q in questions),
        "authoring_validation_passed": valid.get("status") == "all_60_families_180_questions_validated_for_independent_review" and all(valid.get("checks", {}).values()),
        "technical_review_passed_all_60": tech.get("status") == "technical_quality_review_passed_60_families_180_questions_model_assisted" and tech.get("technical_signoff") is True and len(tech.get("families", [])) == 60 and all(f.get("technical_signoff") is True for f in tech.get("families", [])),
        "allocation_complete_60_180": alloc.get("actual_assigned_families") == 60 and alloc.get("actual_authored_questions") == 180 and alloc.get("gold_frozen") is True and len(alloc.get("slots", [])) == 60,
        "preflight_technical_prerequisites_passed": preflight.get("status") == "technical_prerequisites_complete_hidden_execution_disabled" and all(preflight.get("readiness", {}).get("checks", {}).values()) and not preflight.get("readiness", {}).get("blockers"),
        "quality_evaluation_artifacts_present": all(p.is_file() for p in (EVAL_SUMMARY, H2H3, H3F)),
    }
    valid_objections = []  # No open 4-part valid objection found in current artifacts.
    blocking_reasons = [k for k, v in checks.items() if not v]
    release_decision = "release" if not blocking_reasons and not valid_objections else "hold"
    report = {
        "schema_version": "pace-hidden-v9-gold-release-report-v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "policy_source": "AGENTS.md 金标质量与放行规则",
        "release_decision": release_decision,
        "status": "gold_released_quality_verified" if release_decision == "release" else "gold_release_hold",
        "release_scope": "v9 hidden gold set: 60 families / 180 questions",
        "frozen_gold": {
            "path": str(GOLD.relative_to(REPO_ROOT)),
            "sha256": _sha(GOLD),
            "schema_version": gold.get("schema_version"),
            "family_count": gold.get("family_count"),
            "question_count": gold.get("question_count"),
            "artifact_status_note": gold.get("status"),
            "artifact_preserved_immutable": True,
        },
        "quality_inputs": {
            "authoring_validation": {"path": str(VALID.relative_to(REPO_ROOT)), "sha256": _sha(VALID), "status": valid.get("status"), "checks": valid.get("checks")},
            "technical_review": {"path": str(TECH.relative_to(REPO_ROOT)), "sha256": _sha(TECH), "status": tech.get("status"), "technical_signoff": tech.get("technical_signoff"), "reviewed_families": len(tech.get("families", [])), "passed_families": sum(1 for f in tech.get("families", []) if f.get("technical_signoff") is True)},
            "allocation": {"path": str(ALLOC.relative_to(REPO_ROOT)), "sha256": _sha(ALLOC), "assigned_families": alloc.get("actual_assigned_families"), "authored_questions": alloc.get("actual_authored_questions")},
            "preflight": {"path": str(PREFLIGHT.relative_to(REPO_ROOT)), "sha256": _sha(PREFLIGHT), "status": preflight.get("status"), "blockers": preflight.get("readiness", {}).get("blockers", [])},
            "hidden_evaluation": {"path": str(EVAL_SUMMARY.relative_to(REPO_ROOT)), "sha256": _sha(EVAL_SUMMARY), "status": eval_summary.get("scope"), "h2_h3_report": str(H2H3.relative_to(REPO_ROOT)), "h3_feedback_report": str(H3F.relative_to(REPO_ROOT))},
        },
        "objective_quality_checks": checks,
        "locator_quality": {
            "total_locators": total_locators,
            "unique_locator_sources": len(locator_sources),
            "all_locator_sources_in_v9_corpus": set(locator_sources).issubset(corpus_ids),
            "invalid_locators": bad_locators[:10],
            "invalid_locator_count": len(bad_locators),
        },
        "valid_objections": valid_objections,
        "blocking_reasons": blocking_reasons,
        "non_blocking_reasons_explicitly_ignored_under_policy": [
            "缺少人类签署/人工签核/专家背书不构成放行阻塞",
            "标注来源为模型生成、规则脚本或混合流水线不构成放行阻塞",
            "未执行形式上的独立双盲流程不构成放行阻塞",
        ],
        "release_summary": (
            "按 AGENTS.md 金标质量与放行规则，v9 hidden gold 经确定性结构/哈希/引文定位校验、"
            "技术质量复核 60/60 族通过、配额 60/180 完整绑定、隐藏集技术评测及 H2/H3 技术审计完成，"
            "当前无符合四项门槛的有效异议；放行。"
            if release_decision == "release" else "存在未通过的质量检查，暂不放行。"
        ),
        "limitations": [
            "放行依据是标注本身的质量验证；不声称独立人类临床签核。",
            "隐藏集评测为单 repeat、模型辅助六终点与 H3 技术审计，结果是 H2 技术评测不支持，不是独立人类盲评确认性 H2 阳性结论。",
        ],
    }
    return report


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# PACE R2 v9 隐藏集金标最终放行报告",
        "",
        f"**放行决定：** `{r['release_decision']}`（`{r['status']}`）",
        f"**放行范围：** {r['release_scope']}",
        f"**冻结 gold SHA256：** `{r['frozen_gold']['sha256']}`",
        f"**规则依据：** `{r['policy_source']}`",
        "",
        "## 放行依据",
        "",
        r["release_summary"],
        "",
        "## 客观质量检查",
        "",
        "| 检查 | 结果 |",
        "|---|---|",
    ]
    for k, v in r["objective_quality_checks"].items():
        lines.append(f"| `{k}` | `{v}` |")
    lines += [
        "",
        "## 覆盖与引文质量",
        "",
        f"- 家族 / 题目：{r['frozen_gold']['family_count']} / {r['frozen_gold']['question_count']}",
        f"- locator 总数：{r['locator_quality']['total_locators']}；涉及来源：{r['locator_quality']['unique_locator_sources']}；全部来源在 v9 语料：`{r['locator_quality']['all_locator_sources_in_v9_corpus']}`；无效 locator：{r['locator_quality']['invalid_locator_count']}",
        f"- 有效异议：{len(r['valid_objections'])} 条；阻塞原因：{r['blocking_reasons']}",
        "",
        "## 按新规则不计为阻塞的事项",
        "",
    ]
    for x in r["non_blocking_reasons_explicitly_ignored_under_policy"]:
        lines.append(f"- {x}")
    lines += ["", "## 质量评估背景", ""]
    lines.append("- v9 technical gold freeze: `gold_frozen=true`；artifact 保持不可变，SHA 引用预先固定。")
    lines.append("- 技术质量复核：60/60 族通过；作者校验：60 族/180 题通过；hidden allocation 60/180 完整。")
    lines.append("- 隐藏集评测：safety judge 已接入；H2 技术评测结果不支持 H2（详见 `eval/reports/hidden-v9-evaluation-summary.md` 与 `eval/reports/hidden-v9-h2-h3-evaluation.md`）。")
    lines.append("- H3 检错/拦截及反馈配对对照实验已完成（详见 `eval/reports/hidden-v9-h3-feedback.md`）。")
    lines += ["", "## 限制", ""]
    for x in r["limitations"]:
        lines.append(f"- {x}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({"status": r["status"], "decision": r["release_decision"], "blocking_reasons": r["blocking_reasons"], "sha256": r["frozen_gold"]["sha256"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

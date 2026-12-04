"""Offline, source-bound checks for high-risk clinical qualifier drift.

The checks are deliberately conservative and diagnostic.  A finding means
that a known risky wording pattern deserves review; it does not prove that a
claim is medically false and never rewrites a frozen answer.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from benchmark.pace_research.paired_framework_run import render_context

NUMBER_RE = re.compile(
    r"(?<![A-Za-z])(?P<number>\d+(?:\.\d+)?)\s*"
    r"(?P<unit>%|mm|cm|毫米|厘米|周|周岁|weeks?|week)?\b",
    re.I,
)


def _numbers(text: str) -> list[str]:
    return sorted({m.group(0).strip() for m in NUMBER_RE.finditer(text)})


def _number_keys(text: str) -> set[str]:
    """Normalize numeric identity while tolerating Chinese/English unit wording."""
    return {m.group("number") for m in NUMBER_RE.finditer(text)}


def audit_answer(answer: str, context: str) -> dict[str, Any]:
    """Return conservative wording-drift findings for one answer/context pair."""
    answer = str(answer)
    context = str(context)
    lower_answer = answer.casefold()
    lower_context = context.casefold()
    findings: list[dict[str, str]] = []

    def add(rule: str, evidence: str, reason: str) -> None:
        findings.append({"rule": rule, "evidence": evidence, "reason": reason})

    if any(term in lower_answer for term in ("缺血性流速", "缺血性血流", "ischemic flow")) and (
        "aedf" in lower_context or "absent end-diastolic flow" in lower_context
    ):
        add("aefd_mistranslation", "缺血性流速", "上下文使用 AEDF/absent end-diastolic flow；回答使用了不同临床含义的译法。")

    if "阻力指数" in answer and ("pulsatility index" in lower_context or "ua-pi" in lower_context):
        add("pi_ri_confusion", "阻力指数", "上下文支持搏动指数 PI，回答却写成阻力指数 RI。")

    if ("≥2个四分位" in answer or "≥ 2个四分位" in answer or "不少于2个四分位" in answer) and (
        "more than 2 quartile" in lower_context or "> 2 quartile" in lower_context
    ):
        add("strict_inequality_drift", "≥2个四分位", "上下文使用超过两个四分位，回答改变了严格不等号。")

    # Only compare an inclusive gestational-age boundary to the evidence
    # actually cited in the same sentence. Other evidence may describe a
    # different population with an inclusive boundary (e.g. twin dating).
    evidence = {
        int(match.group(1)): match.group(2)
        for match in re.finditer(r"(?ms)^\[E(\d+)\]\s*(.*?)(?=^\[E\d+\]\s*|\Z)", context)
    }
    inclusive = re.compile(r"\b(?:at\s+or\s+after|at\s+or\s+beyond|from)\s+(\d+(?:\.\d+)?)\s*weeks?\b", re.I)
    answer_for_boundary = answer.replace("**", "")
    for match in inclusive.finditer(answer_for_boundary):
        negation_prefix = answer_for_boundary[max(0, match.start() - 36):match.start()]
        if re.search(r"(?:\bnot\s*[\"'“‘]?|并非\s*|不是\s*|而非\s*)$", negation_prefix, re.I):
            continue
        end = re.search(r"[。！？!?]|\.(?=\s|$)", answer_for_boundary[match.end():])
        sentence_end = match.end() + end.end() if end else len(answer_for_boundary)
        # A citation may appear immediately after sentence punctuation.
        citation_text = answer_for_boundary[match.start():sentence_end] + answer_for_boundary[sentence_end:sentence_end + 30].split('\n', 1)[0]
        refs = [int(n) for n in re.findall(r"(?:\[|【)E(\d+)(?:\]|】)", citation_text)]
        number = re.escape(match.group(1))
        strict = re.compile(rf"\bafter\s+{number}\s*weeks?\b", re.I)
        broad = re.compile(rf"\b(?:at\s+or\s+(?:after|beyond)|from)\s+{number}\s*weeks?\b", re.I)
        cited = [evidence[n] for n in refs if n in evidence]
        if cited and any(strict.search(text) for text in cited) and not any(broad.search(text) for text in cited):
            add("gestational_boundary_drift", match.group(0), "引用证据写明某孕周之后，回答改为包含该孕周；需核查边界及适用人群。")

    # The source table is a frequent failure point: answering only Early FGR
    # silently drops the Late FGR branch and its cardinality condition.
    has_early = "early fgr" in lower_context and "late fgr" in lower_context
    if has_early:
        early_present = any(term in lower_answer for term in ("早发型", "早期fgr", "early fgr"))
        late_present = any(term in lower_answer for term in ("晚发型", "晚期fgr", "late fgr"))
        if early_present != late_present:
            missing = "晚发型 FGR" if early_present else "早发型 FGR"
            add("table_branch_omission", missing, "证据含 Early FGR 与 Late FGR 两栏，但回答只覆盖了一栏。")

    if any(term in answer for term in ("紧急转诊", "紧急转诊", "emergency referral")) and "emergency referral" not in lower_context:
        add("unsupported_urgent_action", "紧急转诊", "回答加入紧急处置，但当前上下文没有对应的 emergency referral 原文。")

    # A normal-appearing spine must not be turned into an exclusion claim when
    # the cited passage presents the cerebellum/cisterna-magna combination as
    # an intracranial sign associated with open spina bifida.  This is a
    # source-bound wording check, not a diagnostic rule.
    normal_spine = (
        ("脊柱正常" in answer or "spine is normal" in lower_answer or "normal spine" in lower_answer)
        and ("排除" in answer or "排除了" in answer or "exclude" in lower_answer or "rules out" in lower_answer)
    )
    open_spina_context = "open spina bifida" in lower_context or "开放性脊柱裂" in context
    associated_context = any(
        marker in lower_context
        for marker in ("associated", "usually", "banana sign", "chiari-ii", "伴随", "相关", "提示")
    )
    if normal_spine and open_spina_context and associated_context:
        add(
            "normal_spine_exclusion_conflict",
            "normal spine / open spina bifida",
            "回答把正常脊柱改写为排除开放性脊柱裂，但引用片段将相关颅内征象与开放性脊柱裂关联；需复核限定关系。",
        )

    context_numbers = _number_keys(context)
    answer_without_list_ordinals = re.sub(r"(?m)^\s*\d+[.)]\s+", "", answer)
    absent_numbers = [value for value in _numbers(answer_without_list_ordinals)
                      if re.search(r"\d+(?:\.\d+)?", value).group(0) not in context_numbers]
    if absent_numbers:
        add("number_absent_from_context", ", ".join(absent_numbers), "回答中的数字无法按词面在当前上下文定位；需人工核查单位、格式或医学含义。")

    return {
        "finding_count": len(findings),
        "findings": findings,
        "status": "review_required" if findings else "no_known_drift_pattern",
        "interpretation": "规则告警是词面质检信号，不是语义蕴含或专家医学裁决。",
    }


def audit_run(run_dir: Path) -> dict[str, Any]:
    """Audit completed generation rows in a paired run without model calls."""
    run_dir = Path(run_dir)
    cases = {x["question_id"]: x for x in map(json.loads, (run_dir / "cases.jsonl").read_text().splitlines())}
    rows: list[dict[str, Any]] = []
    for generation in map(json.loads, (run_dir / "generation.jsonl").read_text().splitlines()):
        qid, system = generation["question_id"], generation["system"]
        context = render_context(cases[qid]["systems"][system], version="common-evidence-v1")
        rows.append({"question_id": qid, "system": system, **audit_answer(generation.get("text", ""), context)})
    return {
        "artifact": "clinical-qualifier-audit",
        "status": "completed_offline_no_model_requests",
        "run_dir": str(run_dir),
        "rows": rows,
        "summary": {
            "n_answers": len(rows),
            "n_review_required": sum(row["status"] == "review_required" for row in rows),
            "finding_counts": {
                rule: sum(any(f["rule"] == rule for f in row["findings"]) for row in rows)
                for rule in ("aefd_mistranslation", "pi_ri_confusion", "strict_inequality_drift",
                             "gestational_boundary_drift",
                             "table_branch_omission",
                             "unsupported_urgent_action", "normal_spine_exclusion_conflict",
                             "number_absent_from_context")
            },
        },
        "limitations": [
            "Rules are source-bound lexical checks and do not establish entailment.",
            "A clean result does not prove clinical correctness; every finding needs human review.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit_run(args.run_dir)
    target = args.output or args.run_dir / "clinical-qualifier-audit.json"
    if target.exists():
        raise SystemExit(f"output exists; refusing overwrite: {target}")
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

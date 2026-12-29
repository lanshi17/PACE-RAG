"""Fail-closed development-pilot plan for the frozen PACE-RAG v7 design.

The latest precheck (2026-12-23) keeps the confirmatory hidden frame closed:
7 development families remain eligible after the confirmed-reuse exclusions,
but approved gold and clinical sign-off are still absent.  This module turns
that frozen state into a deterministic, inspectable pilot plan:

- no model or network calls;
- all 7 eligible families and 21 questions are retained (no outcome selection);
- every family gets 9 P/S pairs (3 variants x 3 repeats);
- arm order is counterbalanced with the existing v6 schedule allocator;
- execution remains blocked until the frozen gate opens.

The module is intentionally read-only.  It can be imported by EvalKit tooling
or run as a CLI to regenerate ``reports/development-pilot-plan.json``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmark.pace_research.design_v6 import schedule as pilot_schedule  # noqa: E402
from benchmark.pace_research.development_pilot_precheck import precheck  # noqa: E402
from pace_rag_eval.development_pilot_signoff import (  # noqa: E402
    DEFAULT_GOLD_PATH,
    DEFAULT_SIGNOFF_PATH,
    read_signoff_gate,
)

DEV_FAMILIES = (
    EVAL_ROOT
    / "src/benchmark"
    / "qa"
    / "dataset"
    / "pace_conditions_v1"
    / "dev_families.json"
)
ADJUDICATION = REPO_ROOT / "docs" / "2026-12-23" / "isolation-adjudication.json"
PILOT_SEED = 2026122301
ARMS = ("P", "S")
ARM_LABELS = {
    "P": "PACE_full_joint_selection",
    "S": "S_metadata_version_strong_simple",
}
VARIANTS = ("base", "condition_change", "invariant_control")


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _eligible_family_records(
    precheck_payload: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[str], list[dict[str, Any]]]:
    dev = _read_json(DEV_FAMILIES)
    records = dev["records"]
    excluded = sorted(precheck_payload["development_pilot"]["excluded_families"])
    eligible = [
        row
        for row in records
        if row.get("variants") and row["scenario_family_id"] not in set(excluded)
    ]
    blocked = [
        {
            "family": row["scenario_family_id"],
            "status": row["status"],
            "variants": len(row.get("variants") or []),
            "candidate_evidence_ids": list(row.get("candidate_evidence_ids") or []),
        }
        for row in records
        if not row.get("variants")
    ]
    return eligible, excluded, blocked


def _question_ids_by_family(eligible: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    mapping: dict[str, dict[str, str]] = {}
    for row in eligible:
        family = row["scenario_family_id"]
        variants = {}
        for variant in row["variants"]:
            kind = variant["variant_type"]
            question_id = variant["draft_question_id"]
            if kind in variants:
                raise ValueError(f"duplicate variant type {kind!r} in {family}")
            variants[kind] = question_id
        if set(variants) != set(VARIANTS):
            raise ValueError(f"incomplete variants in {family}: {sorted(variants)}")
        mapping[family] = variants
    return mapping


def _plan_slots(
    eligible: list[dict[str, Any]],
    question_ids: dict[str, dict[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    roster = [
        {"family": row["scenario_family_id"], "stratum": row["task_id"]}
        for row in eligible
    ]
    pairs = pilot_schedule.allocate(roster, seed=PILOT_SEED)
    balance = pilot_schedule.balance(roster, pairs)
    slots: list[dict[str, Any]] = []
    pair_index = 0
    for pair in pairs:
        family = pair["family"]
        question_id = question_ids[family][pair["variant"]]
        for position, arm in enumerate(pair["arms"], start=1):
            slots.append(
                {
                    "slot_id": f"{question_id}:r{pair['repeat']}:{arm}",
                    "pair_id": f"{question_id}:r{pair['repeat']}",
                    "pair_index": pair_index,
                    "position_in_pair": position,
                    "family": family,
                    "question_id": question_id,
                    "variant": pair["variant"],
                    "repeat": pair["repeat"],
                    "wave": pair["wave"],
                    "arm": arm,
                }
            )
        pair_index += 1
    return pairs, slots, balance


def build_plan(
    gold_path: Path | str = DEFAULT_GOLD_PATH,
    signoff_path: Path | str = DEFAULT_SIGNOFF_PATH,
) -> dict[str, Any]:
    """Build the deterministic, non-executable v7 development-pilot plan."""
    state = precheck()
    pilot = state["development_pilot"]
    eligible, excluded, blocked = _eligible_family_records(state)
    question_ids = _question_ids_by_family(eligible)
    pairs, slots, balance = _plan_slots(eligible, question_ids)

    expected_questions = pilot["eligible_questions_after_reuse_adjudication"]
    expected_slots = pilot["eligible_scheduled_slots_after_reuse_adjudication"]
    questions = sorted(
        qid for variants in question_ids.values() for qid in variants.values()
    )
    if (
        len(eligible) != pilot["eligible_families_after_reuse_adjudication"]
        or len(questions) != expected_questions
        or len(slots) != expected_slots
        or len(pairs) * len(ARMS) != expected_slots
        or len({slot["slot_id"] for slot in slots}) != expected_slots
    ):
        raise ValueError("development pilot plan does not match frozen precheck counts")

    arm_counts = Counter(slot["arm"] for slot in slots)
    if arm_counts != Counter({arm: len(pairs) for arm in ARMS}):
        raise ValueError("unbalanced pilot arms")

    task_counts = dict(sorted(Counter(row["task_id"] for row in eligible).items()))
    if task_counts != pilot["eligible_task_families_after_reuse_adjudication"]:
        raise ValueError("development pilot task distribution changed")

    adjudication = _read_json(ADJUDICATION)
    remaining = adjudication["remaining_pilot_pool"]

    signoff_gate = read_signoff_gate(gold_path=gold_path, signoff_path=signoff_path)
    gate_ready = bool(signoff_gate["ready"])
    if gate_ready:
        blocked_reason = "none"
        status = "planned_ready_for_execution"
    elif signoff_gate["present"]:
        blocked_reason = "signoff gate invalid: " + "; ".join(signoff_gate["errors"])
        status = "blocked_signoff_invalid"
    else:
        blocked_reason = str(pilot["blocked_reason"])
        status = "blocked_missing_gates"
    gates = {
        "precheck_pilot_execution_ready": bool(pilot["pilot_execution_ready"]),
        "signoff_gate_ready": bool(signoff_gate["ready"]),
        "clinical_signoff": bool(signoff_gate["clinical_signoff"]),
        "approved_gold_questions": int(signoff_gate["approved_gold_questions"]),
        "approved_gold_questions_required": int(expected_questions),
        "approved_gold_complete": bool(
            signoff_gate["approved_gold_questions"] >= expected_questions
            and signoff_gate["ready"]
        ),
        "confirmatory_hidden_execution_allowed": bool(
            state["decision"]["hidden_execution_allowed"]
        ),
        "ready_for_execution": gate_ready,
    }

    return {
        "schema_version": "pace-development-pilot-plan-v1",
        "date": state["date"],
        "scope": "v7_development_pilot_plan_only_no_model_or_network_calls",
        "design_source": {
            "precheck_schema_version": state["schema_version"],
            "precheck_scope": state["scope"],
            "frozen_design": dict(state["frozen_design"]),
            "precheck_decision": dict(state["decision"]),
        },
        "status": status,
        "executable": gate_ready,
        "external_requests": 0,
        "hidden_execution_allowed": bool(state["decision"]["hidden_execution_allowed"]),
        "blocked_reason": blocked_reason,
        "signoff_gate": signoff_gate,
        "selection": "all_eligible_development_families_no_outcome_selection",
        "arms": [
            {"id": "P", "label": ARM_LABELS["P"]},
            {"id": "S", "label": ARM_LABELS["S"]},
        ],
        "variants": list(VARIANTS),
        "repeats": 3,
        "counts": {
            "eligible_families": len(eligible),
            "questions": len(questions),
            "pairs": len(pairs),
            "scheduled_slots": len(slots),
            "generation_calls_including_one_correction_max": len(slots) * 2,
            "answer_initial_reviews_max": len(slots) * 2,
            "answer_arbitrations_max": len(slots),
            "arm_slots": dict(sorted(arm_counts.items())),
            "task_families": task_counts,
            "source_components_if_any_shared_link": int(
                pilot["eligible_source_components_after_reuse_adjudication"]
            ),
        },
        "eligible_families": [
            {
                "family": row["scenario_family_id"],
                "task_id": row["task_id"],
                "change_axis": row.get("change_axis"),
                "title": row.get("title"),
                "question_ids": [
                    question_ids[row["scenario_family_id"]][variant]
                    for variant in VARIANTS
                ],
            }
            for row in eligible
        ],
        "excluded_families": [
            dict(item)
            for item in adjudication["adjudication"]["excluded_families"]
        ],
        "blocked_placeholders": blocked,
        "source_component_families": remaining.get("source_component_families"),
        "schedule": {
            "allocator": "benchmark.pace_research.design_v6.schedule.allocate",
            "seed": PILOT_SEED,
            "seed_scope": "development_pilot_only_no_hidden_sampling",
            "pair_count": len(pairs),
            "pair_records": pairs,
            "slots": slots,
            "balance": balance,
        },
        "execution_gate": {
            "ready": gate_ready,
            "gates": gates,
            "required_before_any_call": [
                "clinical lead signs all eligible family rubrics and gold",
                "approved_gold_questions equals eligible questions",
                "re-run precheck and rebuild this plan before execution",
            ],
        },
    }


def assert_execution_allowed(plan: dict[str, Any]) -> None:
    """Fail closed unless the recorded clinical/gold gates are all open."""
    if not plan.get("execution_gate", {}).get("ready"):
        raise RuntimeError(f"development pilot execution blocked: {plan.get('blocked_reason')}")
    if plan.get("status") != "planned_ready_for_execution":
        raise RuntimeError(f"development pilot status is not executable: {plan.get('status')}")


def render_markdown(plan: dict[str, Any]) -> str:
    counts = plan["counts"]
    gate = plan["execution_gate"]
    signoff = plan.get("signoff_gate", {})
    lines = [
        "# PACE-RAG 开发族试标计划（v7 冻结设计）",
        "",
        f"- 日期：{plan['date']}",
        f"- 状态：**{plan['status']}**",
        f"- 可执行：**{plan['executable']}**；外部请求：**{plan['external_requests']}**",
        f"- 范围：`{plan['scope']}`",
        f"- 阻塞原因：{plan['blocked_reason']}",
        "",
        "## 容量与排程",
        "",
        "| 项目 | 当前值 |",
        "| --- | ---: |",
        f"| 合格开发族 | {counts['eligible_families']} |",
        f"| 题数 | {counts['questions']} |",
        f"| P/S 配对数 | {counts['pairs']} |",
        f"| 排定槽数 | {counts['scheduled_slots']} |",
        f"| 最多生成调用（含一次纠正） | {counts['generation_calls_including_one_correction_max']} |",
        f"| 最多答案初评 | {counts['answer_initial_reviews_max']} |",
        f"| 最多仲裁 | {counts['answer_arbitrations_max']} |",
        f"| 源连通组 | {counts['source_components_if_any_shared_link']} |",
        "",
        "## 合格族与排除项",
        "",
        "| 开发族 | 任务 | 题数 |",
        "| --- | --- | ---: |",
    ]
    for item in plan["eligible_families"]:
        lines.append(
            f"| `{item['family']}` | {item['task_id']} | {len(item['question_ids'])} |"
        )
    lines.append("")
    for item in plan["excluded_families"]:
        lines.append(
            f"- 排除 `{item['scenario_family_id']}`：{item['status']}（复用 `{item['reuse_history_question_id']}`）"
        )
    for item in plan["blocked_placeholders"]:
        lines.append(
            f"- 占位 `{item['family']}`：{item['status']}（{item['variants']} 变体）"
        )
    lines.extend(
        [
            "",
            "## 执行门",
            "",
            "| 门 | 值 |",
            "| --- | --- |",
            f"| 预检快照就绪（冻结值） | {gate['gates']['precheck_pilot_execution_ready']} |",
            f"| 签核 Gate 就绪 | {gate['gates']['signoff_gate_ready']} |",
            f"| 临床签核 | {gate['gates']['clinical_signoff']} |",
            f"| 已批准 gold 题数 / 要求 | {gate['gates']['approved_gold_questions']} / {gate['gates']['approved_gold_questions_required']} |",
            f"| 隐藏确认执行允许 | {gate['gates']['confirmatory_hidden_execution_allowed']} |",
            f"| 可进入执行 | **{gate['ready']}** |",
            "",
        ]
    )
    lines.extend(
        [
            "## 签核 Gate 读取",
            "",
            f"- Gold 文件：`{signoff.get('gold_path', '')}`（存在：{signoff.get('gold_present', False)}）",
            f"- 签核文件：`{signoff.get('signoff_path', '')}`（存在：{signoff.get('signoff_present', False)}）",
            f"- 绑定题集 SHA-256：`{signoff.get('bound_question_set_sha256', '')}`",
            f"- Gold 文件 SHA-256：`{signoff.get('gold_file_sha256')}`",
            f"- 签核文件 SHA-256：`{signoff.get('signoff_file_sha256')}`",
            "",
        ]
    )
    errors = signoff.get("errors") or []
    if errors and signoff.get("present"):
        lines.extend(
            [
                "签核校验错误：",
                "",
                *[f"- {error}" for error in errors],
                "",
            ]
        )
    lines.extend(
        [
            "所有排定槽按既定 P/S 顺序保留；当前计划仅用于检查容量、工时与门控，"
            "不会调用模型、生成答案或推断 gold。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Write JSON plan and sibling Markdown")
    parser.add_argument("--gold", type=Path, default=DEFAULT_GOLD_PATH)
    parser.add_argument("--signoff", type=Path, default=DEFAULT_SIGNOFF_PATH)
    args = parser.parse_args(argv)
    plan = build_plan(gold_path=args.gold, signoff_path=args.signoff)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        args.out.with_suffix(".md").write_text(render_markdown(plan), encoding="utf-8")
    else:
        print(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

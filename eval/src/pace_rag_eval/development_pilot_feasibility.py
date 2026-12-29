"""Formal post-pilot feasibility audit: what blocks pilot.describe / N planning."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmark.pace_research.design_review import analysis, stress  # noqa: E402
from benchmark.pace_research.design_review.audit import require  # noqa: E402
from benchmark.pace_research.design_followup import pilot  # noqa: E402
from benchmark.pace_research.design_review.sampling import fingerprint  # noqa: E402
from pace_rag_eval.development_pilot_report import build_observations  # noqa: E402

DEFAULT_RUN_DIR = (
    EVAL_ROOT
    / "src/benchmark/results/pace_research/development_pilot/20261225-v7-21q-pilot-v1"
)
DEFAULT_GOLD = EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_gold_v2.json"
DEFAULT_SIZING = REPO_ROOT / "docs/2026-12-22/v7/sizing-control.json"
DEFAULT_FINAL_LOCK = REPO_ROOT / "tmp/pace-r2-answer-review-final-locked.json"
DEFAULT_JSON = EVAL_ROOT / "reports/development-pilot-feasibility.json"
DEFAULT_MD = EVAL_ROOT / "reports/development-pilot-feasibility.md"
SCHEMA_VERSION = "pace-development-pilot-feasibility-v1"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def audit(*, run_dir: Path = DEFAULT_RUN_DIR, gold_path: Path = DEFAULT_GOLD, sizing_path: Path = DEFAULT_SIZING, final_lock: Path = DEFAULT_FINAL_LOCK) -> dict[str, Any]:
    gold = _read(gold_path)
    rows_by_qid = {row["draft_question_id"]: row for row in gold["questions"]}
    families: dict[str, dict[str, Any]] = {}
    for qid, row in rows_by_qid.items():
        families.setdefault(row["family_id"], {})[row["variant_type"]] = row
    denominator_mismatches = []
    for family_id, variants in sorted(families.items()):
        counts = {
            variant: len(variants[variant]["required_obligations"])
            for variant in ("base", "condition_change", "invariant_control")
            if variant in variants
        }
        if counts.get("base") != counts.get("invariant_control"):
            denominator_mismatches.append(
                {
                    "family": family_id,
                    "required_counts": counts,
                    "issue": "invariant_control required_obligations count differs from base",
                }
            )
    quota_strata = sorted(stress.quotas())
    task_strata = sorted({str(row["task_id"]) for row in rows_by_qid.values()})
    # Actual direct eligibility from the sealed pre-generation file.
    pre = _read(run_dir / "pre_generation.json")["questions"]
    direct_by_family: dict[str, int] = {}
    for qid, item in pre.items():
        if item["arms"]["S"]["direct_eligible"]:
            direct_by_family[item["family"]] = direct_by_family.get(item["family"], 0) + 1
    ordered_families = sorted(families)
    eligibility_counts = [direct_by_family.get(family, 0) for family in ordered_families]
    eligibility = stress.eligibility_screen(eligibility_counts)
    sizing = _read(sizing_path)

    # Probe the formal pilot contract with the approved gold denominators.
    roster = []
    for family_id in ordered_families:
        variants = families[family_id]
        roster.append(
            {
                "family": family_id,
                "stratum": variants["base"]["task_id"],
                "required": {
                    variant: len(variants[variant]["required_obligations"])
                    for variant in analysis.VARIANTS
                },
            }
        )
    plan = []
    run_slots = [
        json.loads(line)
        for line in (run_dir / "slots.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    for qid in sorted(pre):
        item = pre[qid]
        entry = {
            "family": item["family"],
            "variant": item["variant"],
            "pool_sha256": fingerprint(
                {
                    key: item[key]
                    for key in ("family", "variant", "question", "known_conditions", "pool_size")
                }
            ),
        }
        for arm in ("P", "S"):
            entry[arm] = {
                "selection_sha256": item["arms"][arm]["response_fingerprint"],
                "first_prompt_sha256": next(
                    (
                        call["messages_sha256"]
                        for slot in run_slots
                        if slot["question_id"] == qid and slot["arm"] == arm
                        for call in slot["calls"]
                        if call.get("kind") == "generate"
                    ),
                    None,
                ),
            }
        plan.append(entry)
    contract_probe: dict[str, Any]
    try:
        analysis.roster_index(roster)
        contract_probe = {"ok": True, "error": None}
    except Exception as exc:  # noqa: BLE001 - record fail-closed contract error
        contract_probe = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    describe_probe: dict[str, Any] = {"ok": False, "error": None, "result": None}
    if contract_probe["ok"]:
        try:
            observations = build_observations(run_dir, final_lock)
            describe_probe["result"] = pilot.describe(
                roster, plan, observations, sealed_plan=fingerprint(plan)
            )
            describe_probe["ok"] = True
        except Exception as exc:  # noqa: BLE001 - record next contract failure
            describe_probe["error"] = f"{type(exc).__name__}: {exc}"

    status = (
        "blocked_formal_pilot_analysis_gold_denominator_contract"
        if not contract_probe["ok"]
        else "blocked_formal_pilot_analysis_observation_contract"
        if not describe_probe["ok"]
        else "descriptive_pilot_describe_ok_confirmatory_N_still_blocked"
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "scope": "development_only_post_pilot_formal_feasibility_audit",
        "confirmed_N": None,
        "hidden_execution_allowed": False,
        "findings": {
            "gold_invariant_denominator_mismatches": denominator_mismatches,
            "formal_roster_contract_probe": contract_probe,
            "formal_pilot_describe": describe_probe,
            "formal_pilot_describe_required": [
                "every family must satisfy base/invariant required obligation denominator equality",
                "all scheduled observations must be present and match the sealed roster",
                "opportunity groups require first_prompt eligibility per arm and variant",
            ],
            "quota_strata": {
                "expected": quota_strata,
                "expected_count": len(quota_strata),
                "observed_task_strata": task_strata,
                "observed_count": len(task_strata),
                "note": "7 eligible development families cover 5 task labels, not the 16 source-allocation quota strata; singleton/missing strata prohibit pilot_simulation.",
            },
            "direct_opportunity_ceiling": {
                "eligible_S_questions_by_family": dict(zip(ordered_families, eligibility_counts)),
                "eligible_S_questions": eligibility["eligible_S_questions"],
                "eligible_S_slots_before_failures": eligibility["eligible_S_slots_before_failures"],
                "minimum_definite_S_misuses_if_P_perfect": eligibility["minimum_definite_S_misuses_if_P_perfect"],
                "max_mean_benefit": eligibility["max_mean_benefit"],
                "maximum_log_product": eligibility["maximum_log_product"],
            },
            "sizing_inputs": {
                "confirmed_N": sizing.get("confirmed_N"),
                "signed_resource_limits": None,
                "scenario_grid_approved": sizing.get("scenario_grid_approved"),
                "scenario_component_capacity": sizing.get("scenario_component_capacity"),
                "pilot_joint_distribution": sizing.get("pilot_joint_distribution"),
                "interpretation_required_proposed_N_only": sizing.get("interpretation_required", {}).get("proposed_N_only"),
            },
            "required_actions_before_formal_analysis": (
                []
                if contract_probe["ok"]
                else [
                    "normalize/repair approved gold invariant_control obligation denominators in a new gold version and re-review 7 families"
                ]
            )
            + [
                "recruit/predeclare a supplementary development batch covering missing strata before looking at its outcomes",
                "obtain 4 independent same-scope true-conflict groups with bilateral locatable sources and clinical confirmation",
                "expand and freeze corpus/time view to at least 58/62 distinct PDFs (currently 26; upper bound 28 families < 60)",
                "only after the above: freeze registration, clinical/statistical signoff, confirmed_N and hidden roster/gold",
            ],
        },
        "provenance": {
            "gold_path": str(gold_path.resolve().relative_to(REPO_ROOT)),
            "run_dir": str(run_dir.resolve().relative_to(REPO_ROOT)),
            "sizing_path": str(sizing_path.resolve().relative_to(REPO_ROOT)),
        },
    }


def render_markdown(result: dict[str, Any]) -> str:
    f = result["findings"]
    lines = [
        "# 开发试标正式分析可行性审计",
        "",
        f"**状态：** `{result['status']}`。`confirmed_N=null`，`hidden_execution_allowed=false`。",
        "",
        "## 1. 正式分析契约探测",
        "",
        f"- roster 契约：`{f['formal_roster_contract_probe']['ok']}`；错误：`{f['formal_roster_contract_probe']['error']}`",
        f"- `pilot.describe`：`{f['formal_pilot_describe']['ok']}`；错误：`{f['formal_pilot_describe']['error']}`",
    ]
    if f["gold_invariant_denominator_mismatches"]:
        lines.append("- 分母不一致家族：")
        for item in f["gold_invariant_denominator_mismatches"]:
            counts = item["required_counts"]
            lines.append(
                f"  - `{item['family']}`：base={counts.get('base')}，condition_change={counts.get('condition_change')}，invariant_control={counts.get('invariant_control')}"
            )
    else:
        lines.append("- 所有 7 个合格家族的 base 与 invariant_control 义务分母一致（gold v2）。")
    describe = f["formal_pilot_describe"].get("result")
    if describe:
        lines += [
            "",
            "## 1b. pilot.describe 描述结果（开发面板）",
            "",
            f"- 配对数 {describe['pairs']}，家族数 {describe['families']}；by_opportunity={describe['by_opportunity']}",
            f"- stress_P_minus_S={describe['stress_P_minus_S']}",
            f"- actual_delivered_misuse_bounds={describe['actual_delivered_misuse_bounds']}",
            "- `pilot_simulation` 仍因 16 配额层缺失/单例层不可运行；`confirmed_N=None`。",
        ]
    oc = f["direct_opportunity_ceiling"]
    lines += [
        "",
        "## 2. 直接机会上限（实际预生成）",
        "",
        f"- 有 S 直接资格题数：{oc['eligible_S_questions']}；S 槽上限（故障前）：{oc['eligible_S_slots_before_failures']}",
        f"- family 分布：{oc['eligible_S_questions_by_family']}",
        f"- `minimum_definite_S_misuses_if_P_perfect`：{oc['minimum_definite_S_misuses_if_P_perfect']}；`max_mean_benefit`：{oc['max_mean_benefit']:.4f}；`maximum_log_product`：{oc['maximum_log_product']:.4f}",
        "",
        "## 3. 层容量与样本量输入",
        "",
        f"- 期望 16 配额层，仅观察到 5 个任务标签（{', '.join(f['quota_strata']['observed_task_strata'])}）；缺失层/单例层不能运行 `pilot_simulation`。",
        f"- `confirmed_N={f['sizing_inputs']['confirmed_N']}`、`signed_resource_limits={f['sizing_inputs']['signed_resource_limits']}`、`scenario_grid_approved={f['sizing_inputs']['scenario_grid_approved']}`。",
        "",
        "## 4. 下一步必要动作",
    ]
    for index, item in enumerate(f["required_actions_before_formal_analysis"], 1):
        lines.append(f"{index}. {item}")
    lines += ["", "## 边界", "", "本研究试标只支持开发面板描述，不提供 H2 效果、临床结论或隐藏执行授权。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--gold", type=Path, default=DEFAULT_GOLD)
    parser.add_argument("--sizing", type=Path, default=DEFAULT_SIZING)
    parser.add_argument("--final-lock", type=Path, default=DEFAULT_FINAL_LOCK)
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--md-out", type=Path, default=DEFAULT_MD)
    args = parser.parse_args(argv)
    result = audit(run_dir=args.run_dir, gold_path=args.gold, sizing_path=args.sizing, final_lock=args.final_lock)
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_bytes(_pretty(result))
    args.md_out.write_text(render_markdown(result), encoding="utf-8")
    print(json.dumps({"json": str(args.json_out), "md": str(args.md_out), "status": result["status"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

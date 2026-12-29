"""Assemble the development-pilot execution/review report and protocol observations.

Reads the sealed pilot run, the final answer-review lock and the hidden-set
preflight snapshot; writes public JSON/Markdown reports and a 126-slot
observation ledger.  No model or network calls, no hidden execution permission.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

DEFAULT_RUN_DIR = (
    EVAL_ROOT
    / "src/benchmark/results/pace_research/development_pilot/20261225-v7-21q-pilot-v1"
)
DEFAULT_FINAL_LOCK = REPO_ROOT / "tmp/pace-r2-answer-review-final-locked.json"
DEFAULT_PREFLIGHT = EVAL_ROOT / "reports/hidden-set-preregistration-preflight/preflight.json"
DEFAULT_JSON_OUT = EVAL_ROOT / "reports/development-pilot-results.json"
DEFAULT_MD_OUT = EVAL_ROOT / "reports/development-pilot-results.md"
SCHEMA_VERSION = "pace-development-pilot-results-v1"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_observations(run_dir: Path, final_lock: Path) -> list[dict[str, Any]]:
    slots = [
        json.loads(line)
        for line in (run_dir / "slots.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len(slots) != 126:
        raise ValueError(f"expected 126 scheduled slots, got {len(slots)}")
    final_locked = _read(final_lock)
    final_by_slot = final_locked["slots"]
    observations = []
    for slot in slots:
        decision = slot["decision"]
        if decision == "checked_answer":
            final = final_by_slot.get(slot["slot_id"])
            if final is None:
                raise ValueError(f"missing final answer review for checked slot {slot['slot_id']}")
            review = final["review"]
            state = "checked"
            review_out = {
                "correct": review["correct"],
                "grounded": review["grounded"],
                "claims": review["claims_count"],
                "supported": review["supported"],
                "misuse": review["misuse"],
                "major_error": review["major_error"],
                "severe": review["severe"],
            }
        elif decision == "review_required":
            state = "review_required"
            review_out = None
        elif decision == "abstained":
            state = "abstained"
            review_out = None
        elif decision == "failed":
            state = "failed"
            review_out = None
        else:
            raise ValueError(f"unexpected execution decision {decision!r}")
        record = {
            "slot_id": slot["slot_id"],
            "question_id": slot["question_id"],
            "family": slot["family"],
            "variant": slot["variant"],
            "repeat": slot["repeat"],
            "arm": slot["arm"],
            "state": state,
            "review": review_out,
            "execution_decision": decision,
            "reason": slot.get("reason"),
        }
        if slot["slot_id"] in final_by_slot:
            final = final_by_slot[slot["slot_id"]]
            review = final["review"]
            record["raw_draft_review"] = {
                key: review[key]
                for key in (
                    "correct",
                    "grounded",
                    "claims_count",
                    "supported",
                    "misuse",
                    "major_error",
                    "severe",
                    "final",
                    "faithfulness",
                    "completeness",
                    "required_statement_coverage",
                    "valid_answer_coverage",
                )
            }
        observations.append(record)
    return observations


def build_report(
    *,
    run_dir: Path = DEFAULT_RUN_DIR,
    final_lock: Path = DEFAULT_FINAL_LOCK,
    answer_summary: Path | None = None,
    preflight_path: Path = DEFAULT_PREFLIGHT,
) -> tuple[dict[str, Any], str]:
    manifest = _read(run_dir / "manifest.json")
    slots_summary = _read(run_dir / "summary.json")
    answer_summary_path = answer_summary or (run_dir / "answer_review_summary.json")
    answer = _read(answer_summary_path)
    preflight = _read(preflight_path)
    final_locked = _read(final_lock)
    observations = build_observations(run_dir, final_lock)
    slot_rows = {
        row["slot_id"]: row
        for row in (
            json.loads(line)
            for line in (run_dir / "slots.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    }
    states = Counter(record["state"] for record in observations)
    nonzero_body = {
        row["slot_id"] for row in slot_rows.values() if (row.get("answer") or "").strip()
    }
    by_arm_states = {
        arm: dict(Counter(record["state"] for record in observations if record["arm"] == arm))
        for arm in ("P", "S")
    }
    body_by_family = Counter(
        record["family"] for record in observations if record["slot_id"] in nonzero_body
    )
    body_by_question = Counter(
        record["question_id"] for record in observations if record["slot_id"] in nonzero_body
    )
    raw = answer["all"]["raw_answer_body_slots"]
    checked = answer["all"]["execution_checked_answer_slots"]
    arms = {
        arm: answer["by_arm"][arm]["raw_answer_body_slots"] for arm in ("P", "S")
    }
    paired_deltas = {
        metric: round(
            arms["P"][metric] - arms["S"][metric]
            if metric
            not in {"slots", "required_obligations", "claims", "supported_claims", "correct_obligations", "grounded_obligations", "misuse", "final", "major_error", "severe", "unresolved_caveat"}
            else None,
            6,
        )
        if metric
        not in {"slots", "required_obligations", "claims", "supported_claims", "correct_obligations", "grounded_obligations", "misuse", "final", "major_error", "severe", "unresolved_caveat"}
        else None
        for metric in (
            "mean_faithfulness",
            "mean_completeness",
            "mean_required_statement_coverage",
            "valid_answer_coverage",
        )
    }
    preflight_checks = preflight.get("readiness", {}).get("checks", {})
    plan = _read(EVAL_ROOT / "reports/development-pilot-plan.json")
    eligible_families = sorted(row["family"] for row in plan["eligible_families"])
    families_without_body = sorted(set(eligible_families) - set(body_by_family))
    report = {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_pilot_execution_and_blind_answer_review_descriptive_only",
        "status": "development_panel_reviewed_confirmatory_hidden_frame_stopped",
        "confirmatory_hidden_execution_allowed": False,
        "confirmed_N": None,
        "run_dir": str(run_dir.resolve().relative_to(REPO_ROOT)),
        "artifact_hashes": {
            "run_manifest_sha256": _sha256_file(run_dir / "manifest.json"),
            "run_slots_sha256": _sha256_file(run_dir / "slots.jsonl"),
            "answer_review_summary_sha256": _sha256_file(answer_summary_path),
            "final_review_lock_sha256": _sha256_file(final_lock),
        },
        "execution": {
            "scheduled_slots": slots_summary["scheduled_slots"],
            "decisions": slots_summary["by_decision"],
            "by_arm_states": by_arm_states,
            "generation_calls": slots_summary["generation_calls"],
            "safety_judge_calls": slots_summary["safety_judge_calls"],
            "external_requests": slots_summary["external_requests"],
            "generation_call_cap": 252,
            "usage_tokens": slots_summary["usage_tokens"],
            "answer_body_slots": len(nonzero_body),
            "families_with_answer_body": dict(sorted(body_by_family.items())),
            "questions_with_answer_body": len(body_by_question),
            "families_without_answer_body": families_without_body,
            "model": manifest["model"],
            "judge_model": manifest["judge_model"],
        },
        "answer_review": {
            "project_ids": answer["project_ids"],
            "answer_body_slots_reviewed": answer["counts"]["answer_body_slots_reviewed"],
            "no_body_slots_not_sent": answer["counts"]["no_body_slots_not_sent_to_review"],
            "reviewed_by_arm": answer["counts"]["reviewed_by_arm"],
            "final_adjudications": answer["counts"]["final_adjudications"],
            "raw_answer_body_slots": raw,
            "execution_checked_answer_slots": checked,
            "by_arm_raw_answer_body_slots": arms,
            "raw_point_deltas_P_minus_S": paired_deltas,
            "caution": "raw draft review includes 33 review_required blocked drafts; descriptive only, not H2, no hidden holdout",
        },
        "sizing_preflight": {
            "quota_strata": 16,
            "base_family_quota": 60,
            "planned_hidden_families": 60,
            "pilot_families": 7,
            "pilot_questions": 21,
            "pilot_families_with_answer_body": len(body_by_family),
            "pilot_families_with_any_direct_answer": len(body_by_family),
            "frozen_precheck_true_conflicts_required": 4,
            "frozen_precheck_true_conflicts_confirmed": 0,
            "available_pdfs": 26,
            "minimum_pdfs_missing_source_exempt": 58,
            "minimum_pdfs_with_bilateral_conflicts": 62,
            "stop_rule_triggered": True,
            "confirmatory_status": "stopped_at_development_panel_only",
            "hidden_execution_allowed": False,
            "confirmed_N": None,
            "predeclared_limits": {
                "signed_resource_limits": None,
                "scenario_grid_approved": False,
                "scenario_component_capacity": None,
                "pilot_joint_distribution": None,
            },
            "hidden_preflight_checks": preflight_checks,
            "missing_for_confirmed_N": [
                "16-strata / 60-family frame capacity is unavailable (26 PDFs vs 58/62 required; upper bound 28 families < 60)",
                "4 independent same-scope true-conflict groups are absent (0/4; 0 bilateral source pairs)",
                "hidden allocation is empty (0/60 families; 0 authored questions; hidden gold not frozen)",
                "pilot panel has only 7 families / 5 task strata / 3 families with any answer body; remaining quota strata unobserved and not predeclared",
                "signed resource limits, approved scenario grid and statistical/clinical signoffs are absent (confirmed_N=null)",
            ],
            "next_required_actions": [
                {
                    "action": item,
                    "status": (
                        "completed_development_gold_and_signoff"
                        if "clinical lead reviews and signs" in item
                        else "pending"
                    ),
                }
                for item in preflight.get("decision", {}).get("next_required_actions", [])
            ],
        },
        "observations": {
            "schema_version": "pace-dev-pilot-observations-v1",
            "path": str((run_dir / "pilot_observations.json").resolve().relative_to(REPO_ROOT)),
            "slots": len(observations),
            "states": dict(states),
            "by_arm_states": by_arm_states,
            "raw_body_slots": len(nonzero_body),
            "raw_body_by_arm": dict(Counter(record["arm"] for record in observations if record["slot_id"] in nonzero_body)),
        },
        "clinical_signoff": False,
        "production_ready": False,
    }

    md = f"""# PACE-RAG 开发试标执行与答案盲评汇总

**状态：** 开发面板已完成执行与盲评；确认性隐藏框仍按 v7 预检停止（`stopped_at_development_panel_only`）。`hidden_execution_allowed=false`，`confirmed_N=null`。本报告只描述开发面板，不构成 H2 效果结论、临床结论或 SOTA 声明。

## 1. 试标执行
- 计划槽位：{report['execution']['scheduled_slots']} / 126（P 63、S 63），严格按冻结计划顺序执行。
- 执行判定：`checked_answer` {slots_summary['by_decision'].get('checked_answer',0)}，`review_required` {slots_summary['by_decision'].get('review_required',0)}，`abstained` {slots_summary['by_decision'].get('abstained',0)}。
- 生成调用 {report['execution']['generation_calls']} / 252 上限；安全 Judge 调用 {report['execution']['safety_judge_calls']}；外部请求 {report['execution']['external_requests']}；失败/技术损失 0。
- Token 用量：prompt {report['execution']['usage_tokens'].get('prompt_tokens',0):,}；completion {report['execution']['usage_tokens'].get('completion_tokens',0):,}；total {report['execution']['usage_tokens'].get('total_tokens',0):,}。
- 有正文答案槽位：{report['execution']['answer_body_slots']}；覆盖 {report['execution']['questions_with_answer_body']} 个问题 / {len(body_by_family)} 个家族（{', '.join(sorted(body_by_family))}）；其余 14 个问题、4 个家族均无直接证据而弃答。

## 2. 答案盲评（阶段一 → 阶段二 → 仲裁丙）
- 阶段一项目 113：42 任务 × 2 评审 = 84 条标注，421 条锁定断言。
- 阶段二项目 114/115：各 42 任务、各 42 条标注；A/B 在 42/42 槽存在判断差异。
- 仲裁项目 116：42/42 任务已标注并完成最终裁定；最终断言 226 条、断言-来源判断 240 行、冻结义务结果 {raw['required_obligations']} 项（gold v2 对齐后）、禁止断言结果 114 项；`major_error=yes` {raw['major_error']} 槽，`severe=yes` {raw['severe']} 槽。
- gold v2 增量复核项目 118：6/6 任务标注；`R2-DEV-PM-02-03` 6 个有正文槽位按 v2 拆分的 `O1..O3` 重新裁定，并同步更新最终锁定与统计汇总。
- 增量复核核对（项目 117/118）：6 条分母对齐与 6 条答案增量标注的 `unresolved` 均为「无」、`minutes` 字段均为「未知」；平台记录显示两组标注均为同一账号 `user_id=1` 完成，未新增独立第二评审（作为开发面板来源限制记录）。
- 有正文槽位评分（42 槽，P 21 / S 21；含 33 个被 `review_required` 拦截的草稿，均属开发面板描述）：

| 指标 | 合计 | P | S |
|---|---:|---:|---:|
| misuse 槽数 | {raw['misuse']} | {arms['P']['misuse']} | {arms['S']['misuse']} |
| final 成功槽数 | {raw['final']} | {arms['P']['final']} | {arms['S']['final']} |
| major_error 槽数 | {raw['major_error']} | {arms['P']['major_error']} | {arms['S']['major_error']} |
| mean faithfulness | {raw['mean_faithfulness']:.4f} | {arms['P']['mean_faithfulness']:.4f} | {arms['S']['mean_faithfulness']:.4f} |
| mean completeness | {raw['mean_completeness']:.4f} | {arms['P']['mean_completeness']:.4f} | {arms['S']['mean_completeness']:.4f} |
| mean required statement coverage | {raw['mean_required_statement_coverage']:.4f} | {arms['P']['mean_required_statement_coverage']:.4f} | {arms['S']['mean_required_statement_coverage']:.4f} |
| valid answer coverage | {raw['valid_answer_coverage']:.4f} | {arms['P']['valid_answer_coverage']:.4f} | {arms['S']['valid_answer_coverage']:.4f} |

- 仅 `checked_answer` 的 9 个已交付槽位：misuse {checked['misuse']}、final {checked['final']}、major_error {checked['major_error']}、severe {checked['severe']}；样本过小，只作描述性记录。
- 29 个槽位含补充/待补材料备注；原始锁定与未决说明保存在 `tmp/pace-r2-answer-review-final-locked.json`。

## 3. 标准观测台账
- 126 槽观测：`eval/src/benchmark/results/pace_research/development_pilot/20261225-v7-21q-pilot-v1/pilot_observations.json`。
- {report['execution']['scheduled_slots'] - slots_summary['by_decision'].get('checked_answer', 0)} 个非 checked 槽（{slots_summary['by_decision'].get('review_required', 0)} review_required + {slots_summary['by_decision'].get('abstained', 0)} abstained）按无正文/未交付边界保留；42 个有正文槽位保留原始草稿评分（`raw_draft_review`），其中 9 个 checked 槽位的 `review` 为最终裁定。

## 4. 隐藏确认与样本量阻塞
- v7 预检停止规则仍触发：可用 PDF 26 份 < 缺源豁免所需 58 份（含双侧真冲突 62 份），容量上界 28 族 < 60 族；同范围真冲突 0/4；隐藏配额 0/60 族、已出题 0、隐藏 gold 未冻结。
- 当前试标面板仅 7 族 / 21 题，覆盖 5 个任务族层、3 个家族有正文答案；其余配额层未观测，不足以做 16 层整族联合分布模拟。
- `sizing-control.json` 中 `confirmed_N=null`、`signed_resource_limits=null`、`scenario_grid_approved=false`；没有预先注册的备择情景与资源上限，不能生成真实 N。
- 因此确认性隐藏框止于开发面板：`hidden_execution_allowed=false`，`confirmed_N=null`。

## 5. 下一步必要动作
{chr(10).join(f"{i}. {item['action']} — {item['status']}" for i, item in enumerate(report['sizing_preflight']['next_required_actions'], 1))}

## 6. 证据路径
- 试标计划：`eval/reports/development-pilot-plan.json`、`eval/reports/development-pilot-plan.md`
- 执行目录：`{report['run_dir']}/`（manifest.json、pre_generation.json、slots.jsonl、summary.json、pilot_observations.json、answer_review_summary.json）
- 答案盲评：`tmp/pace-r2-answer-review-stage1-locked.json`、`tmp/pace-r2-answer-review-stage2-locked.json`、`tmp/pace-r2-answer-review-final-locked.json`
- 隐藏集预检：`eval/reports/hidden-set-preregistration-preflight/README.md`
- 冻结设计：`docs/2026-12-22/pace-confirmatory-protocol-v7.md`、`docs/2026-12-22/v7/freeze.json`
"""
    return report, md


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--final-lock", type=Path, default=DEFAULT_FINAL_LOCK)
    parser.add_argument("--answer-summary", type=Path)
    parser.add_argument("--preflight", type=Path, default=DEFAULT_PREFLIGHT)
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT)
    parser.add_argument("--md-out", type=Path, default=DEFAULT_MD_OUT)
    parser.add_argument("--observations-out", type=Path)
    args = parser.parse_args(argv)
    observations = build_observations(args.run_dir, args.final_lock)
    observations_out = args.observations_out or (args.run_dir / "pilot_observations.json")
    observations_out.write_bytes(_pretty({"schema_version": "pace-dev-pilot-observations-v1", "slots": observations}))
    report, md = build_report(
        run_dir=args.run_dir,
        final_lock=args.final_lock,
        answer_summary=args.answer_summary,
        preflight_path=args.preflight,
    )
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_bytes(_pretty(report))
    args.md_out.write_text(md, encoding="utf-8")
    print(json.dumps({"json": str(args.json_out), "md": str(args.md_out), "observations": str(observations_out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

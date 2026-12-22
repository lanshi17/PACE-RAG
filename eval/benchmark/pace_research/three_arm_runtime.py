"""三臂运行时（A00 / A11 / S_mmr）：共用生成器、prompt、评分配置；B 与来源限额显式传参。

- 上下文只选取一次（每题每臂），所有重复与评分使用同一 ``contexts`` 对象。
- 生成与评分通过注入的 ``generate`` / ``score`` 调用；真实实现由调用方提供，本模块不触网。
- 每个 (题, 臂, 重复) 独立调用生成与评分，结果以该三元组为键存放，重复间不共享缓存。
- required Judge 失败计为单元失败（``judge_failed``），不计分、不以 0 代替，并单独计数。
- 生成失败计为 ``generation_failed``；两类失败均进入报告，不静默丢弃。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

from benchmark.pace_research.arm_contexts import (
    ARMS_THREE,
    build_arm_contexts,
    validate_render_report,
    render_arm_report,
)

GenerateFn = Callable[[Any, list[dict[str, Any]], str], Awaitable[str]]
ScoreFn = Callable[[Any, str, list[dict[str, Any]], str], Any]


async def run_three_arm(
    *,
    questions: Sequence[Any],
    fused_rows_by_q: Mapping[str, Sequence[dict[str, Any]]],
    verdict_of_by_q: Mapping[str, Callable[[dict[str, Any]], Any]],
    anchor_text: Mapping[int, str],
    vectors: Mapping[int, Sequence[float]],
    token_budget: int,
    k: int,
    max_per_source: int,
    repeats: int,
    generate: GenerateFn,
    score: ScoreFn,
    should_stop: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    if repeats <= 0:
        raise ValueError(f"repeats 必须为正整数，得到 {repeats}")

    per_question: list[dict[str, Any]] = []
    failures = {arm: {"generation_failed": 0, "judge_failed": 0} for arm in ARMS_THREE}
    scores: dict[str, dict[str, list[float]]] = {arm: {} for arm in ARMS_THREE}

    stopped = False
    for question in questions:
        qid = question.question_id
        fused = fused_rows_by_q.get(qid)
        if fused is None:
            raise ValueError(f"题 {qid} 缺少融合候选")
        verdict_of = verdict_of_by_q[qid]

        built = {
            arm: build_arm_contexts(
                fused,
                arm=arm,
                k=k,
                max_per_source=max_per_source,
                token_budget=token_budget,
                anchor_text=anchor_text,
                verdict_of=verdict_of,
                vectors=vectors if arm == "S_mmr" else None,
            )
            for arm in ARMS_THREE
        }
        renders: dict[str, dict[str, Any]] = {}
        for arm in ARMS_THREE:
            report = render_arm_report(question, built[arm]["contexts"], token_budget=token_budget)
            try:
                validate_render_report(report, label=f"题 {qid} 臂 {arm}", token_budget=token_budget)
            except ValueError as exc:
                raise ValueError(f"{exc}(材料渲染函数或装包规则已变更)") from exc
            renders[arm] = report
        q_entry: dict[str, Any] = {
            "question_id": qid,
            "render": renders,
            "runs": {},
        }

        for arm in ARMS_THREE:
            if stopped:
                break
            contexts = built[arm]["contexts"]
            for repeat in range(repeats):
                if should_stop is not None and should_stop():
                    stopped = True
                    break
                run_key = f"repeat_{repeat}"
                run_id = f"{qid}|{arm}|{repeat}"
                try:
                    answer = await generate(question, contexts, run_id)
                except Exception as exc:  # noqa: BLE001 - 记录失败类型，不吞掉
                    failures[arm]["generation_failed"] += 1
                    q_entry["runs"].setdefault(arm, {})[run_key] = {"status": "generation_failed", "error": repr(exc)}
                    continue
                try:
                    result = score(question, answer, contexts, run_id)
                except Exception as exc:  # noqa: BLE001 - required Judge 失败 = 单元失败;答案保留供审计
                    failures[arm]["judge_failed"] += 1
                    q_entry["runs"].setdefault(arm, {})[run_key] = {
                        "status": "judge_failed",
                        "error": repr(exc),
                        "answer": answer,
                        "context_anchor_ids": [c["anchor_id"] for c in contexts],
                    }
                    continue
                final = float(result.final_score)
                scores[arm].setdefault(qid, []).append(final)
                record: dict[str, Any] = {
                    "status": "ok",
                    "final_score": final,
                    "answer": answer,
                    "context_anchor_ids": [c["anchor_id"] for c in contexts],
                }
                detail = getattr(result, "_smoke_detail", None)
                if detail is not None:
                    record["score_detail"] = detail
                q_entry["runs"].setdefault(arm, {})[run_key] = record
        per_question.append(q_entry)
        if stopped:
            break

    # 阻断后补齐未发送单元:not_started,保证逐单元记录完整。
    seen = {q["question_id"] for q in per_question}
    for question in questions:
        if question.question_id not in seen and stopped:
            per_question.append(
                {
                    "question_id": question.question_id,
                    "render": {},
                    "runs": {
                        arm: {f"repeat_{r}": {"status": "not_started"} for r in range(repeats)}
                        for arm in ARMS_THREE
                    },
                }
            )
    for q_entry in per_question:
        for arm in ARMS_THREE:
            runs = q_entry["runs"].setdefault(arm, {})
            for r in range(repeats):
                runs.setdefault(f"repeat_{r}", {"status": "not_started"})

    summary = {
        arm: {
            "n_questions_scored": len(scores[arm]),
            "n_scored_units": sum(len(v) for v in scores[arm].values()),
            "mean_final_score_per_question": (
                round(sum(sum(v) / len(v) for v in scores[arm].values()) / len(scores[arm]), 6)
                if scores[arm]
                else None
            ),
            **failures[arm],
        }
        for arm in ARMS_THREE
    }
    return {
        "protocol": {
            "token_budget": token_budget,
            "k": k,
            "max_per_source": max_per_source,
            "repeats": repeats,
            "arms": list(ARMS_THREE),
            "judge_mode": "required",
        },
        "summary": summary,
        "per_question": per_question,
    }

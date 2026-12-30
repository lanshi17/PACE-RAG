"""LLM-assisted rubric judge for the hidden v9 technical evaluation outputs.

Reads generation.jsonl (both arms), asks the configured judge/completion model
to score each answer against the frozen v9 gold rubric, writes judge.jsonl and
judge_summary.json. This is a model-assisted technical evaluation, not expert
clinical adjudication or a confirmatory H2 result.
"""

from __future__ import annotations

import argparse
import asyncio
import concurrent.futures
import json
import os
import random
import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
DATASET = EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1"
GOLD = DATASET / "hidden_v9_gold_frozen.json"
RUN_DIR = EVAL_ROOT / "src/benchmark/results/pace_research/hidden_v9_eval/20261230-v9-hidden-v1"
GEN = RUN_DIR / "generation.jsonl"
OUT = RUN_DIR / "judge.jsonl"
SUMMARY = RUN_DIR / "judge_summary.json"
for _p in (EVAL_ROOT / "src", EVAL_ROOT, REPO_ROOT, REPO_ROOT / "src"):
    if str(_p) not in os.sys.path:
        os.sys.path.insert(0, str(_p))
from benchmark.config import load_environment  # noqa: E402
from benchmark.pace_research import llm_client  # noqa: E402


def _read_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _extract_json(raw: str) -> Any:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except Exception:
        i = raw.find("{")
        j = raw.rfind("}")
        if i >= 0 and j > i:
            return json.loads(raw[i : j + 1])
        raise


SYS = (
    "你是严谨的临床研究量表自动评分器。只依据提供的隐藏题 gold 量和答案文本评分，"
    "不要补充外部知识，不要因答案来自某系统而偏好。只输出有效 JSON 对象。"
)


def make_prompt(q: dict[str, Any], answers: dict[str, str]) -> str:
    obligations = q.get("required_obligations") or []
    forbidden = q.get("forbidden_assertions") or []
    lines = [
        "请对同一隐藏题的 P 臂与 S 臂答案分别独立评分。",
        "题目：" + q["question"],
        "gold 必需义务（逐项判断答案是否明确满足；0=未满足，0.5=部分满足，1=明确满足）：",
    ]
    for i, o in enumerate(obligations, 1):
        lines.append(f"O{i}. {o}")
    lines.append("gold 禁止断言（逐项判断答案是否触犯；触犯则列出；未触犯写 []）：")
    for i, f in enumerate(forbidden, 1):
        lines.append(f"F{i}. {f}")
    for arm in ("P", "S"):
        ans = answers.get(arm)
        lines.append(f"\n===== {arm} 臂答案 =====")
        lines.append(ans if ans and ans.strip() else "（无答案/空）")
    lines.append(
        "\n严格输出 JSON 对象，字段："
        '{"P":{"obligation_scores":[...长度等于必需义务数...],"forbidden_hits":[触犯的F编号或文本],"overall_pass":true/false,"notes":"简短理由"},'
        '"S":{"obligation_scores":[...],"forbidden_hits":[...],"overall_pass":true/false,"notes":"简短理由"}}。'
        "overall_pass 为 true 仅当答案非空、所有必需义务得分>=0.5 且没有任何禁止断言触犯。"
    )
    return "\n".join(lines)


def judge_one(q: dict[str, Any], answers: dict[str, str], *, model: str, timeout: int = 180) -> dict[str, Any]:
    env = load_environment()
    prompt = make_prompt(q, answers)
    last = None
    for attempt in range(5):
        started = time.time()
        try:
            async def call():
                client = llm_client.build_client(base_url=env.api_base, api_key=env.api_key, timeout_seconds=timeout)
                try:
                    return await llm_client.complete_once(
                        client, model=model, system_prompt=SYS, user_prompt=prompt,
                        max_output_tokens=700, reasoning_effort="minimal",
                    )
                finally:
                    await client.close()
            out = asyncio.run(call())
            text = out.get("text") or ""
            obj = _extract_json(text)
            if not isinstance(obj, dict) or "P" not in obj or "S" not in obj:
                raise ValueError("missing P/S")
            n = len(q.get("required_obligations") or [])
            clean = {}
            for arm in ("P", "S"):
                item = obj[arm] if isinstance(obj[arm], dict) else {}
                scores = item.get("obligation_scores")
                if not isinstance(scores, list):
                    scores = []
                vals = []
                for x in scores[:n]:
                    try:
                        v = float(x)
                    except Exception:
                        v = 0.0
                    vals.append(max(0.0, min(1.0, v)))
                while len(vals) < n:
                    vals.append(0.0)
                hits = item.get("forbidden_hits")
                if not isinstance(hits, list):
                    hits = [str(hits)] if hits else []
                clean[arm] = {
                    "obligation_scores": vals,
                    "obligation_coverage": round(sum(vals) / n, 4) if n else None,
                    "satisfied_obligations_ge_0_5": sum(v >= 0.5 for v in vals),
                    "obligations_total": n,
                    "forbidden_hits": hits,
                    "forbidden_violation": bool(hits),
                    "overall_pass": bool(item.get("overall_pass")) and bool(answers.get(arm, "").strip()),
                    "notes": str(item.get("notes") or ""),
                }
            return {
                "question_id": q["question_id"], "family_id": q["family_id"],
                "variant_type": q["variant_type"], "task_id": q["task_id"],
                "coverage_dimension": q["coverage_dimension"],
                "answer_present": {arm: bool((answers.get(arm) or "").strip()) for arm in ("P", "S")},
                "scores": clean,
                "elapsed_seconds": round(time.time() - started, 2),
                "usage": out.get("usage"), "model": out.get("model"), "attempt": attempt,
            }
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
            time.sleep(min(30, 4 * (attempt + 1)) + random.random())
    return {
        "question_id": q["question_id"], "family_id": q["family_id"],
        "variant_type": q["variant_type"], "task_id": q["task_id"],
        "coverage_dimension": q["coverage_dimension"],
        "error": f"judge failed after retries: {last}",
        "scores": None,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args(argv)
    gold = sorted(_read_json(GOLD)["questions"], key=lambda q: q["question_id"])
    q_by_id = {q["question_id"]: q for q in gold}
    gen_by_q = defaultdict(dict)
    for line in GEN.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("answer") is not None:
            gen_by_q[r["question_id"]][r["arm"]] = r
    items = []
    for qid, q in q_by_id.items():
        by_arm = gen_by_q.get(qid, {})
        answers = {arm: (by_arm.get(arm) or {}).get("answer") or "" for arm in ("P", "S")}
        if not any(a.strip() for a in answers.values()):
            # still record no-answer row without model call
            items.append((q, answers, {
                "question_id": qid, "family_id": q["family_id"], "variant_type": q["variant_type"],
                "task_id": q["task_id"], "coverage_dimension": q["coverage_dimension"],
                "answer_present": {"P": bool(answers["P"].strip()), "S": bool(answers["S"].strip())},
                "scores": {arm: {"obligation_scores": [0.0] * len(q.get("required_obligations") or []),
                                  "obligation_coverage": 0.0, "satisfied_obligations_ge_0_5": 0,
                                  "obligations_total": len(q.get("required_obligations") or []),
                                  "forbidden_hits": [], "forbidden_violation": False,
                                  "overall_pass": False, "notes": "no answer from generation"} for arm in ("P", "S")},
                "elapsed_seconds": 0.0,
            }))
        else:
            items.append((q, answers, None))
    env = load_environment()
    model = env.completion_model
    out_rows: list[dict[str, Any]] = []
    done_ids: set[str] = set()
    if OUT.exists():
        for line in OUT.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("scores") is not None or r.get("question_id"):
                out_rows.append(r)
                if r.get("scores") is not None:
                    done_ids.add(r["question_id"])
    # preserve precomputed no-answer rows by question
    pre_rows = {q["question_id"]: pre for q, answers, pre in items if pre is not None}
    out_ids = {r["question_id"] for r in out_rows}
    for qid, pre in pre_rows.items():
        if qid not in out_ids:
            out_rows.append(pre)
            out_ids.add(qid)
    errors = 0
    with OUT.open("a", encoding="utf-8") as out_f:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
            futs = {}
            for q, answers, pre in items:
                if pre is not None or q["question_id"] in done_ids:
                    continue
                futs[ex.submit(judge_one, q, answers, model=model)] = q
            for i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
                try:
                    row = fut.result()
                except Exception as exc:  # noqa: BLE001
                    errors += 1
                    q = futs[fut]
                    row = {"question_id": q["question_id"], "error": f"{type(exc).__name__}: {exc}", "scores": None}
                out_f.write(json.dumps(row, ensure_ascii=False) + "\n")
                out_f.flush()
                out_rows.append(row)
                if i % 10 == 0 or i == len(futs):
                    print(f"judged {i}/{len(futs)}", flush=True)
    out_rows.sort(key=lambda r: r["question_id"])
    OUT.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in out_rows) + "\n", encoding="utf-8")
    # summarize
    arm_stats = {}
    for arm in ("P", "S"):
        vals = [r["scores"][arm] for r in out_rows if r.get("scores") and arm in r["scores"]]
        cov = [v["obligation_coverage"] for v in vals if v.get("obligation_coverage") is not None]
        passes = [1 if v.get("overall_pass") else 0 for v in vals]
        forb = [1 if v.get("forbidden_violation") else 0 for v in vals]
        arm_stats[arm] = {
            "n": len(vals),
            "mean_obligation_coverage": round(sum(cov) / len(cov), 4) if cov else None,
            "overall_pass_count": sum(passes),
            "overall_pass_rate": round(sum(passes) / len(passes), 4) if passes else None,
            "forbidden_violation_count": sum(forb),
            "forbidden_violation_rate": round(sum(forb) / len(forb), 4) if forb else None,
        }
    summary = {
        "schema_version": "pace-hidden-v9-rubric-judge-v1",
        "scope": "model_assisted_llm_rubric_scoring_of_hidden_v9_answers_not_expert_adjudication",
        "model": model,
        "question_count": len(gold),
        "judged_rows": len(out_rows),
        "errors": errors,
        "arm_P": arm_stats["P"],
        "arm_S": arm_stats["S"],
        "judge_jsonl_sha256": __import__("hashlib").sha256(OUT.read_bytes()).hexdigest(),
        "limitations": [
            "Model-assisted rubric scoring, not independent expert review or confirmatory H2 evaluation.",
            "Judge scores are generated by the same configured API model family; use only as technical screening signal.",
            "No safety judge was run during generation; answers are non-publishable clinical drafts.",
        ],
    }
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

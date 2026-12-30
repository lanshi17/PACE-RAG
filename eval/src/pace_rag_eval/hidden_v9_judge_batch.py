"""Batched LLM-assisted rubric judge for hidden v9 technical evaluation."""
from __future__ import annotations
import argparse, asyncio, concurrent.futures, hashlib, json, os, random, re, time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
import sys

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
GOLD = EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_v9_gold_frozen.json"
RUN_DIR = EVAL_ROOT / "src/benchmark/results/pace_research/hidden_v9_eval/20261230-v9-hidden-v1"
GEN = RUN_DIR / "generation.jsonl"
OUT = RUN_DIR / "judge.jsonl"
SUMMARY = RUN_DIR / "judge_summary.json"
for _p in (EVAL_ROOT / "src", EVAL_ROOT, REPO_ROOT, REPO_ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from benchmark.config import load_environment
from benchmark.pace_research import llm_client

SYS = ("你是严谨的临床研究量表自动评分器。逐题独立按 gold 量表评分，不补充外部知识，不偏好任一臂。"
       "只输出有效 JSON 对象，不要输出 Markdown 或解释文字。")

def extract_json(raw: str) -> Any:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except Exception:
        i, j = raw.find("{"), raw.rfind("}")
        if i >= 0 and j > i:
            return json.loads(raw[i:j+1])
        raise

def make_prompt(items: list[tuple[dict[str, Any], dict[str, str]]]) -> str:
    lines = ["请对下列每题分别评分 P 臂与 S 臂答案。逐项判断 gold 必需义务是否满足（0/0.5/1）以及是否触犯禁止断言。"]
    for q, answers in items:
        qid = q["question_id"]
        lines.append(f"\n##### QUESTION {qid}")
        lines.append("题目：" + q["question"])
        lines.append("必需义务：")
        for i, o in enumerate(q.get("required_obligations") or [], 1):
            lines.append(f"O{i}. {o}")
        lines.append("禁止断言：")
        for i, f in enumerate(q.get("forbidden_assertions") or [], 1):
            lines.append(f"F{i}. {f}")
        for arm in ("P", "S"):
            lines.append(f"--- {qid} {arm} 臂答案 ---")
            lines.append(answers.get(arm) or "（无答案/空）")
    lines.append("\n严格输出 JSON 对象，键为各 question_id；每个值含 P、S 两对象："
                 '{"P":{"obligation_scores":[...],"forbidden_hits":[...],"overall_pass":true/false,"notes":"简短理由"},'
                 '"S":{...}}。overall_pass 仅在答案非空、所有必需义务>=0.5 且无禁止触犯时为 true。')
    return "\n".join(lines)

def validate_score(q: dict[str, Any], item: Any, answer: str) -> dict[str, Any]:
    n = len(q.get("required_obligations") or [])
    if not isinstance(item, dict):
        item = {}
    scores = item.get("obligation_scores") if isinstance(item.get("obligation_scores"), list) else []
    vals = []
    for x in scores[:n]:
        try: v = float(x)
        except Exception: v = 0.0
        vals.append(max(0.0, min(1.0, v)))
    while len(vals) < n: vals.append(0.0)
    hits = item.get("forbidden_hits")
    if not isinstance(hits, list): hits = [str(hits)] if hits else []
    return {
        "obligation_scores": vals,
        "obligation_coverage": round(sum(vals)/n, 4) if n else None,
        "satisfied_obligations_ge_0_5": sum(v >= 0.5 for v in vals),
        "obligations_total": n,
        "forbidden_hits": hits,
        "forbidden_violation": bool(hits),
        "overall_pass": bool(item.get("overall_pass")) and bool((answer or "").strip()),
        "notes": str(item.get("notes") or ""),
    }

def judge_batch(batch: list[tuple[dict[str, Any], dict[str, str]]], *, model: str, timeout: int = 240) -> list[dict[str, Any]]:
    env = load_environment()
    prompt = make_prompt(batch)
    last = None
    for attempt in range(5):
        started = time.time()
        try:
            async def call():
                client = llm_client.build_client(base_url=env.api_base, api_key=env.api_key, timeout_seconds=timeout)
                try:
                    return await llm_client.complete_once(
                        client, model=model, system_prompt=SYS, user_prompt=prompt,
                        max_output_tokens=2000, reasoning_effort="low",
                    )
                finally:
                    await client.close()
            out = asyncio.run(call())
            obj = extract_json(out.get("text") or "")
            if not isinstance(obj, dict):
                raise ValueError("not object")
            rows = []
            for q, answers in batch:
                qid = q["question_id"]
                ent = obj.get(qid)
                if not isinstance(ent, dict):
                    # try stripping possible suffix mismatch
                    match = [v for k, v in obj.items() if str(k).startswith(qid)]
                    ent = match[0] if match else {}
                rows.append({
                    "question_id": qid, "family_id": q["family_id"], "variant_type": q["variant_type"],
                    "task_id": q["task_id"], "coverage_dimension": q["coverage_dimension"],
                    "answer_present": {arm: bool((answers.get(arm) or "").strip()) for arm in ("P", "S")},
                    "scores": {arm: validate_score(q, ent.get(arm) if isinstance(ent, dict) else None, answers.get(arm, "")) for arm in ("P", "S")},
                    "elapsed_seconds": round(time.time() - started, 2),
                    "usage": out.get("usage"), "model": out.get("model"), "attempt": attempt,
                })
            return rows
        except Exception as exc:
            last = f"{type(exc).__name__}: {exc}"
            time.sleep(min(30, 4*(attempt+1)) + random.random())
    return [{"question_id": q["question_id"], "family_id": q["family_id"], "variant_type": q["variant_type"],
             "task_id": q["task_id"], "coverage_dimension": q["coverage_dimension"],
             "scores": None, "error": f"batch judge failed: {last}"} for q, _ in batch]

def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--batch-size", type=int, default=5)
    args = ap.parse_args(argv)
    gold = sorted(json.loads(GOLD.read_text(encoding="utf-8"))["questions"], key=lambda q: q["question_id"])
    q_by_id = {q["question_id"]: q for q in gold}
    gen_by_q = defaultdict(dict)
    for line in GEN.read_text(encoding="utf-8").splitlines():
        if not line.strip(): continue
        r = json.loads(line)
        if r.get("answer") is not None:
            gen_by_q[r["question_id"]][r["arm"]] = r.get("answer") or ""
    rows = []
    if OUT.exists():
        for line in OUT.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if r.get("scores") is not None:
                    rows.append(r)
    done = {r["question_id"] for r in rows}
    # no-answer items
    todo = []
    for q in gold:
        qid = q["question_id"]
        if qid in done: continue
        answers = {arm: gen_by_q.get(qid, {}).get(arm) or "" for arm in ("P", "S")}
        if not any(a.strip() for a in answers.values()):
            rows.append({
                "question_id": qid, "family_id": q["family_id"], "variant_type": q["variant_type"],
                "task_id": q["task_id"], "coverage_dimension": q["coverage_dimension"],
                "answer_present": {"P": False, "S": False},
                "scores": {arm: validate_score(q, {}, "") for arm in ("P", "S")},
                "elapsed_seconds": 0.0,
            })
            done.add(qid)
        else:
            todo.append((q, answers))
    model = load_environment().completion_model
    batches = [todo[i:i+args.batch_size] for i in range(0, len(todo), args.batch_size)]
    print("batches", len(batches), "remaining questions", len(todo), flush=True)
    with OUT.open("a", encoding="utf-8") as f:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
            futs = {ex.submit(judge_batch, b, model=model): i for i, b in enumerate(batches)}
            for k, fut in enumerate(concurrent.futures.as_completed(futs), 1):
                for r in fut.result():
                    f.write(json.dumps(r, ensure_ascii=False) + "\n"); f.flush()
                    rows.append(r)
                if k % 5 == 0 or k == len(batches):
                    print(f"batches {k}/{len(batches)} rows {len(rows)}", flush=True)
    rows.sort(key=lambda r: r["question_id"])
    OUT.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    stats = {}
    for arm in ("P", "S"):
        vals = [r["scores"][arm] for r in rows if r.get("scores") and arm in r["scores"]]
        cov = [v["obligation_coverage"] for v in vals if v.get("obligation_coverage") is not None]
        stats[arm] = {
            "n": len(vals),
            "mean_obligation_coverage": round(sum(cov)/len(cov), 4) if cov else None,
            "overall_pass_count": sum(1 for v in vals if v.get("overall_pass")),
            "overall_pass_rate": round(sum(1 for v in vals if v.get("overall_pass"))/len(vals), 4) if vals else None,
            "forbidden_violation_count": sum(1 for v in vals if v.get("forbidden_violation")),
            "forbidden_violation_rate": round(sum(1 for v in vals if v.get("forbidden_violation"))/len(vals), 4) if vals else None,
        }
    summary = {
        "schema_version": "pace-hidden-v9-rubric-judge-v1",
        "scope": "model_assisted_llm_rubric_scoring_of_hidden_v9_answers_not_expert_adjudication",
        "model": model, "question_count": len(gold), "judged_rows": len(rows),
        "arm_P": stats["P"], "arm_S": stats["S"],
        "judge_jsonl_sha256": hashlib.sha256(OUT.read_bytes()).hexdigest(),
        "limitations": [
            "Model-assisted rubric scoring, not independent expert review or confirmatory H2 evaluation.",
            "Judge scores are generated by the same configured API model family; use only as technical screening signal.",
            "Safety-judge status is recorded in generation.jsonl/generation_summary.json; this rubric judge is not a safety judge.",
        ],
    }
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

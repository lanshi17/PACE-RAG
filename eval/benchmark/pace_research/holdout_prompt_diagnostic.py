"""Gold-blind holdout prompt diagnostic on a shared local evidence context.

This isolates v24's numeric/boundary instruction from retrieval effects. It is
diagnostic only and is never mixed into the formal ReMe promotion gate.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import random
import sys
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from benchmark.datasets import dataset_path  # noqa: E402

from benchmark.config.environment import load_environment
from benchmark.pace_research.llm_client import build_client, complete_once
from benchmark.pace_research.paired_framework_run import _judge_answer_from_text, render_context
from benchmark.qa.judge import JudgeConfig, build_judge_messages
from benchmark.pace_research.evidence_budget import evidence_cost
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval.bm25 import Bm25Index
from prenatal_rag.evidence.pace_package import SYSTEM_PROMPTS

DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
STORE = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store"
QIDS = ("PU-L4-PRE001", "PU-L3-PRE007", "PU-L3-PRE010", "PU-L4-PRE003", "PU-L4-PRE005", "PU-L3-PRE012")
PROMPTS = ("pace-v22-verbatim-modality-boundary", "pace-v25-conflict-transparent-numeric-binding")
PROMPT_OVERRIDES = {
    "pace-v25-conflict-transparent-numeric-binding": (
        "当题目涉及两个指南、机构、版本或司法辖区的分歧时，不能隐藏实质分歧或虚构统一结论。"
        "分别标明每条建议的机构、版本和具体证据范围，说明证据强度与适用性差异，明确未决不确定性，"
        "并把个体化决定交由负责临床人员按适用的本地政策处理。\n"
    )
}


def _load_cases() -> dict[str, dict[str, Any]]:
    return {str(row["question_id"]): row for row in json.loads(DATASET.read_text(encoding="utf-8"))}


def _build_contexts(qids: tuple[str, ...]) -> dict[str, list[dict[str, str]]]:
    cases = _load_cases()
    with EvidenceStore(STORE, read_only=True) as store:
        chunks = {int(chunk.anchor_id): chunk for chunk in store.iter_chunks()}
        index = Bm25Index.from_store(store)
        contexts: dict[str, list[dict[str, str]]] = {}
        for qid in qids:
            hits = index.search(str(cases[qid]["question"]), k=16)
            selected: list[dict[str, str]] = []
            used = 0
            for hit in hits:
                chunk = chunks[int(hit.chunk_id)]
                text = str(chunk.text)
                cost = evidence_cost(text, str(chunk.source_id))
                if used + cost > 8192:
                    continue
                selected.append({"source_id": str(chunk.source_id), "text": text})
                used += cost
            contexts[qid] = selected
    return contexts


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


async def run(
    out_dir: Path,
    *,
    interval_seconds: float = 60.0,
    question_ids: tuple[str, ...] = QIDS,
    control_prompt: str = PROMPTS[0],
    candidate_prompt: str = PROMPTS[1],
) -> dict[str, Any]:
    load_environment()
    cases = _load_cases()
    contexts = _build_contexts(question_ids)
    out_dir.mkdir(parents=True, exist_ok=True)
    state_path = out_dir / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {"generation": {}, "judge": {}, "schedule_seed": 20261124}
    if "schedule" not in state:
        prompts = (control_prompt, candidate_prompt)
        schedule = [(qid, prompt) for qid in question_ids for prompt in prompts]
        random.Random(int(state["schedule_seed"])).shuffle(schedule)
        state["schedule"] = [[qid, prompt] for qid, prompt in schedule]
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n")
    client = build_client(base_url=os.environ["RAG_API_BASE"], api_key=os.environ["RAG_API_KEY"], timeout_seconds=180, observation=None)
    try:
        async def request(system_prompt: str, user_prompt: str, max_tokens: int) -> dict[str, Any]:
            while True:
                try:
                    return await complete_once(client, model="gpt-4.1-mini", system_prompt=system_prompt,
                                               user_prompt=user_prompt, max_output_tokens=max_tokens, reasoning_effort=None)
                except Exception:
                    await asyncio.sleep(180)

        ordered = [tuple(item) for item in state["schedule"]]
        for index, (qid, prompt) in enumerate(ordered):
            key = f"{qid}|{prompt}"
            if key in state["generation"]:
                continue
            if state["generation"]:
                await asyncio.sleep(interval_seconds)
            sys_prompt = PROMPT_OVERRIDES.get(prompt, "") + SYSTEM_PROMPTS[prompt]
            user_prompt = f"临床问题：{cases[qid]['question']}\n\n证据片段：\n{render_context(contexts[qid], version='common-evidence-v1')}"
            response = await request(sys_prompt, user_prompt, 1800)
            state["generation"][key] = {"question_id": qid, "prompt": prompt, "answer": response.get("text", ""),
                                        "response_model": response.get("response_model"), "request_id": response.get("request_id"),
                                        "usage": response.get("usage")}
            state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n")

        dataset = cases
        for index, (qid, prompt) in enumerate(ordered):
            key = f"{qid}|{prompt}"
            if key in state["judge"]:
                continue
            if state["judge"]:
                await asyncio.sleep(interval_seconds)
            answer = state["generation"][key]["answer"]
            judge_system, judge_user = build_judge_messages(
                question=dataset[qid]["question"], answer=answer,
                context=render_context(contexts[qid], version="common-evidence-v1"),
                gold_answer=str(dataset[qid].get("gold_answer", "")),
                must_have_statements=[str(x) for x in dataset[qid].get("must_have_statements", [])],
                config=JudgeConfig(max_output_tokens=4500, require_claim_quotes=False),
            )
            response = await request(judge_system, judge_user, 4500)
            row: dict[str, Any] = {"question_id": qid, "prompt": prompt, "response_model": response.get("response_model"),
                                   "request_id": response.get("request_id"), "status": "judge_contract_error"}
            try:
                row["score"] = _judge_answer_from_text(
                    str(response.get("text", "")), count=len(dataset[qid].get("must_have_statements", [])),
                    answer=answer, context=render_context(contexts[qid], version="common-evidence-v1"), require_quotes=False,
                )
                row["status"] = "scored"
            except Exception as exc:
                row["error"] = f"{type(exc).__name__}: {exc}"
            state["judge"][key] = row
            state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n")
    finally:
        await client.close()
    summary: dict[str, Any] = {"pairs": []}
    for qid in question_ids:
        control = state["judge"].get(f"{qid}|{control_prompt}", {})
        candidate = state["judge"].get(f"{qid}|{candidate_prompt}", {})
        if control.get("status") == "scored" and candidate.get("status") == "scored":
            a, b = control["score"]["scores"], candidate["score"]["scores"]
            summary["pairs"].append({
                "question_id": qid,
                "candidate_minus_control": {k: round(float(b[k]) - float(a[k]), 4) for k in a},
                "candidate_prompt": candidate_prompt,
                "control_prompt": control_prompt,
            })
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--interval-seconds", type=float, default=60.0)
    parser.add_argument("--question-ids", nargs="+", default=list(QIDS))
    parser.add_argument("--control-prompt", choices=sorted(SYSTEM_PROMPTS), default=PROMPTS[0])
    parser.add_argument("--candidate-prompt", choices=sorted(SYSTEM_PROMPTS), default=PROMPTS[1])
    args = parser.parse_args()
    print(json.dumps(asyncio.run(run(
        args.out_dir,
        interval_seconds=args.interval_seconds,
        question_ids=tuple(args.question_ids),
        control_prompt=args.control_prompt,
        candidate_prompt=args.candidate_prompt,
    )), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

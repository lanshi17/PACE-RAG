"""Run an isolated alternate-model Judge diagnostic on a frozen answer batch.

This is deliberately separate from ``paired_framework_run``: the alternate
model has no registered official price in this project and its scores must not
be mixed with the GPT-5 protocol.  Each request is sent exactly once, with a
caller-configured delay between request starts.  Usage is recorded; cost is
explicitly marked unknown.
"""
from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[4]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import asyncio
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

from benchmark.pace_research.llm_client import build_client, complete_once
from benchmark.pace_research.paired_framework_run import (
    _judge_answer_from_text,
    render_context,
)
from benchmark.pace_research.transport import ObservationSink
from benchmark.qa.judge import JudgeConfig, build_judge_messages

REPO = Path(__file__).resolve().parents[4]
DEFAULT_CASES = REPO / "eval/src/benchmark/results/pace_research/paired_framework/20261122-layout-table2-diagnostic-retry2/cases.jsonl"
DEFAULT_GENERATION = REPO / "eval/src/benchmark/results/pace_research/paired_framework/20261122-layout-table2-diagnostic-retry2/generation.jsonl"
DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scored = {(r["question_id"], r["system"]): r for r in rows if r.get("status") == "scored"}
    paired: dict[str, dict[str, float]] = {}
    for qid, system in sorted(scored):
        if system == "PACE" and (qid, "ReMe") in scored:
            p = scored[(qid, "PACE")]["score"]["scores"]
            r = scored[(qid, "ReMe")]["score"]["scores"]
            paired[qid] = {field: round(float(p[field]) - float(r[field]), 4)
                           for field in ("faithfulness", "answer_relevance", "completeness", "answer_correctness")}
            paired[qid]["four_axis_mean"] = round(sum(paired[qid].values()) / 4, 4)
    means = ({field: round(sum(v[field] for v in paired.values()) / len(paired), 4)
              for field in ("faithfulness", "answer_relevance", "completeness", "answer_correctness", "four_axis_mean")}
             if paired else None)
    return {
        "n_requests": len(rows),
        "n_scored": len(scored),
        "n_contract_errors": sum(r.get("status") == "judge_contract_error" for r in rows),
        "n_request_errors": sum(r.get("status") == "request_error" for r in rows),
        "n_complete_pairs": len(paired),
        "mean_pace_minus_reme": means if paired else None,
        "paired_differences": paired,
    }


async def run(*, cases_path: Path, generation_path: Path, dataset_path: Path,
              output_dir: Path, model: str, interval_seconds: float,
              max_output_tokens: int = 4500) -> dict[str, Any]:
    if interval_seconds < 600:
        raise ValueError("alternate Judge requires at least 600 seconds between requests")
    cases = {str(row["question_id"]): row for row in _read_jsonl(cases_path)}
    generations = {(str(row["question_id"]), str(row["system"])): row
                   for row in _read_jsonl(generation_path)}
    gold = {str(row["question_id"]): row for row in json.loads(Path(dataset_path).read_text(encoding="utf-8"))}
    targets = [(qid, system) for qid in cases for system in ("PACE", "ReMe")]
    output_dir.mkdir(parents=True, exist_ok=False)
    metadata = {
        "artifact": "isolated-alternate-judge-diagnostic",
        "status": "running",
        "model": model,
        "judge_prompt_protocol": "gpt5-four-axis-claims-plus-l4-safety-verbatim-quotes-v3 prompt, alternate model",
        "cases_sha256": _sha(cases_path),
        "generation_sha256": _sha(generation_path),
        "dataset_sha256": _sha(dataset_path),
        "interval_seconds": interval_seconds,
        "external_requests": 0,
        "cost_status": "unknown_no_registered_official_price",
        "mixing_policy": "not comparable with or merged into GPT-5 formal scores",
        "limitations": [
            "Exploratory LLM-as-Judge output, not expert adjudication.",
            "Alternate model and unknown relay billing prevent formal comparison with the GPT-5 protocol.",
            "Quote presence is contract validation only; it does not establish semantic entailment.",
        ],
    }
    (output_dir / "manifest.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    results: list[dict[str, Any]] = []
    sink = ObservationSink()
    client = build_client(base_url=os.environ["RAG_API_BASE"], api_key=os.environ["RAG_API_KEY"], timeout_seconds=180, observation=sink)
    last_start: float | None = None
    try:
        for qid, system in targets:
            if last_start is not None:
                await asyncio.sleep(max(0.0, interval_seconds - (time.monotonic() - last_start)))
            last_start = time.monotonic()
            case = cases[qid]
            answer_row = generations[(qid, system)]
            gold_row = gold[qid]
            config = JudgeConfig(max_output_tokens=max_output_tokens, require_claim_quotes=True)
            system_prompt, user_prompt = build_judge_messages(
                question=str(case["question"]),
                answer=str(answer_row["text"]),
                context=render_context(case["systems"][system], version="common-evidence-v1"),
                gold_answer=str(gold_row["gold_answer"]),
                must_have_statements=[str(v) for v in gold_row.get("must_have_statements", [])],
                config=config,
            )
            started = time.monotonic()
            row: dict[str, Any] = {
                "question_id": qid,
                "system": system,
                "model": model,
                "kind": "alternate_judge_answer",
                "messages_sha256": hashlib.sha256((system_prompt + "\n" + user_prompt).encode()).hexdigest(),
                "cost_status": "unknown",
            }
            try:
                call = await complete_once(client, model=model, system_prompt=system_prompt,
                                           user_prompt=user_prompt, max_output_tokens=max_output_tokens,
                                           text_format={"type": "json_object"})
                row.update({k: call.get(k) for k in ("request_id", "request_model", "response_model", "usage", "finish_reason")})
                row["elapsed_seconds"] = round(time.monotonic() - started, 3)
                row["raw_output"] = str(call.get("text", ""))
                try:
                    row["score"] = _judge_answer_from_text(
                        row["raw_output"], count=len(gold_row.get("must_have_statements", [])),
                        answer=str(answer_row["text"]),
                        context=render_context(case["systems"][system], version="common-evidence-v1"),
                        require_quotes=True,
                    )
                    row["status"] = "scored"
                except Exception as exc:
                    row["status"] = "judge_contract_error"
                    row["error"] = f"{type(exc).__name__}: {exc}"
            except Exception as exc:
                row["status"] = "request_error"
                row["error"] = f"{type(exc).__name__}: {exc}"
                row["elapsed_seconds"] = round(time.monotonic() - started, 3)
            results.append(row)
            metadata["external_requests"] += 1
            with (output_dir / "results.jsonl").open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
                handle.flush()
            if row["status"] == "request_error":
                break
    finally:
        await client.close()
    metadata["status"] = "completed" if len(results) == len(targets) else "aborted_on_request_error"
    metadata["summary"] = _summary(results)
    (output_dir / "manifest.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return metadata


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--generation", type=Path, default=DEFAULT_GENERATION)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--model", default="gpt-6-luna:stable")
    parser.add_argument("--interval-seconds", type=float, default=600.0)
    parser.add_argument("--max-output-tokens", type=int, default=4500)
    args = parser.parse_args()
    if args.interval_seconds < 600:
        raise SystemExit("interval must be at least 600 seconds")
    result = asyncio.run(run(cases_path=args.cases, generation_path=args.generation,
                             dataset_path=args.dataset, output_dir=args.output_dir,
                             model=args.model, interval_seconds=args.interval_seconds,
                             max_output_tokens=args.max_output_tokens))
    print(json.dumps({"status": result["status"], "external_requests": result["external_requests"],
                      "summary": result.get("summary")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

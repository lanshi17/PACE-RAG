"""Isolated same-model PACE/ReMe diagnostic for a relay substitute model.

This intentionally does not use the registered GPT-5 protocol or its ledger.
Both arms are generated and judged by the same alternate model, requests are
strictly serial, and relay units/cost are recorded as unknown to the formal
OpenAI-price ledger.  The output is exploratory evidence only.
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
import math
import os
import time
from pathlib import Path
from typing import Any

from benchmark.pace_research.llm_client import build_client, complete_once
from benchmark.pace_research.paired_framework_run import _judge_answer_from_text, render_context
from benchmark.qa.judge import JudgeConfig, build_judge_messages
from benchmark.pace_research.transport import ObservationSink

REPO = Path(__file__).resolve().parents[4]
DEFAULT_CASES = REPO / "eval/src/benchmark/results/pace_research/paired_framework/20261122-v16-relevance-preflight/cases.jsonl"
DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_IDS = ("PU-L1-004", "PU-L1-008", "PU-L1-009", "PU-L2-025")


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


async def run(*, cases_path: Path, dataset_path: Path, output_dir: Path,
              question_ids: tuple[str, ...], model: str, interval_seconds: float,
              pace_prompt_version: str = "pace-v16-branch-relevance-contract",
              seed_generation_path: Path | None = None,
              seed_initial_delay_seconds: float = 600.0) -> dict[str, Any]:
    if interval_seconds < 600:
        raise ValueError("alternate paired diagnostic requires interval >= 600 seconds")
    cases = {str(row["question_id"]): row for row in _jsonl(cases_path)}
    gold = {str(row["question_id"]): row for row in json.loads(Path(dataset_path).read_text())}
    if any(qid not in cases or qid not in gold for qid in question_ids):
        raise ValueError("question IDs are absent from cases or dataset")
    if not math.isfinite(float(seed_initial_delay_seconds)) or seed_initial_delay_seconds < 0:
        raise ValueError("seed initial delay must be finite and non-negative")
    prompts = {"PACE": pace_prompt_version, "ReMe": "pace-v2"}
    seeded: dict[tuple[str, str], dict[str, Any]] = {}
    seed_manifest = None
    seed_manifest_path: Path | None = None
    if seed_generation_path is not None:
        seed_generation_path = Path(seed_generation_path)
        seed_manifest_path = seed_generation_path.parent / "manifest.json"
        if not seed_manifest_path.is_file():
            raise ValueError("seed generation directory is missing its manifest")
        seed_manifest = json.loads(seed_manifest_path.read_text(encoding="utf-8"))
        if (seed_manifest.get("model") != model
                or seed_manifest.get("cases_sha256") != _sha(cases_path)
                or seed_manifest.get("dataset_sha256") != _sha(dataset_path)
                or seed_manifest.get("prompt_versions") != prompts):
            raise ValueError("seed manifest model, cases, dataset, or prompt bindings differ")
        render_messages = __import__("benchmark.pace_research.paired_framework_run", fromlist=["render_generation_messages"]).render_generation_messages
        for row in _jsonl(seed_generation_path):
            if row.get("kind") != "generate" or row.get("status") != "response_received":
                continue
            key = (str(row.get("question_id")), str(row.get("system")))
            if key[0] not in question_ids or key[1] not in {"PACE", "ReMe"}:
                continue
            system_prompt, user_prompt = render_messages(
                cases[key[0]]["question"], cases[key[0]]["systems"][key[1]], prompt_version=prompts[key[1]])
            expected_hash = hashlib.sha256((system_prompt + "\n" + user_prompt).encode()).hexdigest()
            if (row.get("model") != model or row.get("messages_sha256") != expected_hash
                    or row.get("finish_reason") != "completed" or not str(row.get("text", "")).strip()):
                raise ValueError(f"seed generation binding or completion state is invalid: {key}")
            if key in seeded:
                raise ValueError(f"duplicate reusable generation in seed results: {key}")
            seeded[key] = row
    output_dir.mkdir(parents=True, exist_ok=False)
    manifest: dict[str, Any] = {
        "artifact": "isolated-alternate-paired-diagnostic",
        "status": "running",
        "model": model,
        "question_ids": list(question_ids),
        "cases_sha256": _sha(cases_path),
        "dataset_sha256": _sha(dataset_path),
        "prompt_versions": prompts,
        "interval_seconds": interval_seconds,
        "external_requests": 0,
        "cost_status": "unknown_no_registered_official_price",
        "mixing_policy": "never merge with GPT-5 formal scores",
        "seed_generation_path": str(seed_generation_path) if seed_generation_path else None,
        "seed_generation_sha256": _sha(seed_generation_path) if seed_generation_path else None,
        "seed_manifest_sha256": _sha(seed_manifest_path) if seed_manifest_path else None,
        "reused_generation_count": len(seeded),
        "seed_initial_delay_seconds": float(seed_initial_delay_seconds) if seeded else 0.0,
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    answers: dict[tuple[str, str], str] = {key: str(row["text"]) for key, row in seeded.items()}
    client = build_client(base_url=os.environ["RAG_API_BASE"], api_key=os.environ["RAG_API_KEY"],
                          timeout_seconds=180, observation=ObservationSink())
    last_start: float | None = None

    async def request(*, kind: str, qid: str, system_name: str, system_prompt: str,
                      user_prompt: str, max_output_tokens: int) -> dict[str, Any]:
        nonlocal last_start
        if last_start is not None:
            await asyncio.sleep(max(0.0, interval_seconds - (time.monotonic() - last_start)))
        elif seeded:
            await asyncio.sleep(max(0.0, float(seed_initial_delay_seconds)))
        last_start = time.monotonic()
        started = time.monotonic()
        row: dict[str, Any] = {
            "kind": kind, "question_id": qid, "system": system_name, "model": model,
            "messages_sha256": hashlib.sha256((system_prompt + "\n" + user_prompt).encode()).hexdigest(),
            "cost_status": "unknown",
        }
        try:
            call = await complete_once(client, model=model, system_prompt=system_prompt,
                                       user_prompt=user_prompt, max_output_tokens=max_output_tokens,
                                       text_format={"type": "json_object"} if kind == "judge" else None)
            row.update({key: call.get(key) for key in ("request_id", "request_model", "response_model", "usage", "finish_reason")})
            row["text"] = str(call.get("text", ""))
            row["status"] = "response_received"
        except Exception as exc:
            row.update({"status": "request_error", "error": f"{type(exc).__name__}: {exc}"})
        row["elapsed_seconds"] = round(time.monotonic() - started, 3)
        manifest["external_requests"] += 1
        with (output_dir / "results.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
        return row

    try:
        for qid in question_ids:
            for system_name, prompt in (("PACE", pace_prompt_version), ("ReMe", "pace-v2")):
                system_prompt, user_prompt = __import__("benchmark.pace_research.paired_framework_run", fromlist=["render_generation_messages"]).render_generation_messages(
                    cases[qid]["question"], cases[qid]["systems"][system_name], prompt_version=prompt,
                )
                if (qid, system_name) in seeded:
                    continue
                row = await request(kind="generate", qid=qid, system_name=system_name,
                                    system_prompt=system_prompt, user_prompt=user_prompt, max_output_tokens=1800)
                if row["status"] != "response_received":
                    manifest["status"] = "aborted_on_request_error"
                    manifest["error_row"] = row
                    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
                    return manifest
                if row.get("finish_reason") != "completed" or not str(row.get("text", "")).strip():
                    manifest["status"] = "aborted_on_incomplete_generation"
                    manifest["error_row"] = row
                    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
                    return manifest
                answers[(qid, system_name)] = row["text"]
        judge_config = JudgeConfig(max_output_tokens=3000, require_claim_quotes=True)
        for qid in question_ids:
            for system_name in ("PACE", "ReMe"):
                case = cases[qid]
                g = gold[qid]
                judge_system, judge_user = build_judge_messages(
                    question=str(case["question"]), answer=answers[(qid, system_name)],
                    context=render_context(case["systems"][system_name], version="common-evidence-v1"),
                    gold_answer=str(g["gold_answer"]),
                    must_have_statements=[str(v) for v in g.get("must_have_statements", [])],
                    config=judge_config,
                )
                row = await request(kind="judge", qid=qid, system_name=system_name,
                                    system_prompt=judge_system, user_prompt=judge_user, max_output_tokens=3000)
                if row["status"] != "response_received":
                    manifest["status"] = "aborted_on_request_error"
                    manifest["error_row"] = row
                    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
                    return manifest
                try:
                    if row.get("finish_reason") != "completed":
                        raise ValueError("incomplete Judge response")
                    row["score"] = _judge_answer_from_text(
                        row["text"], count=len(g.get("must_have_statements", [])),
                        answer=answers[(qid, system_name)],
                        context=render_context(case["systems"][system_name], version="common-evidence-v1"),
                        require_quotes=True,
                    )
                    row["status"] = "scored"
                except Exception as exc:
                    row["status"] = "judge_contract_error"
                    row["error"] = f"{type(exc).__name__}: {exc}"
                with (output_dir / "scores.jsonl").open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    finally:
        await client.close()
    scored = {(x["question_id"], x["system"]): x for x in _jsonl(output_dir / "scores.jsonl") if x.get("status") == "scored"}
    differences: dict[str, dict[str, float]] = {}
    for qid in question_ids:
        if (qid, "PACE") in scored and (qid, "ReMe") in scored:
            p, r = scored[(qid, "PACE")]["score"]["scores"], scored[(qid, "ReMe")]["score"]["scores"]
            differences[qid] = {field: round(float(p[field]) - float(r[field]), 4)
                                for field in ("faithfulness", "answer_relevance", "completeness", "answer_correctness")}
            differences[qid]["four_axis_mean"] = round(sum(differences[qid].values()) / 4, 4)
    manifest["status"] = "completed"
    manifest["summary"] = {"n_scored": len(scored), "n_pairs": len(differences), "paired_differences": differences}
    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--model", default="gpt-6-luna:stable")
    parser.add_argument("--interval-seconds", type=float, default=600.0)
    parser.add_argument("--pace-prompt-version", default="pace-v16-branch-relevance-contract")
    parser.add_argument("--seed-generation-results", type=Path,
                        help="reuse only complete, hash-matching generation rows from a previous diagnostic")
    parser.add_argument("--seed-initial-delay-seconds", type=float, default=600.0,
                        help="conservative delay before the first new request when reusing a prior generation")
    parser.add_argument("--question-ids", nargs="+", default=list(DEFAULT_IDS))
    args = parser.parse_args()
    result = asyncio.run(run(cases_path=args.cases, dataset_path=args.dataset, output_dir=args.output_dir,
                             question_ids=tuple(args.question_ids), model=args.model,
                             interval_seconds=args.interval_seconds,
                             pace_prompt_version=args.pace_prompt_version,
                             seed_generation_path=args.seed_generation_results,
                             seed_initial_delay_seconds=args.seed_initial_delay_seconds))
    print(json.dumps({"status": result["status"], "external_requests": result["external_requests"],
                      "summary": result.get("summary")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

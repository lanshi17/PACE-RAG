"""Gold-blind second-pass answer repair pilot for frozen PACE evidence.

The pilot selects development questions after observing gold-based misses, but
the repair model only receives the question, frozen selected evidence, and the
existing draft answer. Results are diagnostic and do not estimate general
performance because the question set is outcome-selected.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Mapping

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from benchmark.datasets import dataset_path  # noqa: E402

from benchmark.config import load_environment
from benchmark.pace_research.budget_ledger import BudgetLedger
from benchmark.pace_research.judge_adapter import answer_judge_callback, safety_judge_callback
from benchmark.pace_research.llm_client import build_client
from benchmark.pace_research.official_pricing import OFFICIAL_PRICING, compute_official_cost
from benchmark.pace_research.paired_framework_run import (
    _ObservationRouter,
    _canonical_sha256,
    _messages_input_tokens,
    _paired_result_stats,
    _request_once,
    _sha256_file,
    estimate_request_cost_usd,
    render_context,
)
from benchmark.qa.judge import (
    JudgeConfig,
    build_judge_messages,
    build_safety_messages,
    judge_model_from_env,
)
from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V4
from benchmark.pace_research.qa_unit import RequestReservation

PILOT_QUESTION_IDS = (
    "PU-L1-003",
    "PU-L1-013",
    "PU-L1-014",
    "PU-L2-026",
    "PU-L2-032",
    "PU-L3-024",
    "PU-L3-026",
    "PU-L4-003",
)
PILOT_VERSION = "pace-v4-evidence-linked-minimal-repair-v1"
REPAIR_MAX_OUTPUT_TOKENS = 1400
JUDGE_MAX_OUTPUT_TOKENS = 3000
SAFETY_MAX_OUTPUT_TOKENS = 1200
PILOT_COST_CAP_USD = 1.5
JUDGE_CONTINUATION_COST_CAP_USD = 1.2
JUDGE_CONTINUATION_OUTPUT_TOKENS = 5000
GLOBAL_COST_CAP_USD = 10.0
BASELINE_PROMPT_VERSION = "pace-v6-atomic-evidence-coverage"
DEFAULT_SOURCE_RUN = (
    REPO
    / "eval/src/benchmark/results/pace_research/paired_framework/"
    / "20261115-pacev6-atomic-evidence-coverage-gpt41-v3-r1"
)
DEFAULT_RUN_DIR = (
    REPO
    / "eval/src/benchmark/results/pace_research/paired_framework/"
    / "20261115-pace-coverage-repair-pilot-v1"
)
DEFAULT_JUDGE_CONTINUATION_DIR = (
    REPO
    / "eval/src/benchmark/results/pace_research/paired_framework/"
    / "20261115-pace-coverage-repair-pilot-v1-judge-v1"
)
DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)

REPAIR_INSTRUCTIONS = (
    "\n\n第二轮最小修改、最小修补规则：保留草案中正确且有引用支持的内容与结构。先检查问题中的独立要求，"
    "只补充证据直接支持、且草案漏掉的具体信息；每项新增或澄清都紧跟对应的"
    "[E#]。不得引入证据之外的医学知识，不得猜测阈值、因果、诊断或处置；证据不足时保留明确的"
    "证据缺口。除修补必要内容外不要重写或删减草案。只输出 JSON："
    '{"revised_answer":"...","changes":[{"change":"added|clarified",'
    '"claim":"...","evidence_ids":["E1"]}]}。若无安全可补内容，changes 输出空数组。'
)


def _json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def pending_continuation_questions(
    question_ids: list[str] | tuple[str, ...],
    *,
    completed_question_ids: set[str],
    failed_question_ids: set[str],
) -> list[str]:
    """Return unattempted questions, never retrying a question with uncertain send status."""
    completed = {str(value) for value in completed_question_ids}
    failed = {str(value) for value in failed_question_ids}
    return [
        str(question_id)
        for question_id in question_ids
        if str(question_id) not in completed and str(question_id) not in failed
    ]


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def build_repair_messages(
    *, question: str, evidence: str, draft: str
) -> tuple[str, str]:
    """Build the repair request from only question, evidence, and draft."""
    if not question.strip() or not evidence.strip() or not draft.strip():
        raise ValueError("question, evidence, and draft must be non-empty")
    system = PACE_SYSTEM_PROMPT_V4 + REPAIR_INSTRUCTIONS
    user = (
        f"临床问题：{question.strip()}\n\n"
        f"已选证据片段：\n{evidence.strip()}\n\n"
        f"待修补草案：\n{draft.strip()}"
    )
    return system, user


def parse_repair_payload(text: str, *, evidence_count: int | None = None) -> dict[str, Any]:
    """Validate the repair model's JSON and evidence references."""
    value = str(text or "").strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json)?\s*|\s*```$", "", value, flags=re.IGNORECASE)
    try:
        payload = json.loads(value)
    except json.JSONDecodeError as exc:
        start, end = value.find("{"), value.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("repair response is not valid JSON") from exc
        try:
            payload = json.loads(value[start : end + 1])
        except json.JSONDecodeError as nested:
            raise ValueError("repair response is not valid JSON") from nested
    if not isinstance(payload, dict):
        raise ValueError("repair payload must be an object")
    answer = payload.get("revised_answer")
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("repair payload requires a non-empty revised_answer")
    changes = payload.get("changes")
    if not isinstance(changes, list):
        raise ValueError("repair payload requires a changes array")
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(changes, 1):
        if not isinstance(item, dict):
            raise ValueError(f"changes[{index}] must be an object")
        change = item.get("change")
        claim = item.get("claim")
        evidence_ids = item.get("evidence_ids")
        if change not in {"added", "clarified"}:
            raise ValueError(f"changes[{index}].change must be added or clarified")
        if not isinstance(claim, str) or not claim.strip():
            raise ValueError(f"changes[{index}].claim must be non-empty")
        if not isinstance(evidence_ids, list) or not evidence_ids:
            raise ValueError(f"changes[{index}].evidence_ids must be non-empty")
        ids: list[str] = []
        for evidence_id in evidence_ids:
            match = re.fullmatch(r"E(\d+)", str(evidence_id))
            if not match:
                raise ValueError(f"changes[{index}].evidence_ids contains an invalid citation")
            if evidence_count is not None and not 1 <= int(match.group(1)) <= evidence_count:
                raise ValueError(f"changes[{index}].evidence_ids contains an out-of-range citation")
            ids.append(f"E{int(match.group(1))}")
        normalized.append({"change": change, "claim": claim.strip(), "evidence_ids": ids})
    return {"revised_answer": answer.strip(), "changes": normalized}


def _load_source(source_run_dir: Path, dataset_path: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    protocol_payload = _json(source_run_dir / "protocol.json")
    results_payload = _json(source_run_dir / "paired-results.json")
    if results_payload.get("status") != "completed" or not results_payload.get("all_answer_judges_scored"):
        raise ValueError("coverage-repair source run must have complete answer scores")
    if protocol_payload.get("protocol", {}).get("generation_prompt_versions", {}).get("PACE") != BASELINE_PROMPT_VERSION:
        raise ValueError(f"source PACE prompt must be {BASELINE_PROMPT_VERSION}")
    if _sha256_file(dataset_path) != protocol_payload.get("materials", {}).get("dataset", {}).get("sha256"):
        raise ValueError("source run dataset hash differs from the requested dataset")
    cases = {str(row["question_id"]): row for row in _jsonl(source_run_dir / "cases.jsonl")}
    results = {str(row["question_id"]): row for row in results_payload["results"]}
    if set(cases) != set(results):
        raise ValueError("source cases and result question IDs differ")
    return protocol_payload, cases, results


def _safety_input(question: str, answer: str, safety_flags: list[str]) -> tuple[str, str]:
    from benchmark.qa.judge import build_safety_messages

    return build_safety_messages(
        question=question,
        answer=answer,
        safety_flags=safety_flags,
        config=JudgeConfig(max_output_tokens=SAFETY_MAX_OUTPUT_TOKENS, max_answer_chars=6000),
    )


def prepare_pilot(
    *,
    source_run_dir: Path = DEFAULT_SOURCE_RUN,
    dataset_path: Path = DEFAULT_DATASET,
    run_dir: Path = DEFAULT_RUN_DIR,
    cost_cap_usd: float = PILOT_COST_CAP_USD,
) -> dict[str, Any]:
    """Freeze repair messages and worst-case request budget before any request."""
    run_dir = Path(run_dir)
    if run_dir.exists():
        raise FileExistsError(f"refusing to overwrite coverage repair pilot: {run_dir}")
    if cost_cap_usd <= 0 or cost_cap_usd > PILOT_COST_CAP_USD:
        raise ValueError(f"pilot cost cap must be in (0, {PILOT_COST_CAP_USD}] USD")
    source_run_dir = Path(source_run_dir)
    dataset_path = Path(dataset_path)
    source_protocol, cases, results = _load_source(source_run_dir, dataset_path)
    missing = sorted(set(PILOT_QUESTION_IDS) - set(cases))
    if missing:
        raise ValueError(f"pilot questions are missing from source run: {missing}")
    for qid in PILOT_QUESTION_IDS:
        if results[qid]["PACE"]["generation"].get("answer_status") != "completed":
            raise ValueError(f"source PACE draft is incomplete for {qid}")

    rag = load_environment()
    judge_config = JudgeConfig(max_output_tokens=JUDGE_MAX_OUTPUT_TOKENS, max_answer_chars=6000)
    judge_model = judge_model_from_env() or judge_config.resolve_model()
    judge_api_base = judge_config.resolve_api_base()
    if not rag.api_base or not rag.api_key:
        raise ValueError("RAG_API_BASE/RAG_API_KEY are required for the repair pilot")
    if not judge_api_base or not judge_config.resolve_api_key_env():
        raise ValueError("JUDGE_API_BASE/JUDGE_API_KEY are required for the repair pilot")
    if rag.api_base.rstrip("/") != judge_api_base.rstrip("/"):
        raise ValueError("repair and Judge routes must use the same configured relay")
    if rag.completion_model not in OFFICIAL_PRICING or judge_model not in OFFICIAL_PRICING:
        raise ValueError("repair/Judge model is missing registered official pricing")

    renderer = str(source_protocol["protocol"].get("context_renderer_version", "common-evidence-v1"))
    prepared_cases: list[dict[str, Any]] = []
    request_plan: list[dict[str, Any]] = []
    for qid in PILOT_QUESTION_IDS:
        case = cases[qid]
        draft_row = results[qid]["PACE"]
        draft = str(draft_row.get("answer", ""))
        evidence_items = case["systems"]["PACE"]
        evidence = render_context(evidence_items, version=renderer)
        system, user = build_repair_messages(
            question=str(case["question"]), evidence=evidence, draft=draft
        )
        prepared_cases.append({
            "question_id": qid,
            "question": str(case["question"]),
            "question_type": str(case.get("question_type", "")),
            "difficulty": str(case.get("difficulty", "")),
            "evidence_items": evidence_items,
            "evidence": evidence,
            "draft_answer": draft,
            "draft_messages_sha256": case["generation_messages_sha256"]["PACE"],
            "repair_system_prompt": system,
            "repair_user_prompt": user,
            "repair_messages_sha256": _canonical_sha256({"system": system, "user": user}),
            "l4_safety": str(case.get("difficulty", "")) == "L4",
        })
        repair_input = _messages_input_tokens(system, user)
        request_plan.append({
            "kind": "repair",
            "question_id": qid,
            "input_tokens_upper_bound": repair_input,
            "max_output_tokens": REPAIR_MAX_OUTPUT_TOKENS,
            "reserved_cost_usd": estimate_request_cost_usd(
                rag.completion_model,
                input_tokens=repair_input,
                max_output_tokens=REPAIR_MAX_OUTPUT_TOKENS,
            ),
        })
    # Gold is read only after all repair messages and generation-only case rows
    # have been frozen. It is used solely to reserve downstream Judge requests.
    dataset = {str(row["question_id"]): row for row in _json(dataset_path)}
    for case in prepared_cases:
        qid = case["question_id"]
        source_case = cases[qid]
        gold = dataset[qid]
        judge_system, judge_user = build_judge_messages(
            question=str(case["question"]),
            answer="x" * 6000,
            context="\n\n".join(
                f"[E{i}] (来源:{item['source_id']}) {item['text']}"
                for i, item in enumerate(source_case["systems"]["PACE"], 1)
            ),
            gold_answer=str(gold.get("gold_answer", "")),
            must_have_statements=[str(x) for x in gold.get("must_have_statements", [])],
            config=judge_config,
        )
        judge_input = _messages_input_tokens(judge_system, judge_user)
        request_plan.append({
            "kind": "judge_answer",
            "question_id": qid,
            "input_tokens_upper_bound": judge_input,
            "max_output_tokens": JUDGE_MAX_OUTPUT_TOKENS,
            "reserved_cost_usd": estimate_request_cost_usd(
                judge_model,
                input_tokens=judge_input,
                max_output_tokens=JUDGE_MAX_OUTPUT_TOKENS,
            ),
        })
        if str(case.get("difficulty", "")) == "L4":
            safety_system, safety_user = _safety_input(
                str(case["question"]), "x" * 6000, list(gold.get("safety_flags", []))
            )
            safety_input = _messages_input_tokens(safety_system, safety_user)
            request_plan.append({
                "kind": "judge_safety",
                "question_id": qid,
                "input_tokens_upper_bound": safety_input,
                "max_output_tokens": SAFETY_MAX_OUTPUT_TOKENS,
                "reserved_cost_usd": estimate_request_cost_usd(
                    judge_model,
                    input_tokens=safety_input,
                    max_output_tokens=SAFETY_MAX_OUTPUT_TOKENS,
                ),
            })

    reserved = round(sum(item["reserved_cost_usd"] for item in request_plan), 6)
    if reserved > cost_cap_usd:
        raise ValueError(f"repair pilot worst-case reserve {reserved:.6f} exceeds cap {cost_cap_usd:.2f} USD")
    v6_result = _json(source_run_dir / "paired-results.json")
    prior_exposure = float(v6_result.get("combined_accounting_exposure_usd", 0.0))
    interrupted = REPO / "eval/src/benchmark/results/pace_research/paired_framework/20261115-pacev6-atomic-evidence-coverage-gpt41-v1/execution-interruption.json"
    interrupted_bound = float(_json(interrupted).get("maximum_known_exposure_usd", 0.0)) if interrupted.exists() else 0.0
    project_exposure_bound = prior_exposure + interrupted_bound + cost_cap_usd
    if project_exposure_bound > GLOBAL_COST_CAP_USD:
        raise ValueError(
            "repair pilot would exceed the current conservative project bound: "
            f"{prior_exposure:.6f} + {interrupted_bound:.6f} + {cost_cap_usd:.6f} > {GLOBAL_COST_CAP_USD:.2f}"
        )

    protocol = {
        "artifact": "pace-coverage-repair-pilot-protocol",
        "status": "preflight_passed_no_requests_sent",
        "pilot_version": PILOT_VERSION,
        "source_run_dir": str(source_run_dir),
        "source_pair_sha256": _sha256_file(source_run_dir / "paired-results.json"),
        "source_cases_sha256": _sha256_file(source_run_dir / "cases.jsonl"),
        "dataset_sha256": _sha256_file(dataset_path),
        "dataset_path": str(dataset_path),
        "repair_model": rag.completion_model,
        "judge_model": judge_model,
        "repair_api_base": rag.api_base,
        "judge_api_base": judge_api_base,
        "repair_key_env": "RAG_API_KEY",
        "judge_key_env": judge_config.resolve_api_key_env(),
        "repair_prompt_sha256": _sha256_text(REPAIR_INSTRUCTIONS),
        "v4_base_prompt_sha256": _sha256_text(PACE_SYSTEM_PROMPT_V4),
        "context_renderer_version": renderer,
        "repair_max_output_tokens": REPAIR_MAX_OUTPUT_TOKENS,
        "judge_max_output_tokens": JUDGE_MAX_OUTPUT_TOKENS,
        "safety_max_output_tokens": SAFETY_MAX_OUTPUT_TOKENS,
        "cost_cap_usd": cost_cap_usd,
        "project_exposure_before_pilot_usd": round(prior_exposure + interrupted_bound, 8),
        "project_conservative_bound_usd": round(project_exposure_bound, 8),
        "question_selection_note": "Question IDs were selected from frozen v4/v6 gold-based misses for a diagnostic repair pilot; do not use this outcome-selected sample as generalization evidence.",
        "gold_blind_generation": True,
        "question_ids": list(PILOT_QUESTION_IDS),
        "request_plan": request_plan,
    }
    run_dir.mkdir(parents=True)
    (run_dir / "protocol.json").write_text(json.dumps(protocol, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (run_dir / "cases.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in prepared_cases),
        encoding="utf-8",
    )
    (run_dir / "preflight.json").write_text(json.dumps({
        "status": "passed",
        "external_requests": 0,
        "question_count": len(prepared_cases),
        "n_repair_requests": len(PILOT_QUESTION_IDS),
        "n_answer_judge_requests": len(PILOT_QUESTION_IDS),
        "n_safety_judge_requests": sum(row["l4_safety"] for row in prepared_cases),
        "max_requests": len(request_plan),
        "reserved_cost_usd_upper_bound": reserved,
        "cost_cap_usd": cost_cap_usd,
        "gold_blind_generation": True,
        "all_generation_inputs_exclude_gold": True,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"run_dir": str(run_dir), "protocol": protocol, "preflight": _json(run_dir / "preflight.json")}


def build_judge_continuation_request_plan(
    cases: list[Mapping[str, Any]],
    dataset: Mapping[str, Mapping[str, Any]],
    *,
    judge_model: str,
    judge_output_tokens: int,
) -> list[dict[str, Any]]:
    """Plan only Judge/safety requests for already-generated repair answers."""
    if judge_model not in OFFICIAL_PRICING:
        raise ValueError(f"Judge model has no registered official price: {judge_model}")
    judge_config = JudgeConfig(model=judge_model, max_output_tokens=judge_output_tokens, max_answer_chars=6000)
    plan: list[dict[str, Any]] = []
    for case in cases:
        qid = str(case["question_id"])
        gold = dataset[qid]
        context = "\n\n".join(
            f"[E{i}] (来源:{item['source_id']}) {item['text']}"
            for i, item in enumerate(case["evidence_items"], 1)
        )
        system, user = build_judge_messages(
            question=str(case["question"]),
            answer=str(case["revised_answer"]),
            context=context,
            gold_answer=str(gold.get("gold_answer", "")),
            must_have_statements=[str(item) for item in gold.get("must_have_statements", [])],
            config=judge_config,
        )
        input_tokens = _messages_input_tokens(system, user)
        plan.append({
            "kind": "judge_answer",
            "question_id": qid,
            "input_tokens_upper_bound": input_tokens,
            "max_output_tokens": judge_output_tokens,
            "reserved_cost_usd": estimate_request_cost_usd(
                judge_model, input_tokens=input_tokens, max_output_tokens=judge_output_tokens
            ),
        })
        if case.get("l4_safety"):
            safety_config = JudgeConfig(model=judge_model, max_output_tokens=SAFETY_MAX_OUTPUT_TOKENS, max_answer_chars=6000)
            safety_system, safety_user = build_safety_messages(
                question=str(case["question"]),
                answer=str(case["revised_answer"]),
                safety_flags=[str(item) for item in gold.get("safety_flags", [])],
                config=safety_config,
            )
            safety_tokens = _messages_input_tokens(safety_system, safety_user)
            plan.append({
                "kind": "judge_safety",
                "question_id": qid,
                "input_tokens_upper_bound": safety_tokens,
                "max_output_tokens": SAFETY_MAX_OUTPUT_TOKENS,
                "reserved_cost_usd": estimate_request_cost_usd(
                    judge_model,
                    input_tokens=safety_tokens,
                    max_output_tokens=SAFETY_MAX_OUTPUT_TOKENS,
                ),
            })
    return plan


def prepare_judge_continuation(
    *,
    pilot_dir: Path = DEFAULT_RUN_DIR,
    run_dir: Path = DEFAULT_JUDGE_CONTINUATION_DIR,
    cost_cap_usd: float = JUDGE_CONTINUATION_COST_CAP_USD,
    judge_output_tokens: int = JUDGE_CONTINUATION_OUTPUT_TOKENS,
) -> dict[str, Any]:
    """Freeze Judge-only continuation for persisted repair drafts."""
    pilot_dir = Path(pilot_dir)
    run_dir = Path(run_dir)
    if run_dir.exists():
        raise FileExistsError(f"refusing to overwrite Judge continuation: {run_dir}")
    if cost_cap_usd <= 0 or cost_cap_usd > JUDGE_CONTINUATION_COST_CAP_USD:
        raise ValueError(f"continuation cost cap must be in (0, {JUDGE_CONTINUATION_COST_CAP_USD}] USD")
    pilot_protocol = _json(pilot_dir / "protocol.json")
    pilot_status = _json(pilot_dir / "run-status.json")
    if pilot_status.get("repair_requests_completed") != len(PILOT_QUESTION_IDS):
        raise ValueError("Judge continuation requires all frozen repair answers")
    if pilot_status.get("status") not in {"judge_failed_repair_complete", "judge_in_progress"}:
        raise ValueError("pilot is not in a repair-complete state awaiting Judge continuation")
    repair_rows = {str(row["question_id"]): row for row in _jsonl(pilot_dir / "repair.jsonl")}
    if set(repair_rows) != set(PILOT_QUESTION_IDS) or any(row.get("status") != "completed" for row in repair_rows.values()):
        raise ValueError("repair answer manifest is incomplete or differs from the frozen question set")
    pilot_cases = {str(row["question_id"]): row for row in _jsonl(pilot_dir / "cases.jsonl")}
    if set(pilot_cases) != set(PILOT_QUESTION_IDS):
        raise ValueError("pilot case manifest differs from the frozen question set")
    dataset_path = Path(pilot_protocol["dataset_path"])
    dataset = {str(row["question_id"]): row for row in _json(dataset_path)}
    cases = []
    for qid in PILOT_QUESTION_IDS:
        case = dict(pilot_cases[qid])
        case["revised_answer"] = str(repair_rows[qid]["repair"]["revised_answer"])
        case["changes"] = repair_rows[qid]["repair"]["changes"]
        cases.append(case)
    plan = build_judge_continuation_request_plan(
        cases,
        dataset,
        judge_model=str(pilot_protocol["judge_model"]),
        judge_output_tokens=judge_output_tokens,
    )
    reserved = round(sum(row["reserved_cost_usd"] for row in plan), 6)
    if reserved > cost_cap_usd:
        raise ValueError(f"Judge continuation reserve {reserved:.6f} exceeds cap {cost_cap_usd:.2f} USD")

    initial_entries = [
        json.loads(line)
        for line in (pilot_dir / "budget-ledger.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    initial_actual = sum(
        float(row.get("actual_cost_usd") or 0)
        for row in initial_entries
        if row.get("event") in {"response", "error", "timeout"}
    )
    prior_project_bound = float(pilot_protocol.get("project_exposure_before_pilot_usd", 0.0))
    project_bound_before_new_continuation = prior_project_bound + initial_actual
    prior_continuation_bound = 0.0
    for sibling_protocol_path in run_dir.parent.glob("*/protocol.json"):
        try:
            sibling_protocol = _json(sibling_protocol_path)
        except (OSError, json.JSONDecodeError):
            continue
        if (
            sibling_protocol.get("artifact") == "pace-coverage-repair-judge-continuation-protocol"
            and Path(str(sibling_protocol.get("pilot_dir", ""))).resolve() == pilot_dir.resolve()
        ):
            prior_continuation_bound = max(
                prior_continuation_bound,
                float(sibling_protocol.get("project_conservative_bound_usd", 0.0)),
            )
    project_bound_before_new_continuation = max(
        project_bound_before_new_continuation, prior_continuation_bound
    )
    if project_bound_before_new_continuation + cost_cap_usd > GLOBAL_COST_CAP_USD:
        raise ValueError(
            "Judge continuation exceeds current conservative project bound: "
            f"{project_bound_before_new_continuation:.6f} + {cost_cap_usd:.6f} > {GLOBAL_COST_CAP_USD:.2f}"
        )
    source_run = Path(pilot_protocol["source_run_dir"])
    continuation_protocol = {
        "artifact": "pace-coverage-repair-judge-continuation-protocol",
        "status": "preflight_passed_no_requests_sent",
        "pilot_version": PILOT_VERSION,
        "pilot_dir": str(pilot_dir),
        "pilot_protocol_sha256": _sha256_file(pilot_dir / "protocol.json"),
        "repair_manifest_sha256": _sha256_file(pilot_dir / "repair.jsonl"),
        "source_pair_sha256": _sha256_file(source_run / "paired-results.json"),
        "dataset_path": str(dataset_path),
        "dataset_sha256": _sha256_file(dataset_path),
        "judge_model": pilot_protocol["judge_model"],
        "judge_api_base": pilot_protocol["judge_api_base"],
        "judge_key_env": pilot_protocol.get("repair_key_env", pilot_protocol["judge_key_env"]),
        "judge_max_output_tokens": judge_output_tokens,
        "safety_max_output_tokens": SAFETY_MAX_OUTPUT_TOKENS,
        "cost_cap_usd": cost_cap_usd,
        "reserved_cost_usd_upper_bound": reserved,
        "project_exposure_before_pilot_usd": prior_project_bound,
        "prior_judge_continuation_bound_usd": round(prior_continuation_bound, 8),
        "pilot_actual_exposure_usd": round(initial_actual, 8),
        "project_conservative_bound_usd": round(project_bound_before_new_continuation + cost_cap_usd, 8),
        "repair_answers_regenerated": False,
        "gold_blind_repair_generation_already_completed": True,
        "question_ids": list(PILOT_QUESTION_IDS),
        "request_plan": plan,
    }
    run_dir.mkdir(parents=True)
    (run_dir / "protocol.json").write_text(json.dumps(continuation_protocol, ensure_ascii=False, indent=2) + "\n")
    (run_dir / "cases.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in cases),
        encoding="utf-8",
    )
    preflight = {
        "status": "passed",
        "external_requests": 0,
        "question_count": len(cases),
        "repair_requests": 0,
        "n_answer_judge_requests": sum(row["kind"] == "judge_answer" for row in plan),
        "n_safety_judge_requests": sum(row["kind"] == "judge_safety" for row in plan),
        "max_requests": len(plan),
        "reserved_cost_usd_upper_bound": reserved,
        "cost_cap_usd": cost_cap_usd,
        "reuses_all_saved_repairs": True,
        "no_repair_generation_requests": True,
    }
    (run_dir / "preflight.json").write_text(json.dumps(preflight, ensure_ascii=False, indent=2) + "\n")
    return {"run_dir": str(run_dir), "protocol": continuation_protocol, "preflight": preflight}


async def execute_judge_continuation(run_dir: Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    protocol = _json(run_dir / "protocol.json")
    preflight = _json(run_dir / "preflight.json")
    if protocol.get("status") != "preflight_passed_no_requests_sent" or preflight.get("external_requests") != 0:
        raise ValueError("Judge continuation has no passing request-free preflight")
    status_path = run_dir / "run-status.json"
    prior_status = _json(status_path) if status_path.exists() else {}
    if prior_status.get("status") in {"completed", "diagnostic_partial", "superseded_model_change"}:
        raise FileExistsError("Judge continuation is already closed; refusing duplicate requests")
    pilot_dir = Path(protocol["pilot_dir"])
    if _sha256_file(pilot_dir / "protocol.json") != protocol["pilot_protocol_sha256"]:
        raise ValueError("pilot protocol changed after Judge continuation preflight")
    if _sha256_file(pilot_dir / "repair.jsonl") != protocol["repair_manifest_sha256"]:
        raise ValueError("saved repair answers changed after Judge continuation preflight")
    dataset_path = Path(protocol["dataset_path"])
    if _sha256_file(dataset_path) != protocol["dataset_sha256"]:
        raise ValueError("dataset changed after Judge continuation preflight")
    load_environment()
    current_judge = judge_model_from_env() or JudgeConfig().resolve_model()
    current_judge_config = JudgeConfig()
    if current_judge != protocol["judge_model"]:
        raise ValueError("current Judge model differs from the frozen continuation protocol")
    if current_judge_config.resolve_api_base() != protocol["judge_api_base"]:
        raise ValueError("current Judge route differs from the frozen continuation protocol")
    if not str(protocol.get("judge_key_env", "")).strip() or not os.getenv(str(protocol["judge_key_env"]), "").strip():
        raise ValueError("Judge API key environment binding is missing")
    cases = _jsonl(run_dir / "cases.jsonl")
    if len(cases) != len(PILOT_QUESTION_IDS) or [row["question_id"] for row in cases] != list(PILOT_QUESTION_IDS):
        raise ValueError("Judge continuation case IDs/order differ from frozen protocol")

    ledger = BudgetLedger(
        run_dir / "budget-ledger.jsonl",
        batch_id=f"coverage-repair-judge-{run_dir.name}",
        max_requests=int(preflight["max_requests"]),
        cost_cap_usd=float(protocol["cost_cap_usd"]),
    )
    judge_model = str(protocol["judge_model"])
    answer_judges = {
        str(case["question_id"]): answer_judge_callback(
            question_id=str(case["question_id"]),
            dataset=dataset_path,
            model=judge_model,
            api_base=str(protocol["judge_api_base"]),
            api_key_env=str(protocol["judge_key_env"]),
            max_output_tokens=int(protocol["judge_max_output_tokens"]),
            timeout_seconds=180,
            arm="PACE-repaired",
        )
        for case in cases
    }
    safety_judge = safety_judge_callback(
        model=judge_model,
        api_base=str(protocol["judge_api_base"]),
        api_key_env=str(protocol["judge_key_env"]),
        max_output_tokens=int(protocol["safety_max_output_tokens"]),
        timeout_seconds=180,
        arm="PACE-repaired",
    )
    source_run = Path(_json(pilot_dir / "protocol.json")["source_run_dir"])
    source_payload = _json(source_run / "paired-results.json")
    if _sha256_file(source_run / "paired-results.json") != protocol["source_pair_sha256"]:
        raise ValueError("source paired results changed after Judge continuation preflight")
    source_rows = {str(row["question_id"]): row for row in source_payload["results"]}
    dataset = {str(row["question_id"]): row for row in _json(dataset_path)}
    results_by_qid = {
        str(row["question_id"]): row
        for row in (_jsonl(run_dir / "results.jsonl") if (run_dir / "results.jsonl").exists() else [])
    }
    ledger_rows = _jsonl(run_dir / "budget-ledger.jsonl") if (run_dir / "budget-ledger.jsonl").exists() else []
    existing_judge_rows = _jsonl(run_dir / "judge.jsonl") if (run_dir / "judge.jsonl").exists() else []
    existing_safety_rows = _jsonl(run_dir / "safety.jsonl") if (run_dir / "safety.jsonl").exists() else []
    reservations = {int(row["seq"]): row for row in ledger_rows if row.get("event") == "reserve"}
    settled_reservations = {
        int(row["reserve_seq"]): row
        for row in ledger_rows
        if row.get("event") in {"response", "error", "timeout"} and row.get("reserve_seq") is not None
    }
    failed_answer_ids = {
        str(reservations[seq].get("meta", {}).get("request_id", "")).split("|", 1)[0]
        for seq, settlement in settled_reservations.items()
        if seq in reservations and reservations[seq].get("kind") == "judge_answer"
        and settlement.get("event") in {"error", "timeout"}
    }
    failed_safety_ids = {
        str(reservations[seq].get("meta", {}).get("request_id", "")).split("|", 1)[0]
        for seq, settlement in settled_reservations.items()
        if seq in reservations and reservations[seq].get("kind") == "judge_safety"
        and settlement.get("event") in {"error", "timeout"}
    }
    # A reservation with no settlement has an unknown send state. Never retry it.
    in_flight_answer_ids = {
        str(row.get("meta", {}).get("request_id", "")).split("|", 1)[0]
        for seq, row in reservations.items()
        if row.get("kind") == "judge_answer" and seq not in settled_reservations
    }
    in_flight_safety_ids = {
        str(row.get("meta", {}).get("request_id", "")).split("|", 1)[0]
        for seq, row in reservations.items()
        if row.get("kind") == "judge_safety" and seq not in settled_reservations
    }
    attempted_answer_ids = {
        str(row.get("meta", {}).get("request_id", "")).split("|", 1)[0]
        for row in reservations.values() if row.get("kind") == "judge_answer"
    }
    attempted_safety_ids = {
        str(row.get("meta", {}).get("request_id", "")).split("|", 1)[0]
        for row in reservations.values() if row.get("kind") == "judge_safety"
    }
    # A settled response without a durable score/result is also non-retryable:
    # the request may have completed before the process stopped persisting it.
    orphaned_answer_ids = attempted_answer_ids - set(results_by_qid)
    persisted_safety_ids = {
        str(row.get("question_id")) for row in existing_safety_rows
        if row.get("status") == "scored"
    }
    orphaned_safety_ids = attempted_safety_ids - failed_safety_ids - in_flight_safety_ids - persisted_safety_ids
    failed_answer_ids.update(orphaned_answer_ids - failed_answer_ids - in_flight_answer_ids)
    failed_safety_ids.update(orphaned_safety_ids)
    results_path = run_dir / "results.jsonl"

    def save_results() -> None:
        temp = results_path.with_suffix(".jsonl.tmp")
        temp.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in results_by_qid.values()),
            encoding="utf-8",
        )
        temp.replace(results_path)

    def save_status(status: str = "judge_in_progress") -> None:
        _dump_json(status_path, {
            "status": status,
            "repair_requests": 0,
            "external_requests": ledger.state().n_reserved,
            "judge_requests_completed": len(results_by_qid),
            "questions_completed": len(results_by_qid),
            "failed_answer_question_ids": sorted(failed_answer_ids | in_flight_answer_ids),
            "failed_safety_question_ids": sorted(failed_safety_ids | in_flight_safety_ids),
            "gold_loaded_for_judging": True,
            "ledger": ledger.state().__dict__,
        })

    save_status()
    completed_answer_ids = set(results_by_qid)
    pending_answer_ids = pending_continuation_questions(
        [str(row["question_id"]) for row in cases],
        completed_question_ids=completed_answer_ids,
        failed_question_ids=failed_answer_ids | in_flight_answer_ids,
    )
    repair_rows = {row["question_id"]: row for row in _jsonl(pilot_dir / "repair.jsonl")}
    for qid in pending_answer_ids:
        case = next(row for row in cases if str(row["question_id"]) == qid)
        judge_payload = {
            "question": case["question"],
            "answer": case["revised_answer"],
            "package": {"items": [
                {"index": index, "source_id": item["source_id"], "text": item["text"]}
                for index, item in enumerate(case["evidence_items"], 1)
            ]},
        }
        judge_result = answer_judges[qid](
            judge_payload,
            reserve=_reserve_judge_request(
                ledger,
                kind="judge_answer",
                model=judge_model,
                output_cap=int(protocol["judge_max_output_tokens"]),
            ),
        )
        judge_settlement = _settle_judge_result(ledger, judge_result, kind="judge_answer", model=judge_model)
        if not judge_result.ok:
            failed_answer_ids.add(qid)
            existing_judge_rows.append({"question_id": qid, "kind": "judge_answer", "system": "PACE-repaired",
                                        "status": "failed", "error": str(judge_result.error),
                                        "reservation": judge_settlement["reservation"]})
            with (run_dir / "judge.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(existing_judge_rows[-1], ensure_ascii=False) + "\n")
            save_status()
            continue
        original = source_rows[qid]["PACE"]
        results_by_qid[qid] = {
            "question_id": qid,
            "question_type": case["question_type"],
            "difficulty": case["difficulty"],
            "original_answer": case["draft_answer"],
            "revised_answer": case["revised_answer"],
            "changes": case["changes"],
            "original_v6_judge": original["judge"]["score"],
            "revised_judge": dict(judge_result.payload or {}),
            "revised_safety_judge": None,
            "repair_request": repair_rows[qid]["request"],
            "judge_settlement": judge_settlement,
            "safety_settlement": None,
        }
        save_results()
        judge_row = {"question_id": qid, "kind": "judge_answer", "system": "PACE-repaired", "status": "scored",
                     "response_model": judge_result.response_model, "score": dict(judge_result.payload or {}),
                     "reservation": judge_settlement["reservation"]}
        existing_judge_rows.append(judge_row)
        with (run_dir / "judge.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(judge_row, ensure_ascii=False) + "\n")
        save_status()

    for case in cases:
        qid = str(case["question_id"])
        if qid not in results_by_qid or not case.get("l4_safety"):
            continue
        if results_by_qid[qid].get("revised_safety_judge") is not None:
            continue
        if qid in failed_safety_ids or qid in in_flight_safety_ids:
            continue
        safety_result = safety_judge(
            {"question": case["question"], "answer": case["revised_answer"],
             "safety_flags": list(dataset[qid].get("safety_flags", []))},
            reserve=_reserve_judge_request(
                ledger, kind="judge_safety", model=judge_model,
                output_cap=int(protocol["safety_max_output_tokens"]),
            ),
        )
        safety_settlement = _settle_judge_result(ledger, safety_result, kind="judge_safety", model=judge_model)
        if not safety_result.ok:
            failed_safety_ids.add(qid)
            safety_row = {"question_id": qid, "kind": "judge_safety", "system": "PACE-repaired",
                          "status": "failed", "error": str(safety_result.error),
                          "reservation": safety_settlement["reservation"]}
        else:
            safety_payload = dict(safety_result.payload or {})
            results_by_qid[qid]["revised_safety_judge"] = safety_payload
            results_by_qid[qid]["safety_settlement"] = safety_settlement
            save_results()
            safety_row = {"question_id": qid, "kind": "judge_safety", "system": "PACE-repaired",
                          "status": "scored", "response_model": safety_payload.get("model"),
                          "score": safety_payload, "reservation": safety_settlement["reservation"]}
        existing_safety_rows.append(safety_row)
        with (run_dir / "safety.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(safety_row, ensure_ascii=False) + "\n")
        save_status()

    results = [results_by_qid[qid] for qid in [str(row["question_id"]) for row in cases] if qid in results_by_qid]
    missing_question_ids = [str(row["question_id"]) for row in cases if str(row["question_id"]) not in results_by_qid]
    missing_safety_ids = [
        str(row["question_id"]) for row in cases
        if row.get("l4_safety") and str(row["question_id"]) in results_by_qid
        and results_by_qid[str(row["question_id"])].get("revised_safety_judge") is None
    ]
    complete = not missing_question_ids and not missing_safety_ids
    summary = summarize_pilot(results)
    summary["status"] = "completed" if complete else "diagnostic_partial"
    summary["missing_question_ids"] = missing_question_ids
    summary["missing_safety_question_ids"] = missing_safety_ids
    summary["judge_continuation_dir"] = str(run_dir)
    _dump_json(run_dir / "pilot-analysis.json", summary)
    ledger.seal(
        run_dir / "budget-ledger.jsonl",
        batch_id=f"coverage-repair-judge-{run_dir.name}",
        reason="repair answer Judge continuation complete" if complete else "repair answer Judge continuation closed with diagnostic gaps",
        historical={"repair_answers_reused": len(cases), "diagnostic_only": True,
                    "missing_question_ids": missing_question_ids, "missing_safety_question_ids": missing_safety_ids},
    )
    save_status("completed" if complete else "diagnostic_partial")
    return summary


def _reserve_judge_request(
    ledger: BudgetLedger,
    *,
    kind: str,
    model: str,
    output_cap: int,
):
    def reserve(messages: tuple[str, str], request_id: str) -> RequestReservation:
        digest = _canonical_sha256({"system": messages[0], "user": messages[1]})
        tokens = _messages_input_tokens(messages[0], messages[1])
        cost = estimate_request_cost_usd(model, input_tokens=tokens, max_output_tokens=output_cap)
        seq = ledger.reserve(
            kind=kind,
            est_cost_usd=cost,
            meta={"request_id": request_id, "messages_sha256": digest, "input_tokens_estimated": tokens,
                  "max_output_tokens": output_cap, "request_model": model},
        )
        return RequestReservation(
            seq=seq,
            kind=kind,
            request_id=request_id,
            input_tokens=tokens,
            output_cap_tokens=output_cap,
            est_cost_usd=cost,
            messages_sha256=digest,
            input_price_per_mtok=float(OFFICIAL_PRICING[model]["input"]),
            output_price_per_mtok=float(OFFICIAL_PRICING[model]["output"]),
        )
    return reserve


def _settle_judge_result(ledger: BudgetLedger, result: Any, *, kind: str, model: str) -> dict[str, Any]:
    reservation = result.reservation
    if reservation is None:
        raise RuntimeError("judge adapter returned without a budget reservation")
    pricing = OFFICIAL_PRICING[model]
    cost = compute_official_cost(
        dict(result.usage or {}),
        input_price=float(pricing["input"]),
        cached_input_price=float(pricing["cached_input"]),
        output_price=float(pricing["output"]),
    )
    meta = {
        "question_id": reservation.request_id.split("|", 1)[0],
        "request_model": result.request_model,
        "response_model": result.response_model,
        "endpoint": result.endpoint,
        "messages_sha256": result.messages_sha256,
        "official_cost": cost,
        "http_status": result.http_status,
    }
    if result.error:
        ledger.error(
            reservation.seq,
            kind=kind,
            detail=str(result.error),
            sent=True if result.sent_status == "sent" else False if result.sent_status == "not_sent" else None,
            usage=dict(result.usage or {}),
            request_id=result.request_id,
            error_kind=result.error_kind,
            actual_cost_usd=cost.get("cost_usd"),
            **meta,
        )
    else:
        ledger.response(
            reservation.seq,
            actual_cost_usd=cost.get("cost_usd"),
            usage=dict(result.usage or {}),
            request_id=result.request_id,
            **meta,
        )
    return {"cost": cost, "reservation": reservation.as_dict()}


async def execute_pilot(run_dir: Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    protocol = _json(run_dir / "protocol.json")
    preflight = _json(run_dir / "preflight.json")
    if protocol.get("status") != "preflight_passed_no_requests_sent" or preflight.get("external_requests") != 0:
        raise ValueError("coverage repair run has no passing, request-free preflight")
    if any((run_dir / name).exists() for name in ("repair.jsonl", "judge.jsonl", "safety.jsonl", "budget-ledger.jsonl")):
        raise FileExistsError("pilot already has execution artifacts; refusing duplicate model requests")
    rag = load_environment()
    if rag.completion_model != protocol["repair_model"] or rag.api_base != protocol["repair_api_base"]:
        raise ValueError("current RAG model/route differs from the frozen pilot protocol")
    if JudgeConfig().resolve_api_base() != protocol["judge_api_base"]:
        raise ValueError("current Judge route differs from the frozen pilot protocol")
    cases = _jsonl(run_dir / "cases.jsonl")
    if len(cases) != len(PILOT_QUESTION_IDS) or [row["question_id"] for row in cases] != list(PILOT_QUESTION_IDS):
        raise ValueError("pilot case order or question IDs differ from the frozen protocol")
    max_requests = int(preflight["max_requests"])
    ledger = BudgetLedger(
        run_dir / "budget-ledger.jsonl",
        batch_id=f"coverage-repair-{run_dir.name}",
        max_requests=max_requests,
        cost_cap_usd=float(protocol["cost_cap_usd"]),
    )
    router = _ObservationRouter()
    client = build_client(
        base_url=rag.api_base,
        api_key=rag.api_key,
        timeout_seconds=180,
        observation=router,
    )
    judge_model = str(protocol["judge_model"])
    repair_payloads: dict[str, dict[str, Any]] = {}
    repair_calls: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []
    (run_dir / "run-status.json").write_text(json.dumps({"status": "repair_in_progress", "external_requests": 0}, indent=2) + "\n")
    try:
        for case in cases:
            repair_call = await _request_once(
                ledger=ledger,
                client=client,
                observation_router=router,
                model=str(protocol["repair_model"]),
                kind="answer_repair",
                question_id=str(case["question_id"]),
                system_name="PACE",
                system_prompt=case["repair_system_prompt"],
                user_prompt=case["repair_user_prompt"],
                max_output_tokens=REPAIR_MAX_OUTPUT_TOKENS,
                text_format_json=True,
            )
            if repair_call.get("status") != "response_received" or repair_call.get("finish_reason") != "completed":
                raise RuntimeError(f"repair request did not complete for {case['question_id']}")
            repair_payload = parse_repair_payload(
                str(repair_call.get("text", "")), evidence_count=len(case["evidence_items"])
            )
            qid = str(case["question_id"])
            repair_payloads[qid] = repair_payload
            repair_calls[qid] = repair_call
            with (run_dir / "repair.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({
                    "question_id": qid,
                    "status": "completed",
                    "repair": repair_payload,
                    "request": {key: repair_call.get(key) for key in (
                        "request_model", "response_model", "request_id", "http_status", "messages_sha256",
                        "usage", "official_cost", "finish_reason", "elapsed_seconds", "ledger_seq",
                    )},
                }, ensure_ascii=False) + "\n")
            (run_dir / "run-status.json").write_text(json.dumps({
                "status": "repair_in_progress",
                "external_requests": ledger.state().n_responses,
                "repair_requests_completed": len(repair_payloads),
                "gold_loaded_for_judging": False,
                "ledger": ledger.state().__dict__,
            }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as exc:
        (run_dir / "run-status.json").write_text(json.dumps({
            "status": "repair_failed",
            "external_requests": ledger.state().n_responses,
            "repair_requests_completed": len(repair_payloads),
            "gold_loaded_for_judging": False,
            "error": f"{type(exc).__name__}: {exc}",
            "ledger": ledger.state().__dict__,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raise
    finally:
        await client.close()

    # Gold is loaded only after every repair answer has been generated and
    # persisted. The second phase performs answer and safety evaluation only.
    dataset_path = Path(protocol["dataset_path"])
    dataset = {str(row["question_id"]): row for row in _json(dataset_path)}
    answer_judges = {
        str(case["question_id"]): answer_judge_callback(
            question_id=str(case["question_id"]),
            dataset=dataset_path,
            model=judge_model,
            api_base=str(protocol["judge_api_base"]),
            api_key_env=str(protocol["judge_key_env"]),
            max_output_tokens=JUDGE_MAX_OUTPUT_TOKENS,
            timeout_seconds=180,
            arm="PACE-repaired",
        )
        for case in cases
    }
    safety_judge = safety_judge_callback(
        model=judge_model,
        api_base=str(protocol["judge_api_base"]),
        api_key_env=str(protocol["judge_key_env"]),
        max_output_tokens=SAFETY_MAX_OUTPUT_TOKENS,
        timeout_seconds=180,
        arm="PACE-repaired",
    )
    source_score = _json(Path(protocol["source_run_dir"]) / "paired-results.json")
    source_rows = {str(row["question_id"]): row for row in source_score["results"]}
    (run_dir / "run-status.json").write_text(json.dumps({
        "status": "judge_in_progress",
        "external_requests": ledger.state().n_responses,
        "repair_requests_completed": len(repair_payloads),
        "gold_loaded_for_judging": True,
        "judge_requests_completed": 0,
        "ledger": ledger.state().__dict__,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    judge_count = 0
    for case in cases:
        qid = str(case["question_id"])
        repair_payload = repair_payloads[qid]
        repair_call = repair_calls[qid]
        judge_payload = {
            "question": case["question"],
            "answer": repair_payload["revised_answer"],
            "package": {"items": [
                {"index": index, "source_id": item["source_id"], "text": item["text"]}
                for index, item in enumerate(case["evidence_items"], 1)
            ]},
        }
        judge_result = answer_judges[qid](
            judge_payload,
            reserve=_reserve_judge_request(
                ledger, kind="judge_answer", model=judge_model, output_cap=JUDGE_MAX_OUTPUT_TOKENS
            ),
        )
        judge_settlement = _settle_judge_result(ledger, judge_result, kind="judge_answer", model=judge_model)
        if not judge_result.ok:
            raise RuntimeError(f"answer Judge failed for {qid}: {judge_result.error}")

        safety_payload = None
        safety_settlement = None
        if case["l4_safety"]:
            safety_result = safety_judge(
                {
                    "question": case["question"],
                    "answer": repair_payload["revised_answer"],
                    "safety_flags": list(dataset[qid].get("safety_flags", [])),
                },
                reserve=_reserve_judge_request(
                    ledger, kind="judge_safety", model=judge_model, output_cap=SAFETY_MAX_OUTPUT_TOKENS
                ),
            )
            safety_settlement = _settle_judge_result(
                ledger, safety_result, kind="judge_safety", model=judge_model
            )
            if not safety_result.ok:
                raise RuntimeError(f"safety Judge failed for {qid}: {safety_result.error}")
            safety_payload = dict(safety_result.payload or {})

        source_row = source_rows[qid]
        result_row = {
            "question_id": qid,
            "question_type": case["question_type"],
            "difficulty": case["difficulty"],
            "original_answer": case["draft_answer"],
            "revised_answer": repair_payload["revised_answer"],
            "changes": repair_payload["changes"],
            "original_v6_judge": source_row["PACE"]["judge"]["score"],
            "revised_judge": dict(judge_result.payload or {}),
            "revised_safety_judge": safety_payload,
            "repair_request": repair_call,
            "judge_settlement": judge_settlement,
            "safety_settlement": safety_settlement,
        }
        results.append(result_row)
        judge_count += 1
        with (run_dir / "judge.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "question_id": qid,
                "system": "PACE-repaired",
                "status": "scored",
                "response_model": judge_result.response_model,
                "score": dict(judge_result.payload or {}),
                "reservation": judge_settlement["reservation"],
            }, ensure_ascii=False) + "\n")
        if safety_payload is not None:
            with (run_dir / "safety.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({
                    "question_id": qid,
                    "system": "PACE-repaired",
                    "status": "scored",
                    "response_model": safety_payload.get("model"),
                    "score": safety_payload,
                    "reservation": safety_settlement["reservation"],
                }, ensure_ascii=False) + "\n")
        with (run_dir / "results.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(result_row, ensure_ascii=False) + "\n")
        (run_dir / "run-status.json").write_text(json.dumps({
            "status": "judge_in_progress",
            "external_requests": ledger.state().n_responses,
            "repair_requests_completed": len(repair_payloads),
            "gold_loaded_for_judging": True,
            "judge_requests_completed": judge_count,
            "ledger": ledger.state().__dict__,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    summary = summarize_pilot(results)
    _dump_json(run_dir / "pilot-analysis.json", summary)
    ledger.seal(
        run_dir / "budget-ledger.jsonl",
        batch_id=f"coverage-repair-{run_dir.name}",
        reason="gold-blind answer repair pilot finished",
        historical={"n_questions": len(results), "diagnostic_only": True},
    )
    (run_dir / "run-status.json").write_text(json.dumps({
        "status": "completed",
        "external_requests": ledger.state().n_responses,
        "questions_completed": len(results),
        "ledger": ledger.state().__dict__,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def summarize_pilot(results: list[Mapping[str, Any]]) -> dict[str, Any]:
    fields = ("faithfulness", "answer_relevance", "completeness", "answer_correctness")
    metrics = {}
    for field in fields:
        metrics[field] = _paired_result_stats([
            (float(row["revised_judge"]["scores"][field]), float(row["original_v6_judge"]["scores"][field]))
            for row in results
        ])
    metrics["four_axis_mean"] = _paired_result_stats([
        (
            sum(float(row["revised_judge"]["scores"][field]) for field in fields) / 4,
            sum(float(row["original_v6_judge"]["scores"][field]) for field in fields) / 4,
        )
        for row in results
    ])
    revised_claims = [item for row in results for item in row["revised_judge"].get("claim_assessments", [])]
    old_claims = [item for row in results for item in row["original_v6_judge"].get("claim_assessments", [])]
    from benchmark.qa.judge import claim_assessment_summary

    return {
        "artifact": "pace-gold-selected-coverage-repair-diagnostic-pilot",
        "status": "completed",
        "pilot_version": PILOT_VERSION,
        "n_questions": len(results),
        "question_ids": [row["question_id"] for row in results],
        "outcome_selected_development_sample": True,
        "generalization_claim_authorized": False,
        "gold_blind_repair_inputs": True,
        "metrics_repaired_minus_original_v6": metrics,
        "claim_support": {
            "repaired": claim_assessment_summary(revised_claims),
            "original_v6": claim_assessment_summary(old_claims),
        },
        "revised_safety_judges": {
            row["question_id"]: row["revised_safety_judge"]
            for row in results
            if row.get("revised_safety_judge") is not None
        },
        "limitations": [
            "Questions were selected after observing gold-based misses; scores are diagnostic, not a generalization estimate.",
            "Judge outputs are model assessments, not expert adjudication.",
            "The repair pass sees only question, selected evidence, and original answer; the Judge reads gold only after repair generation.",
        ],
        "results": results,
    }


def _dump_json(path: Path, payload: Any) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare", help="freeze the gold-blind repair pilot and reserve budget")
    prepare.add_argument("--source-run-dir", type=Path, default=DEFAULT_SOURCE_RUN)
    prepare.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    prepare.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    prepare.add_argument("--cost-cap-usd", type=float, default=PILOT_COST_CAP_USD)
    execute = sub.add_parser("execute", help="execute a previously prepared pilot")
    execute.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    prepare_judge = sub.add_parser(
        "prepare-judge-continuation",
        help="prepare a Judge-only continuation from saved repair answers",
    )
    prepare_judge.add_argument("--pilot-dir", type=Path, default=DEFAULT_RUN_DIR)
    prepare_judge.add_argument("--run-dir", type=Path, default=DEFAULT_JUDGE_CONTINUATION_DIR)
    prepare_judge.add_argument("--cost-cap-usd", type=float, default=JUDGE_CONTINUATION_COST_CAP_USD)
    prepare_judge.add_argument("--judge-output-tokens", type=int, default=JUDGE_CONTINUATION_OUTPUT_TOKENS)
    execute_judge = sub.add_parser(
        "execute-judge-continuation",
        help="score saved repairs without regenerating them",
    )
    execute_judge.add_argument("--run-dir", type=Path, default=DEFAULT_JUDGE_CONTINUATION_DIR)
    args = parser.parse_args(argv)
    if args.command == "prepare":
        result = prepare_pilot(
            source_run_dir=args.source_run_dir,
            dataset_path=args.dataset,
            run_dir=args.run_dir,
            cost_cap_usd=args.cost_cap_usd,
        )
        print(json.dumps({"run_dir": result["run_dir"], "preflight": result["preflight"]}, ensure_ascii=False, indent=2))
    elif args.command == "execute":
        result = asyncio.run(execute_pilot(args.run_dir))
        print(json.dumps({"status": result["status"], "question_ids": result["question_ids"], "metrics": result["metrics_repaired_minus_original_v6"]}, ensure_ascii=False, indent=2))
    elif args.command == "prepare-judge-continuation":
        result = prepare_judge_continuation(
            pilot_dir=args.pilot_dir,
            run_dir=args.run_dir,
            cost_cap_usd=args.cost_cap_usd,
            judge_output_tokens=args.judge_output_tokens,
        )
        print(json.dumps({"run_dir": result["run_dir"], "preflight": result["preflight"]}, ensure_ascii=False, indent=2))
    else:
        result = asyncio.run(execute_judge_continuation(args.run_dir))
        print(json.dumps({"status": result["status"], "question_ids": result["question_ids"], "metrics": result["metrics_repaired_minus_original_v6"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

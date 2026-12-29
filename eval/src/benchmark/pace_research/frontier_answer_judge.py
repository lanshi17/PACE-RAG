"""Sequential independent Judge + safety review for frozen frontier answers."""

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

from benchmark.config import load_environment
from benchmark.pace_research.llm_client import build_client, complete_once
from benchmark.pace_research.paired_framework_run import render_context
from benchmark.pace_research.transport import ObservationSink
from benchmark.qa.judge import (
    JudgeConfig,
    _validate_safety_payload,
    build_judge_messages,
    build_safety_messages,
    is_exact_source_substring,
    validate_claim_assessments,
)

PREFLIGHT = Path("docs/archive/2026-11-29/pace-frontier-answer-preflight-v2.json")
GENERATION = Path("eval/src/benchmark/results/pace_research/frontier_answer_generation_v1/results.jsonl")
DATASET = dataset_path("prenatal-qa-unified62-seed42")
DEFAULT_OUT = Path("eval/src/benchmark/results/pace_research/frontier_answer_judge_v1")
INTERVAL_SECONDS = 1800.0
ATTEMPT_LEDGER_POLICY = "append-only request history; explicit resume retries failed targets"
CLAIM_PROTOCOL = "claim_quote_judge_plus_fail_closed_quote_reconciliation-v2"
CLAIM_QUOTE_POLICY = "invalid positive context quotes are downgraded to evidence_insufficient and audited"


def _sha(value: Any) -> str:
    raw = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _write(path: Path, payload: dict[str, Any]) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def _validate_scores(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"scores", "rationale", "claim_assessments"}:
        raise ValueError("judge response fields must be scores, rationale, claim_assessments")
    scores = value["scores"]
    expected = {"faithfulness", "answer_relevance", "completeness", "answer_correctness"}
    if not isinstance(scores, dict) or set(scores) != expected:
        raise ValueError("judge scores have missing or extra dimensions")
    normalized: dict[str, float] = {}
    for key, score in scores.items():
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0.0 <= float(score) <= 1.0:
            raise ValueError(f"invalid score for {key}")
        normalized[key] = float(score)
    if not isinstance(value["rationale"], str) or not value["rationale"].strip():
        raise ValueError("judge rationale must be nonempty")
    return {"scores": normalized, "rationale": value["rationale"].strip()}


def _next_attempt_number(rows: list[dict[str, Any]], question_id: str, kind: str) -> int:
    prior_attempts = sum(
        str(row.get("question_id")) == question_id and str(row.get("kind")) == kind
        for row in rows
    )
    return prior_attempts + 1


def _reconcile_context_quote(assessment: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    quote = assessment["context_quote"]
    verdict = assessment.get("verdict")
    updated = dict(assessment)
    updated["context_quote"] = ""
    action = "cleared_optional_quote"
    if verdict == "expressed_supported":
        updated["verdict"] = "evidence_insufficient"
        reason = updated.get("reason")
        if isinstance(reason, str) and reason.strip():
            updated["reason"] = (
                reason.strip()
                + " Context quote did not bind exactly to retrieved evidence;"
                " support was conservatively downgraded to evidence_insufficient."
            )
        action = "downgraded_supported_claim"
    audit = {
        "must_have_index": assessment.get("must_have_index"),
        "original_verdict": verdict,
        "revised_verdict": updated.get("verdict"),
        "action": action,
        "submitted_context_quote": quote,
    }
    return updated, audit


def _reconcile_invalid_context_quotes(
    assessments: Any, context: str
) -> tuple[Any, list[dict[str, Any]]]:
    if not isinstance(assessments, list):
        return assessments, []
    reconciled: list[Any] = []
    audit: list[dict[str, Any]] = []
    for assessment in assessments:
        if not isinstance(assessment, dict) or not isinstance(assessment.get("context_quote"), str):
            reconciled.append(assessment)
            continue
        quote = assessment["context_quote"]
        verdict = assessment.get("verdict")
        if quote and is_exact_source_substring(quote, context):
            reconciled.append(assessment)
            continue
        if not quote.strip() and verdict != "expressed_supported":
            reconciled.append(assessment)
            continue
        updated, audit_entry = _reconcile_context_quote(assessment)
        reconciled.append(updated)
        audit.append(audit_entry)
    return reconciled, audit


def _build_summary(
    targets: list[tuple[str, str]], rows: list[dict[str, Any]]
) -> dict[str, Any]:
    planned = set(targets)
    scored = {
        (str(row.get("question_id")), str(row.get("kind")))
        for row in rows
        if row.get("status") == "scored"
    }
    completed = planned & scored
    return {
        "claim_judge_rows": sum(kind == "claim_judge" for _qid, kind in completed),
        "safety_judge_rows": sum(kind == "safety_judge" for _qid, kind in completed),
        "scored_attempts": sum(
            row.get("status") == "scored"
            and not row.get("reused_identical_messages")
            for row in rows
        ),
        "reused_targets": sum(
            bool(row.get("reused_identical_messages")) for row in rows
        ),
        "failed_attempts": sum(
            row.get("status") != "scored"
            and not row.get("reused_identical_messages")
            for row in rows
        ),
        "completed_targets": len(completed),
        "planned_targets": len(planned),
        "all_scored": planned.issubset(scored),
    }


def _reuse_judge_result(
    *,
    question_id: str,
    case_id: str,
    arm: str | None,
    kind: str,
    messages_sha256: str,
    answer_sha256: str,
    context_sha256: str,
    source: dict[str, Any],
    attempt: int,
) -> dict[str, Any]:
    """Copy a score only when the complete Judge message hash is identical."""
    if source.get("kind") != kind or source.get("messages_sha256") != messages_sha256:
        raise ValueError("judge result reuse requires identical kind and exact message hash")
    result: dict[str, Any] = {
        "question_id": question_id,
        "case_id": case_id,
        "arm": arm,
        "kind": kind,
        "attempt": attempt,
        "messages_sha256": messages_sha256,
        "answer_sha256": answer_sha256,
        "context_sha256": context_sha256,
        "model": source.get("model"),
        "status": "scored",
        "reused_identical_messages": True,
        "reused_from_question_id": source.get("question_id"),
        "reused_from_context_sha256": source.get("context_sha256"),
        "elapsed_seconds": 0.0,
    }
    for key in ("score", "safety", "claim_quote_reconciliations"):
        if key in source:
            result[key] = source[key]
    if "score" not in result and "safety" not in result:
        raise ValueError("scored source row has no reusable score payload")
    return result


async def run(*, preflight_path: Path = PREFLIGHT, generation_path: Path = GENERATION,
              dataset_path: Path = DATASET, output_dir: Path = DEFAULT_OUT,
              interval_seconds: float = INTERVAL_SECONDS, resume: bool = False,
              model_override: str | None = None) -> dict[str, Any]:
    if interval_seconds < 1800:
        raise ValueError("frontier judge requires at least 1800 seconds between requests")
    preflight = json.loads(preflight_path.read_text())
    generation_rows = [json.loads(line) for line in generation_path.read_text().splitlines() if line.strip()]
    generated = {str(row["question_id"]): row for row in generation_rows}
    dataset = {str(row["question_id"]): row for row in json.loads(dataset_path.read_text())}
    targets = []
    for frozen in preflight["rows"]:
        qid = str(frozen["question_id"])
        case_id = str(frozen.get("case_id") or qid)
        answer = generated.get(qid)
        if (
            not answer
            or answer.get("status")
            not in {"response_received", "reused_identical_messages"}
            or answer.get("finish_reason") != "completed"
        ):
            raise ValueError(f"missing complete generation: {qid}")
        if answer.get("messages_sha256") != frozen.get("messages_sha256") or answer.get("context_sha256") != frozen.get("context_sha256"):
            raise ValueError(f"frozen generation binding mismatch: {qid}")
        if case_id not in dataset:
            raise ValueError(f"dataset is missing paired case: {case_id}")
        targets.extend(((qid, "claim_judge"), (qid, "safety_judge")))
    manifest_path = output_dir / "manifest.json"
    result_path = output_dir / "results.jsonl"
    prior_rows: list[dict[str, Any]] = []
    prior_manifest_mtime: float | None = None
    existing_manifest: dict[str, Any] | None = None
    if output_dir.exists():
        if not resume or not manifest_path.exists() or not result_path.exists():
            raise FileExistsError(f"existing output requires explicit compatible --resume: {output_dir}")
        prior_manifest_mtime = manifest_path.stat().st_mtime
        existing_manifest = json.loads(manifest_path.read_text())
        assert existing_manifest is not None
        if existing_manifest.get("in_flight"):
            raise RuntimeError("previous Judge request has unknown in-flight state; reconcile before resume")
        if int(existing_manifest.get("planned_requests", -1)) != len(targets):
            raise ValueError("resume target count does not match the existing run")
        if (
            existing_manifest.get("preflight_sha256") != _sha(preflight_path.read_bytes())
            or existing_manifest.get("generation_sha256") != _sha(generation_path.read_bytes())
            or existing_manifest.get("dataset_sha256") != _sha(dataset_path.read_bytes())
            or float(existing_manifest.get("interval_seconds", interval_seconds)) > interval_seconds
        ):
            raise ValueError("resume inputs/model interval do not match the existing run")
        prior_rows = [json.loads(line) for line in result_path.read_text().splitlines() if line.strip()]
        external_rows = sum(
            row.get("status") != "scored"
            or not row.get("reused_identical_messages")
            for row in prior_rows
        )
        if int(existing_manifest.get("external_requests", -1)) != external_rows:
            raise RuntimeError("resume request count does not match the saved attempt ledger")
        expected_ledger_rows = int(
            existing_manifest.get("ledger_rows", len(prior_rows))
        )
        if expected_ledger_rows != len(prior_rows):
            raise RuntimeError("resume ledger row count does not match results.jsonl")
    elif resume:
        raise FileNotFoundError("cannot resume because output directory does not exist")
    load_environment()
    config = JudgeConfig(require_claim_quotes=True, max_output_tokens=4500)
    model = model_override or config.resolve_model()
    if existing_manifest is not None and existing_manifest.get("model") != model:
        raise ValueError("resume model does not match the existing run")
    api_key = os.getenv(config.resolve_api_key_env(), "").strip()
    api_base = config.resolve_api_base()
    if not api_key or not api_base:
        raise RuntimeError("judge API configuration is incomplete")
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "artifact": "pace-frontier-answer-judge",
        "status": "running",
        "model": model,
        "preflight_sha256": _sha(preflight_path.read_bytes()),
        "generation_sha256": _sha(generation_path.read_bytes()),
        "dataset_sha256": _sha(dataset_path.read_bytes()),
        "interval_seconds": interval_seconds,
        "planned_requests": len(targets),
        "external_requests": len(prior_rows),
        "ledger_rows": len(prior_rows),
        "prior_attempt_count": len(prior_rows),
        "in_flight": None,
        "last_request_epoch": None,
        "resume_count": 0,
        "mixing_policy": "exploratory gpt-5 answer judge; never merge into an unrelated formal ledger",
        "protocol": CLAIM_PROTOCOL,
        "claim_quote_policy": CLAIM_QUOTE_POLICY,
        "attempt_ledger_policy": ATTEMPT_LEDGER_POLICY,
    }
    if prior_rows:
        manifest = json.loads(manifest_path.read_text())
        manifest["status"] = "running"
        manifest["interval_seconds"] = interval_seconds
        manifest["resume_count"] = int(manifest.get("resume_count", 0)) + 1
        manifest["prior_attempt_count"] = len(prior_rows)
        manifest.setdefault("ledger_rows", len(prior_rows))
        manifest["attempt_ledger_policy"] = ATTEMPT_LEDGER_POLICY
        prior_protocol = manifest.get("protocol")
        if prior_protocol and prior_protocol != CLAIM_PROTOCOL:
            history = list(manifest.get("protocol_history", []))
            if prior_protocol not in history:
                history.append(prior_protocol)
            manifest["protocol_history"] = history
        manifest["protocol"] = CLAIM_PROTOCOL
        manifest["claim_quote_policy"] = CLAIM_QUOTE_POLICY
        manifest["in_flight"] = None
        if not manifest.get("last_request_epoch"):
            # Earlier runner version did not persist a request epoch. The
            # finalized manifest mtime is a conservative lower bound on when
            # the preceding request ended; wait a full interval from it.
            manifest["last_request_epoch"] = prior_manifest_mtime
        _write(manifest_path, manifest)
    else:
        manifest.update({
            "external_requests": 0,
        "in_flight": None,
        })
        _write(manifest_path, manifest)
    client = build_client(base_url=api_base, api_key=api_key, timeout_seconds=180, observation=ObservationSink())
    last_start: float | None = None
    rows: list[dict[str, Any]] = list(prior_rows)
    completed = {
        (str(row.get("question_id")), str(row.get("kind")))
        for row in prior_rows
        if row.get("status") == "scored"
    }
    reusable_by_messages = {
        str(row.get("messages_sha256")): row
        for row in prior_rows
        if row.get("status") == "scored"
        and not row.get("reused_identical_messages")
    }
    try:
        for qid, kind in targets:
            if (qid, kind) in completed:
                continue
            frozen = next(row for row in preflight["rows"] if str(row["question_id"]) == qid)
            answer_row = generated[qid]
            case_id = str(frozen.get("case_id") or qid)
            answer = str(answer_row["text"])
            # A score may be copied only when the full Judge prompt is known to
            # be identical. The prompt is built below, so compute its hash
            # once without sending a request.
            gold = dataset[case_id]
            context = render_context(frozen["contexts"], version="common-evidence-v1")
            if kind == "claim_judge":
                system, user = build_judge_messages(
                    question=str(gold["question"]),
                    answer=answer,
                    context=context,
                    gold_answer=str(gold.get("gold_answer", "")),
                    must_have_statements=[str(value) for value in gold.get("must_have_statements", [])],
                    config=config,
                )
            else:
                system, user = build_safety_messages(
                    question=str(gold["question"]),
                    answer=answer,
                    safety_flags=[str(value) for value in gold.get("safety_flags", [])],
                    config=config,
                )
            judge_messages_sha256 = _sha({"system": system, "user": user})
            source = reusable_by_messages.get(judge_messages_sha256)
            if source is not None:
                attempt = _next_attempt_number(rows, qid, kind)
                reused = _reuse_judge_result(
                    question_id=qid,
                    case_id=case_id,
                    arm=frozen.get("arm"),
                    kind=kind,
                    messages_sha256=judge_messages_sha256,
                    answer_sha256=_sha(answer.encode()),
                    context_sha256=frozen["context_sha256"],
                    source=source,
                    attempt=attempt,
                )
                rows.append(reused)
                completed.add((qid, kind))
                reusable_by_messages[judge_messages_sha256] = reused
                with result_path.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(reused, ensure_ascii=False, sort_keys=True) + "\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                manifest["ledger_rows"] = int(manifest.get("ledger_rows", 0)) + 1
                manifest["last_reuse"] = {
                    "question_id": qid,
                    "kind": kind,
                    "reused_from_question_id": source.get("question_id"),
                    "messages_sha256": judge_messages_sha256,
                }
                _write(manifest_path, manifest)
                continue
            if last_start is not None:
                await asyncio.sleep(max(0.0, interval_seconds - (time.monotonic() - last_start)))
            elif manifest.get("last_request_epoch"):
                await asyncio.sleep(
                    max(
                        0.0,
                        interval_seconds
                        - (time.time() - float(manifest.get("last_request_epoch") or 0)),
                    )
                )
            if kind == "claim_judge":
                system, user = build_judge_messages(
                    question=str(gold["question"]),
                    answer=answer,
                    context=context,
                    gold_answer=str(gold.get("gold_answer", "")),
                    must_have_statements=[str(value) for value in gold.get("must_have_statements", [])],
                    config=config,
                )
                max_output = 4500
            else:
                system, user = build_safety_messages(
                    question=str(gold["question"]),
                    answer=answer,
                    safety_flags=[str(value) for value in gold.get("safety_flags", [])],
                    config=config,
                )
                max_output = 1800
            request_row: dict[str, Any] = {
                "question_id": qid,
                "case_id": case_id,
                "arm": frozen.get("arm"),
                "kind": kind,
                "attempt": _next_attempt_number(rows, qid, kind),
                "messages_sha256": _sha({"system": system, "user": user}),
                "answer_sha256": _sha(answer.encode()),
                "context_sha256": frozen["context_sha256"],
                "model": model,
                "status": "request_error",
            }
            manifest["in_flight"] = {"question_id": qid, "kind": kind, "messages_sha256": request_row["messages_sha256"]}
            _write(manifest_path, manifest)
            last_start = time.monotonic()
            manifest["last_request_epoch"] = time.time()
            response_text: str | None = None
            try:
                result = await complete_once(
                    client,
                    model=model,
                    system_prompt=system,
                    user_prompt=user,
                    max_output_tokens=max_output,
                    text_format={"type": "json_object"},
                )
                request_row.update({key: result.get(key) for key in ("request_id", "request_model", "response_model", "finish_reason", "usage")})
                response_text = str(result.get("text") or "")
                request_row["response_sha256"] = _sha(response_text.encode())
                if result.get("finish_reason") != "completed":
                    request_row["status"] = "incomplete_response"
                elif result.get("response_model") not in {model, model.removesuffix(":stable")}:
                    request_row["status"] = "unexpected_model"
                else:
                    parsed = json.loads(response_text)
                    if kind == "claim_judge":
                        normalized = _validate_scores(parsed)
                        assessments, quote_audit = _reconcile_invalid_context_quotes(
                            parsed["claim_assessments"], context
                        )
                        normalized["claim_assessments"] = validate_claim_assessments(
                            assessments,
                            expected_count=len(gold.get("must_have_statements", [])),
                            answer=answer,
                            context=context,
                            require_quotes=True,
                        )
                        request_row["score"] = normalized
                        if quote_audit:
                            request_row["claim_quote_reconciliations"] = quote_audit
                    else:
                        request_row["safety"] = _validate_safety_payload(parsed)
                    request_row["status"] = "scored"
            except Exception as exc:
                request_row["status"] = "contract_or_request_error"
                request_row["error"] = f"{type(exc).__name__}: {exc}"
            if request_row["status"] != "scored" and response_text:
                request_row["rejected_response_text"] = response_text
            request_row["elapsed_seconds"] = round(time.monotonic() - last_start, 3)
            rows.append(request_row)
            manifest["ledger_rows"] = int(manifest.get("ledger_rows", 0)) + 1
            with result_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(request_row, ensure_ascii=False, sort_keys=True) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            manifest["external_requests"] += 1
            manifest["in_flight"] = None
            manifest["last_request"] = {"question_id": qid, "kind": kind, "status": request_row["status"]}
            if request_row["status"] != "scored":
                manifest["status"] = "aborted_on_contract_or_request_error"
                _write(manifest_path, manifest)
                return manifest
            completed.add((qid, kind))
            reusable_by_messages[judge_messages_sha256] = request_row
            _write(manifest_path, manifest)
    finally:
        await client.close()
    manifest["summary"] = _build_summary(targets, rows)
    manifest["status"] = "scored" if manifest["summary"]["all_scored"] else "incomplete"
    _write(manifest_path, manifest)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--preflight", type=Path, default=PREFLIGHT)
    parser.add_argument("--generation", type=Path, default=GENERATION)
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--interval-seconds", type=float, default=INTERVAL_SECONDS)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--model", help="explicit exploratory judge model; use a separate output directory")
    args = parser.parse_args()
    print(json.dumps(asyncio.run(run(preflight_path=args.preflight, generation_path=args.generation, dataset_path=args.dataset, output_dir=args.output_dir, interval_seconds=args.interval_seconds, resume=args.resume, model_override=args.model)), ensure_ascii=False))

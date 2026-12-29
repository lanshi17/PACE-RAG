"""Sequential, resumable generation against a frozen answer-level preflight.

The runner validates all message hashes before sending, persists an append-only
attempt ledger, and stops on incomplete or failed responses. Resume is explicit
and never retries an unknown in-flight request.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

from benchmark.config.environment import load_environment
from benchmark.pace_research.llm_client import build_client, complete_once
from benchmark.pace_research.transport import ObservationSink

MIN_INTERVAL_SECONDS = 600.0
MODEL = "gpt-6-luna:stable"
_SUCCESS_STATUSES = frozenset({"response_received", "reused_identical_messages"})


def _canonical_sha(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_preflight(payload: dict[str, Any]) -> None:
    if payload.get("status") != "ready_no_requests" or payload.get("external_requests") != 0:
        raise ValueError("preflight must be ready and have made no requests")
    rows = payload.get("rows") or []
    if len(rows) != payload.get("question_count") or not rows:
        raise ValueError("preflight question count mismatch")
    ids = [str(row.get("question_id") or "") for row in rows]
    if len(set(ids)) != len(ids) or any(not value for value in ids):
        raise ValueError("question IDs must be unique and nonempty")
    for row in rows:
        system, user = str(row.get("system_prompt") or ""), str(row.get("user_prompt") or "")
        if not system or not user:
            raise ValueError(f"empty messages for {row['question_id']}")
        if _canonical_sha({"system": system, "user": user}) != row.get("messages_sha256"):
            raise ValueError(f"message hash mismatch for {row['question_id']}")
        if _canonical_sha(row.get("contexts") or []) != row.get("context_sha256"):
            raise ValueError(f"context hash mismatch for {row['question_id']}")
        if not row.get("selection_budget", {}).get("within_budget"):
            raise ValueError(f"selection budget exceeded for {row['question_id']}")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _successful_response(row: dict[str, Any]) -> bool:
    return row.get("status") in _SUCCESS_STATUSES and bool(str(row.get("text") or "").strip())


def _reuse_result(target: dict[str, Any], source: dict[str, Any], *, attempt: int) -> dict[str, Any]:
    if target.get("messages_sha256") != source.get("messages_sha256"):
        raise ValueError("cannot reuse a generation across different frozen messages")
    return {
        "question_id": str(target["question_id"]),
        "case_id": target.get("case_id", target["question_id"]),
        "arm": target.get("arm"),
        "attempt": attempt,
        "messages_sha256": target["messages_sha256"],
        "context_sha256": target["context_sha256"],
        "text": source["text"],
        "finish_reason": source.get("finish_reason"),
        "model": source.get("model"),
        "request_model": source.get("request_model"),
        "response_model": source.get("response_model"),
        "usage": source.get("usage"),
        "status": "reused_identical_messages",
        "reused_from_question_id": source.get("question_id"),
        "reused_from_context_sha256": source.get("context_sha256"),
        "source_generation_status": source.get("status"),
        "elapsed_seconds": 0.0,
    }


async def run(
    *,
    preflight_path: Path,
    output_dir: Path,
    interval_seconds: float = MIN_INTERVAL_SECONDS,
    resume: bool = False,
) -> dict[str, Any]:
    if interval_seconds < MIN_INTERVAL_SECONDS:
        raise ValueError("interval must be at least 600 seconds")
    payload = json.loads(preflight_path.read_text())
    validate_preflight(payload)
    manifest_path = output_dir / "manifest.json"
    results_path = output_dir / "results.jsonl"
    preflight_sha = hashlib.sha256(preflight_path.read_bytes()).hexdigest()
    runner_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    prior_rows: list[dict[str, Any]] = []
    prior_manifest: dict[str, Any] | None = None
    last_request_finished_epoch: float | None = None

    if output_dir.exists():
        if not resume or not manifest_path.is_file() or not results_path.is_file():
            raise FileExistsError(
                f"existing output requires a compatible explicit --resume: {output_dir}"
            )
        prior_manifest = json.loads(manifest_path.read_text())
        assert prior_manifest is not None
        if prior_manifest.get("in_flight"):
            raise RuntimeError(
                "previous generation request has unknown in-flight state; reconcile before resume"
            )
        if (
            prior_manifest.get("preflight_sha256") != preflight_sha
            or prior_manifest.get("model") != MODEL
            or int(prior_manifest.get("planned_requests", -1)) != len(payload["rows"])
            or float(prior_manifest.get("interval_seconds", interval_seconds)) > interval_seconds
        ):
            raise ValueError("resume inputs, model, target count or interval do not match")
        prior_rows = [
            json.loads(line)
            for line in results_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        # Reused rows are ledger entries but not external requests.
        external_rows = sum(
            row.get("status") != "reused_identical_messages" for row in prior_rows
        )
        if int(prior_manifest.get("external_requests", -1)) != external_rows:
            raise RuntimeError(
                "resume request count does not match the saved attempt ledger"
            )
        expected_ledger_rows = int(
            prior_manifest.get("ledger_rows", prior_manifest.get("external_requests", -1))
        )
        if expected_ledger_rows != len(prior_rows):
            raise RuntimeError("resume ledger row count does not match results.jsonl")
        target_ids = {str(row["question_id"]) for row in payload["rows"]}
        if any(str(row.get("question_id")) not in target_ids for row in prior_rows):
            raise ValueError("attempt ledger contains a target outside the preflight")
        finished = prior_manifest.get("last_request_finished_epoch")
        last_request_finished_epoch = (
            float(finished)
            if isinstance(finished, (int, float)) and not isinstance(finished, bool)
            else manifest_path.stat().st_mtime
        )
    elif resume:
        raise FileNotFoundError("cannot resume because output directory does not exist")

    env = load_environment()
    if not env.api_key or not env.api_base:
        raise RuntimeError("RAG_API_KEY and RAG_API_BASE are required")
    output_dir.mkdir(parents=True, exist_ok=True)
    results_path.touch(exist_ok=True)
    if prior_manifest is None:
        manifest: dict[str, Any] = {
            "artifact": "pace-frontier-answer-generation",
            "status": "running",
            "model": MODEL,
            "interval_seconds": interval_seconds,
            "preflight_sha256": preflight_sha,
            "initial_runner_sha256": payload.get("answer_runner_sha256"),
            "active_runner_sha256": runner_sha,
            "planned_requests": len(payload["rows"]),
            "external_requests": 0,
            "ledger_rows": 0,
            "in_flight": None,
            "last_request_finished_epoch": None,
            "resume_count": 0,
            "mixing_policy": "exploratory gpt-6-luna only; do not merge with formal GPT-5 scores",
        }
    else:
        manifest = dict(prior_manifest)
        manifest["status"] = "running"
        manifest["interval_seconds"] = interval_seconds
        manifest["resume_count"] = int(manifest.get("resume_count", 0)) + 1
        manifest.setdefault("ledger_rows", len(prior_rows))
        manifest.setdefault("initial_runner_sha256", payload.get("answer_runner_sha256"))
        manifest["active_runner_sha256"] = runner_sha
        manifest["in_flight"] = None
    _write_json(manifest_path, manifest)

    client = build_client(
        base_url=env.api_base,
        api_key=env.api_key,
        timeout_seconds=180,
        observation=ObservationSink(),
    )
    latest_by_target = {str(row["question_id"]): row for row in prior_rows}
    reusable_by_messages: dict[str, dict[str, Any]] = {}
    for result_row in prior_rows:
        if _successful_response(result_row):
            reusable_by_messages[str(result_row.get("messages_sha256"))] = result_row
    last_start: float | None = None
    try:
        for row in payload["rows"]:
            target_id = str(row["question_id"])
            latest = latest_by_target.get(target_id)
            if latest and _successful_response(latest):
                continue
            reusable = reusable_by_messages.get(str(row["messages_sha256"]))
            if reusable is not None:
                attempt = sum(
                    str(item.get("question_id")) == target_id for item in prior_rows
                ) + 1
                result_row = _reuse_result(row, reusable, attempt=attempt)
                with results_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(result_row, ensure_ascii=False, sort_keys=True) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                prior_rows.append(result_row)
                latest_by_target[target_id] = result_row
                manifest["ledger_rows"] = int(manifest.get("ledger_rows", 0)) + 1
                manifest["last_reuse"] = {
                    "question_id": target_id,
                    "case_id": row.get("case_id", target_id),
                    "arm": row.get("arm"),
                    "reused_from_question_id": reusable.get("question_id"),
                    "messages_sha256": row["messages_sha256"],
                }
                _write_json(manifest_path, manifest)
                continue
            if last_start is not None:
                await asyncio.sleep(
                    max(0.0, interval_seconds - (time.monotonic() - last_start))
                )
            elif last_request_finished_epoch is not None:
                await asyncio.sleep(
                    max(0.0, interval_seconds - (time.time() - last_request_finished_epoch))
                )

            attempt = sum(
                str(item.get("question_id")) == target_id for item in prior_rows
            ) + 1
            manifest["in_flight"] = {
                "question_id": target_id,
                "messages_sha256": row["messages_sha256"],
                "attempt": attempt,
            }
            manifest["last_request_started_epoch"] = time.time()
            _write_json(manifest_path, manifest)
            last_start = time.monotonic()
            try:
                result = await complete_once(
                    client,
                    model=MODEL,
                    system_prompt=row["system_prompt"],
                    user_prompt=row["user_prompt"],
                    max_output_tokens=4500,
                )
                result_row: dict[str, Any] = {
                    "question_id": target_id,
                    "case_id": row.get("case_id", target_id),
                    "arm": row.get("arm"),
                    "attempt": attempt,
                    "messages_sha256": row["messages_sha256"],
                    "context_sha256": row["context_sha256"],
                    **result,
                }
                if result.get("finish_reason") != "completed" or not str(
                    result.get("text") or ""
                ).strip():
                    result_row["status"] = "incomplete_generation"
                elif result.get("response_model") not in {"gpt-6-luna", MODEL}:
                    result_row["status"] = "unexpected_model"
                else:
                    result_row["status"] = "response_received"
            except Exception as exc:  # preserve the attempt, then stop
                result_row = {
                    "question_id": target_id,
                    "case_id": row.get("case_id", target_id),
                    "arm": row.get("arm"),
                    "attempt": attempt,
                    "messages_sha256": row["messages_sha256"],
                    "context_sha256": row["context_sha256"],
                    "status": "request_error",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            result_row["elapsed_seconds"] = round(time.monotonic() - last_start, 3)
            with results_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(result_row, ensure_ascii=False, sort_keys=True) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            prior_rows.append(result_row)
            latest_by_target[target_id] = result_row
            manifest["ledger_rows"] = int(manifest.get("ledger_rows", 0)) + 1
            if _successful_response(result_row):
                reusable_by_messages[str(row["messages_sha256"])] = result_row
            manifest["external_requests"] = int(manifest["external_requests"]) + 1
            manifest["in_flight"] = None
            manifest["last_request_finished_epoch"] = time.time()
            manifest["last_request"] = {
                "question_id": target_id,
                "case_id": row.get("case_id", target_id),
                "arm": row.get("arm"),
                "status": result_row["status"],
            }
            _write_json(manifest_path, manifest)
            last_request_finished_epoch = float(manifest["last_request_finished_epoch"])
            if result_row["status"] != "response_received":
                manifest["status"] = "aborted_on_request_or_contract_error"
                _write_json(manifest_path, manifest)
                return manifest
    finally:
        await client.close()

    completed_targets = sum(
        _successful_response(row) for row in latest_by_target.values()
    )
    manifest["summary"] = {
        "planned_targets": len(payload["rows"]),
        "completed_targets": completed_targets,
        "reused_targets": sum(
            row.get("status") == "reused_identical_messages"
            for row in latest_by_target.values()
        ),
        "all_completed": completed_targets == len(payload["rows"]),
    }
    manifest["status"] = (
        "completed" if completed_targets == len(payload["rows"]) else "incomplete"
    )
    _write_json(manifest_path, manifest)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--preflight", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--interval-seconds", type=float, default=MIN_INTERVAL_SECONDS)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            asyncio.run(
                run(
                    preflight_path=args.preflight,
                    output_dir=args.output_dir,
                    interval_seconds=args.interval_seconds,
                    resume=args.resume,
                )
            ),
            ensure_ascii=False,
        )
    )

"""Low-rate, resumable GPT-5 route watcher for a frozen formal run."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from benchmark.config import load_environment
from benchmark.pace_research.llm_client import build_client, complete_once
from benchmark.pace_research.paired_framework_run import execute_run

MIN_WATCH_INTERVAL_SECONDS = 1800.0
DEFAULT_MAX_INTERVAL_SECONDS = 14400.0

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _next_backoff_interval(current: float, maximum: float) -> float:
    """Double failed-probe spacing while keeping a finite ceiling."""
    if current <= 0 or maximum <= 0:
        raise ValueError("backoff intervals must be positive")
    return min(float(maximum), max(float(current) * 2.0, MIN_WATCH_INTERVAL_SECONDS))


async def watch(
    state_path: Path,
    *,
    interval_seconds: float = MIN_WATCH_INTERVAL_SECONDS,
    max_attempts: int = 12,
    max_interval_seconds: float = DEFAULT_MAX_INTERVAL_SECONDS,
) -> dict:
    if float(interval_seconds) < MIN_WATCH_INTERVAL_SECONDS:
        raise ValueError("formal route watcher requires at least 1800 seconds")
    if float(max_interval_seconds) < float(interval_seconds):
        raise ValueError("max_interval_seconds must be at least interval_seconds")
    if int(max_attempts) <= 0:
        raise ValueError("max_attempts must be positive")
    load_environment()
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    state.setdefault("artifact", "gpt5-route-watch")
    state.setdefault("model", "gpt-5")
    state.setdefault("route", os.getenv("JUDGE_API_BASE", "").strip() or os.environ["RAG_API_BASE"])
    base_interval = max(float(state.get("interval_seconds", interval_seconds)), MIN_WATCH_INTERVAL_SECONDS)
    state["interval_seconds"] = base_interval
    state.setdefault("current_interval_seconds", base_interval)
    state.setdefault("max_interval_seconds", float(max_interval_seconds))
    state.setdefault("max_attempts", int(max_attempts))
    state.setdefault("attempts", [])
    state.setdefault("started_at_utc", _now())
    if state.get("status") in {"formal_execution_running", "formal_execution_finished"}:
        return state
    state["status"] = "watching"
    _write(state_path, state)
    run_dir = Path(state["formal_run_dir"])
    while len(state["attempts"]) < int(state["max_attempts"]):
        wait_interval = max(
            float(state.get("current_interval_seconds", state["interval_seconds"])),
            MIN_WATCH_INTERVAL_SECONDS,
        )
        await asyncio.sleep(wait_interval)
        attempt = len(state["attempts"]) + 1
        row = {"attempt": attempt, "started_at_utc": _now(), "wait_interval_seconds": wait_interval}
        client = build_client(
            base_url=state["route"],
            api_key=os.getenv("JUDGE_API_KEY", "").strip() or os.environ["RAG_API_KEY"],
            timeout_seconds=180,
            observation=None,
        )
        try:
            response = await complete_once(
                client,
                model="gpt-5",
                system_prompt="Return only OK.",
                user_prompt="Route availability probe.",
                max_output_tokens=128,
                reasoning_effort="minimal",
            )
            row.update(
                {
                    "status": "available" if response.get("finish_reason") == "completed" and str(response.get("text", "")).strip() == "OK" else "invalid",
                    "request_id": response.get("request_id"),
                    "response_model": response.get("response_model"),
                    "finish_reason": response.get("finish_reason"),
                    "text": str(response.get("text", ""))[:100],
                    "usage": response.get("usage"),
                }
            )
        except Exception as exc:
            row.update(
                {
                    "status": "error",
                    "error_type": type(exc).__name__,
                    "error": str(exc)[:1000],
                    "http_status": getattr(exc, "status_code", None),
                }
            )
        finally:
            await client.close()
        row["finished_at_utc"] = _now()
        state["attempts"].append(row)
        state["current_interval_seconds"] = (
            _next_backoff_interval(wait_interval, float(state["max_interval_seconds"]))
            if row["status"] != "available"
            else base_interval
        )
        _write(state_path, state)
        if row["status"] != "available":
            continue
        state["status"] = "probe_succeeded_waiting_for_formal_start"
        _write(state_path, state)
        await asyncio.sleep(float(state["current_interval_seconds"]))
        state["status"] = "formal_execution_running"
        state["formal_started_at_utc"] = _now()
        _write(state_path, state)
        try:
            state["formal_result"] = await asyncio.to_thread(execute_run, run_dir)
            state["status"] = "formal_execution_finished"
        except Exception as exc:
            state["status"] = "formal_execution_error"
            state["formal_error"] = f"{type(exc).__name__}: {exc}"
        state["finished_at_utc"] = _now()
        _write(state_path, state)
        return state
    state["status"] = "watch_exhausted"
    state["finished_at_utc"] = _now()
    _write(state_path, state)
    return state


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--interval-seconds", type=float, default=MIN_WATCH_INTERVAL_SECONDS)
    parser.add_argument("--max-interval-seconds", type=float, default=DEFAULT_MAX_INTERVAL_SECONDS)
    parser.add_argument("--max-attempts", type=int, default=12)
    args = parser.parse_args()
    asyncio.run(
        watch(
            args.state,
            interval_seconds=args.interval_seconds,
            max_attempts=args.max_attempts,
            max_interval_seconds=args.max_interval_seconds,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

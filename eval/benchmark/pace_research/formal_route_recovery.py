"""Wait for the relay rate floor, probe formal GPT-5 once, then launch a frozen run if available."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from benchmark.pace_research.llm_client import build_client, complete_once
from benchmark.pace_research.paired_framework_run import execute_run, _validate_frozen_run

REPO = Path(__file__).resolve().parents[3]


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def run(*, run_dir: Path, rate_anchor_results: Path, record_path: Path,
              interval_seconds: float = 600.0) -> dict[str, Any]:
    if interval_seconds < 600:
        raise ValueError('formal route probe requires at least 600-second request spacing')
    if not rate_anchor_results.is_file():
        raise FileNotFoundError(f'missing previous request record: {rate_anchor_results}')
    protocol, _, _, _ = _validate_frozen_run(run_dir)
    if protocol['protocol']['judge_model'] != 'gpt-5':
        raise ValueError('frozen formal run does not bind GPT-5 as the Judge')
    last_completed = rate_anchor_results.stat().st_mtime
    remaining = max(0.0, interval_seconds - (time.time() - last_completed))
    if remaining:
        await asyncio.sleep(remaining)
    base = os.getenv('JUDGE_API_BASE', '').strip() or os.environ['RAG_API_BASE']
    key = os.getenv('JUDGE_API_KEY', '').strip() or os.environ['RAG_API_KEY']
    client = build_client(base_url=base, api_key=key, timeout_seconds=180, observation=None)
    payload: dict[str, Any] = {
        'artifact': 'formal-gpt5-route-recovery-and-launch',
        'status': 'probe_started',
        'probe_model': 'gpt-5',
        'request_interval_seconds': interval_seconds,
        'previous_request_result': str(rate_anchor_results),
        'previous_result_mtime_utc': datetime.fromtimestamp(last_completed, timezone.utc).isoformat(),
        'route': base,
        'formal_run_dir': str(run_dir),
        'formal_run_scope': protocol['evaluation_scope'],
        'formal_request_count_upper_bound': json.loads((run_dir / 'preflight.json').read_text())['max_requests'],
        'started_at_utc': _now(),
    }
    _write(record_path, payload)
    try:
        try:
            probe = await complete_once(client, model='gpt-5', system_prompt='Return only OK.',
                                        user_prompt='Route availability probe.', max_output_tokens=128,
                                        reasoning_effort='minimal')
            if probe.get('finish_reason') != 'completed' or str(probe.get('text', '')).strip() != 'OK':
                payload.update(status='probe_invalid_response', request_id=probe.get('request_id'),
                               response_model=probe.get('response_model'), finish_reason=probe.get('finish_reason'),
                               usage=probe.get('usage'), probe_text=str(probe.get('text', ''))[:200],
                               probe_completed_at_utc=_now(), formal_execution_started=False)
                _write(record_path, payload)
                return payload
            payload.update(status='probe_response_received', request_id=probe.get('request_id'),
                           response_model=probe.get('response_model'), finish_reason=probe.get('finish_reason'),
                           usage=probe.get('usage'), probe_text=str(probe.get('text', ''))[:200],
                           probe_completed_at_utc=_now())
        except Exception as exc:
            body = getattr(exc, 'body', None)
            error = body.get('error', {}) if isinstance(body, dict) else {}
            payload.update(status='probe_request_error', error_type=type(exc).__name__,
                           error=str(exc)[:1000], http_status=getattr(exc, 'status_code', None),
                           gateway_error_code=error.get('code') if isinstance(error, dict) else None,
                           probe_completed_at_utc=_now(), formal_execution_started=False)
            _write(record_path, payload)
            return payload
    finally:
        await client.close()
    _write(record_path, payload)
    # Keep the formal request at least one complete pacing interval after the
    # probe. The official paired runner then paces every subsequent request.
    await asyncio.sleep(interval_seconds)
    payload['status'] = 'formal_execution_started'
    payload['formal_execution_started_at_utc'] = _now()
    _write(record_path, payload)
    print('GPT-5 probe succeeded; launching frozen formal run.', flush=True)
    try:
        result = await asyncio.to_thread(execute_run, run_dir)
        payload['status'] = 'formal_execution_finished'
        payload['formal_execution_result'] = result
    except Exception as exc:
        payload['status'] = 'formal_execution_error'
        payload['formal_execution_error'] = f'{type(exc).__name__}: {exc}'
    payload['formal_execution_finished_at_utc'] = _now()
    _write(record_path, payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--rate-anchor-results', type=Path, required=True)
    parser.add_argument('--record', type=Path, required=True)
    parser.add_argument('--interval-seconds', type=float, default=600)
    args = parser.parse_args()
    result = asyncio.run(run(run_dir=args.run_dir, rate_anchor_results=args.rate_anchor_results,
                             record_path=args.record, interval_seconds=args.interval_seconds))
    print(json.dumps({'status': result['status'], 'request_id': result.get('request_id'),
                      'formal_execution_started': result.get('formal_execution_started_at_utc') is not None,
                      'formal_run_dir': result.get('formal_run_dir')}, ensure_ascii=False))
    return 0 if result['status'] != 'probe_request_error' else 2


if __name__ == '__main__':
    raise SystemExit(main())

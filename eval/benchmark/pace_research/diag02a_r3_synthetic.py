"""DIAG-02A-R3 无观测合成来源对照（仅 loopback、假 key、零外部请求）。

针对 R2 残余反例：没有真实响应头观测、且 SDK 异常的 cause/context 丢失时，
仅凭 ``exception.response`` / 状态码 / 类名不得判为真实 HTTP 响应。

六个场景 = 三位置（生成、答案 Judge、安全 Judge）× 两种（无 response、
SDK 构造 response=500 + 候选 ID）。注入发生在**真实 SDK 调用点**，随后仍走
真实适配器、单元执行、动态预留、结算、partial 与账本，不伪造适配结果。

用法::

    .venv/bin/python -m benchmark.pace_research.diag02a_r3_synthetic \
        --out <new-dir> --base-report <pytest-report.txt> --local-id <new-local-id>
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence
from unittest.mock import patch

from benchmark.pace_research.pace_eval import DEFAULT_POOL_CACHE, _Stub, run_gated
from benchmark.pace_research.diag02a_r2_matrix import (
    _binding,
    _local_acceptance,
    _spec,
)
from benchmark.pace_research.run_gate import build_record, plan_requests

REPO = Path(__file__).resolve().parents[3]
POSITIONS = ("generation", "answer_judge", "safety")
CANDIDATE_REQUEST_ID = "sdk-candidate-only"


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _install_loopback_guard() -> list[str]:
    """审计钩子：记录并阻止任何非 loopback 连接（只读保障，不改仓库代码）。"""
    attempts: list[str] = []

    def guard(event: str, args: tuple) -> None:
        if event != "socket.connect" or not isinstance(args[1], tuple):
            return
        host = str(args[1][0])
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = host == "localhost"
        if not local:
            attempts.append(host)
            raise RuntimeError("R3 synthetic runner blocks non-loopback connections")

    sys.addaudithook(guard)
    return attempts


def _make_exception(position: str, constructed: bool, request: Any, response: Any):
    """构造与 SDK 实际抛出形状一致的异常，并显式清空 cause/context。"""
    if position == "generation":
        from openai import APIConnectionError

        exc = APIConnectionError(
            message="injected SDK failure without observed headers", request=request
        )
        exc.status_code = 500
    else:
        import litellm

        exc = litellm.InternalServerError(
            message="injected SDK failure without observed headers",
            llm_provider="openai",
            model="gpt-5",
            response=response,
        )
    exc.response = response if constructed else None
    exc.__cause__ = None
    exc.__context__ = None
    return exc


def _install_injection(position: str, exc: BaseException, calls: list[str]):
    """在真实 SDK 调用点注入；安全 Judge 之前的答案 Judge 仍需真实通过。"""
    import litellm
    from openai.resources.responses import AsyncResponses

    original_judge = litellm.responses

    async def generation_failure(*args: Any, **kwargs: Any):
        calls.append("generation")
        raise exc from None

    def judge_failure(**kwargs: Any):
        if position == "safety" and not calls:
            calls.append("answer_passthrough")
            return original_judge(**kwargs)
        calls.append(position)
        raise exc from None

    if position == "generation":
        return patch.object(AsyncResponses, "create", generation_failure)
    return patch.object(litellm, "responses", judge_failure)


def _read_case(case_dir: Path, position: str) -> dict[str, Any]:
    payload = json.loads((case_dir / "run" / "units.json").read_text(encoding="utf-8"))
    unit = next(item for item in payload["units"] if item["status"] != "not_started")
    key = "safety_judge" if position == "safety" else position
    meta = unit.get(key) or {}
    evidence = meta.get("error_evidence") or {}
    ledger = [
        json.loads(line)
        for line in (case_dir / "run" / "ledger.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    errors = [entry for entry in ledger if entry.get("event") == "error"]
    partial_unit = None
    for line in (case_dir / "run" / "units.partial.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if record.get("stage") == "unit_pre_scoring":
            partial_unit = record.get("unit")
    partial_meta = (partial_unit or {}).get(key) or {}
    settlement_detail = (meta.get("settlement") or {}).get("detail") or {}
    return {
        "payload": payload,
        "unit": unit,
        "meta": meta,
        "evidence": evidence,
        "error": errors[0] if errors else None,
        "n_errors": len(errors),
        "partial_evidence": partial_meta.get("error_evidence"),
        "settlement_evidence": settlement_detail.get("error_evidence"),
        "sealed": bool(list((case_dir / "run").glob("*.closed.json"))),
    }


def _expected(constructed: bool) -> dict[str, Any]:
    return {
        "sent_status": "unknown",
        "http_status": None,
        "http_response_observed": False,
        "upstream_request_id": None,
        "upstream_request_id_source": None,
        "candidate_status_code": 500 if constructed else None,
        "candidate_request_id": CANDIDATE_REQUEST_ID if constructed else None,
        "synthesized_status_code": 500,
    }


def run_case(
    *,
    position: str,
    constructed: bool,
    out: Path,
    local_id: str,
    base_report: Path,
    binding: Mapping[str, Any],
) -> dict[str, Any]:
    name = f"{position}-{'constructed' if constructed else 'none'}"
    case_dir = out / name
    case_dir.mkdir()
    stub = _Stub()
    url = stub.start()
    import httpx

    request = httpx.Request("POST", url + "/responses")
    response = httpx.Response(
        500, headers={"x-request-id": CANDIDATE_REQUEST_ID}, request=request
    )
    exc = _make_exception(position, constructed, request, response)
    calls: list[str] = []

    qids = ["PU-L4-001"] if position == "safety" else ["PU-L1-001"]
    planned = plan_requests(
        question_ids=qids,
        safety_question_ids=qids if position == "safety" else [],
        arms=["P", "A11", "S_mmr"],
        repeats=1,
    )
    spec = _spec(
        local_id=local_id,
        name=name,
        qids=qids,
        url=url,
        binding=binding,
        planned_requests=planned["planned_requests"],
    )
    record = build_record(
        spec=spec,
        local_acceptance=_local_acceptance(base_report),
        pool_cache=DEFAULT_POOL_CACHE,
        policy={"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"},
    )
    acceptance_path = case_dir / f"{name}.acceptance.json"
    acceptance_path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    try:
        with _install_injection(position, exc, calls):
            payload = run_gated(
                spec=spec,
                acceptance_path=acceptance_path,
                out_dir=case_dir / "run",
                api_key_override=f"{local_id}-fixture-key",
            )
    finally:
        stub.stop()

    observed = _read_case(case_dir, position)
    evidence = observed["evidence"]
    meta = observed["meta"]
    error = observed["error"] or {}
    expected = _expected(constructed)
    checks: list[dict[str, Any]] = []

    def check(name_: str, ok: bool, detail: str) -> None:
        checks.append({"assertion": name_, "ok": bool(ok), "detail": None if ok else detail})

    check("sent_status", meta.get("sent_status") == expected["sent_status"],
          f"sent_status={meta.get('sent_status')}")
    check("http_status_null", evidence.get("http_status") == expected["http_status"],
          f"http_status={evidence.get('http_status')}")
    check("http_response_not_observed",
          evidence.get("http_response_observed") == expected["http_response_observed"],
          f"observed={evidence.get('http_response_observed')}")
    check("upstream_request_id_null",
          evidence.get("upstream_request_id") == expected["upstream_request_id"],
          f"upstream={evidence.get('upstream_request_id')}")
    check("upstream_source_null",
          evidence.get("upstream_request_id_source") == expected["upstream_request_id_source"],
          f"source={evidence.get('upstream_request_id_source')}")
    check("candidate_status", evidence.get("candidate_status_code") == expected["candidate_status_code"],
          f"candidate_status={evidence.get('candidate_status_code')}")
    check("candidate_request_id",
          evidence.get("candidate_request_id") == expected["candidate_request_id"],
          f"candidate_id={evidence.get('candidate_request_id')}")
    check("synthesized_retained",
          evidence.get("synthesized_status_code") == expected["synthesized_status_code"],
          f"synthesized={evidence.get('synthesized_status_code')}")
    check("status_source_not_real", evidence.get("status_source") != "http_response",
          f"status_source={evidence.get('status_source')}")
    check("meta_request_id_null", meta.get("request_id") is None,
          f"meta request_id={meta.get('request_id')}")
    check("usage_unknown",
          all((meta.get("usage") or {}).get(f) is None
              for f in ("prompt_tokens", "completion_tokens", "total_tokens")),
          f"usage={meta.get('usage')}")
    check("settlement_cost_null",
          (meta.get("settlement") or {}).get("actual_cost_usd") is None,
          "settlement cost not null")
    check("ledger_single_error", observed["n_errors"] == 1, f"n_errors={observed['n_errors']}")
    check("ledger_sent_null", error.get("sent") is None, f"ledger sent={error.get('sent')}")
    check("ledger_request_id_null", error.get("request_id") is None,
          f"ledger request_id={error.get('request_id')}")
    check("ledger_cost_null", error.get("actual_cost_usd") is None,
          f"ledger cost={error.get('actual_cost_usd')}")
    check("evidence_equal_four",
          observed["evidence"] is not None
          and observed["evidence"] == observed["partial_evidence"]
          == observed["settlement_evidence"] == error.get("error_evidence"),
          "unit/partial/settlement/ledger evidence differ")
    check("hard_stop", payload.get("hard_stop") is True, "not hard stopped")
    check("later_units_not_started",
          payload.get("not_started_units") == 2,
          f"not_started={payload.get('not_started_units')}")
    check("ledger_sealed", observed["sealed"] is True, "ledger not sealed")
    check("no_retry_single_settlement", observed["n_errors"] == 1, "multiple settlements")
    check("unit_status_failed", observed["unit"]["status"].endswith("_failed"),
          f"unit status={observed['unit']['status']}")
    check("injection_calls", bool(calls), "no SDK injection happened")

    return {
        "case": name,
        "position": position,
        "constructed": constructed,
        "dir": str(case_dir),
        "exception_type": type(exc).__name__,
        "exception_chain": evidence.get("exception_chain"),
        "actual_fixture_http_requests": len(stub.requests),
        "injected_sdk_calls": calls,
        "reserved_requests": payload.get("actual_requests"),
        "unit_status": observed["unit"]["status"],
        "hard_stop": payload.get("hard_stop"),
        "not_started_units": payload.get("not_started_units"),
        "sent_status": meta.get("sent_status"),
        "meta_request_id": meta.get("request_id"),
        "http_status": evidence.get("http_status"),
        "http_response_observed": evidence.get("http_response_observed"),
        "status_source": evidence.get("status_source"),
        "upstream_request_id": evidence.get("upstream_request_id"),
        "candidate_status_code": evidence.get("candidate_status_code"),
        "candidate_request_id": evidence.get("candidate_request_id"),
        "synthesized_status_code": evidence.get("synthesized_status_code"),
        "ledger_sent": error.get("sent"),
        "ledger_request_id": error.get("request_id"),
        "cost_usd": error.get("actual_cost_usd"),
        "sealed": observed["sealed"],
        "checks": checks,
        "ok": all(item["ok"] for item in checks),
    }


def preflight(out: Path, base_report: Path, local_id: str) -> list[str]:
    problems: list[str] = []
    if not str(local_id).strip():
        problems.append("local-id 不得为空（需独立新本地 ID）")
    if out.exists():
        problems.append(f"输出根目录已存在，拒绝写入: {out}")
    if not base_report.is_file():
        problems.append(f"基础回归报告不存在: {base_report}")
    elif base_report.stat().st_size == 0:
        problems.append(f"基础回归报告为空: {base_report}")
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DIAG-02A-R3 无观测合成来源对照")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--base-report", type=Path, required=True)
    parser.add_argument("--local-id", required=True)
    args = parser.parse_args(argv)

    problems = preflight(args.out, args.base_report, args.local_id)
    if problems:
        print(json.dumps({"status": "refused", "problems": problems, "writes": 0,
                          "local_http_requests": 0}, ensure_ascii=False))
        return 2

    nonloopback = _install_loopback_guard()
    args.out.mkdir(parents=True)
    binding = _binding()
    results = [
        run_case(
            position=position,
            constructed=constructed,
            out=args.out,
            local_id=args.local_id,
            base_report=args.base_report,
            binding=binding,
        )
        for position in POSITIONS
        for constructed in (False, True)
    ]
    checks = [item for case in results for item in case["checks"]]
    evidence = {
        "artifact": "pace_diag02ar3_synthetic_origin",
        "local_id": args.local_id,
        "checked_at": _now(),
        "base_report": str(args.base_report.resolve()),
        "base_report_sha256": _sha(args.base_report),
        "n_cases": len(results),
        "n_injections": sum(
            1
            for case in results
            for call in case["injected_sdk_calls"]
            if call != "answer_passthrough"
        ),
        "passthrough_calls": sum(
            case["injected_sdk_calls"].count("answer_passthrough") for case in results
        ),
        "actual_fixture_http_requests": sum(case["actual_fixture_http_requests"] for case in results),
        "network_nonloopback_attempts": nonloopback,
        "n_checks": len(checks),
        "n_failed": sum(1 for item in checks if not item["ok"]),
        "ok": all(case["ok"] for case in results),
        "cases": results,
    }
    (args.out / "synthetic-origin.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "ok": evidence["ok"],
        "cases": evidence["n_cases"],
        "injections": evidence["n_injections"],
        "actual_fixture_http_requests": evidence["actual_fixture_http_requests"],
        "n_checks": evidence["n_checks"],
        "n_failed": evidence["n_failed"],
    }, ensure_ascii=False))
    return 0 if evidence["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
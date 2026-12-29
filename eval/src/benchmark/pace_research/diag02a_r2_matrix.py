"""DIAG-02A-R2 本地矩阵入口（仅 loopback、假 key、零外部请求）。

用法::

    .venv/bin/python -m benchmark.pace_research.diag02a_r2_matrix \
        --out <new-dir> --base-report <pytest-report.txt> \
        --local-id local-diag02ar2 --scenario-set ten|provenance|all

行为：
- 所有冲突检查（输出根、验收、运行目录、矩阵/断言文件、基础报告）先于任何写入；
  任一冲突即拒绝（退出码 2、零写入、零本地请求）。
- 每个场景用真实 SDK + loopback 夹具跑完整门禁/执行/结算路径，生成新账本。
- 运行后自动断言：请求数、状态、错误证据在 unit/partial/settlement/ledger 逐对象一致、
  发送/HTTP 状态/ID 来源、费用未知、后续 not_started、账本封存、无重试。
  断言不通过时退出码 1（不会以 0 登记失败结果）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from benchmark.pace_research import pace_eval
from benchmark.pace_research.diagnostics_support import (
    ledger_entries,
    ledger_error_evidence,
    ledger_seal,
    ledger_settlements,
)
from benchmark.pace_research.run_gate import build_record, plan_requests

REPO = Path(__file__).resolve().parents[4]
META = Path("eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata")

TEN_SCENARIOS: tuple[tuple[str, dict[str, Any], list[str]], ...] = (
    ("normal", {}, ["PU-L1-001", "PU-L4-001"]),
    ("gen-429", {"generate_status": 429}, ["PU-L1-001"]),
    ("gen-500", {"generate_status": 500}, ["PU-L1-001"]),
    ("judge-429", {"judge_status": 429}, ["PU-L1-001"]),
    ("judge-500", {"judge_status": 500}, ["PU-L1-001"]),
    ("safety-429", {"safety_status": 429}, ["PU-L4-001"]),
    ("safety-500", {"safety_status": 500}, ["PU-L4-001"]),
    ("gen-disconnect", {"generate_disconnect": True}, ["PU-L1-001"]),
    ("judge-disconnect", {"judge_disconnect": True}, ["PU-L1-001"]),
    ("safety-disconnect", {"safety_disconnect": True}, ["PU-L4-001"]),
)

PROVENANCE_SCENARIOS: tuple[tuple[str, dict[str, Any], list[str]], ...] = (
    ("gen-truncate", {"generate_truncate": True}, ["PU-L1-001"]),
    ("judge-truncate", {"judge_truncate": True}, ["PU-L1-001"]),
    ("safety-truncate", {"safety_truncate": True}, ["PU-L4-001"]),
)

KIND_BY_POSITION = {
    "generation": "generate",
    "answer_judge": "judge_answer",
    "safety": "judge_safety",
}


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _binding() -> dict[str, Any]:
    """元数据绑定（只读打开冻结库，不写 WAL/SHM/journal）。"""
    names = [
        "schema.json",
        "anchor-metadata.jsonl",
        "relations.jsonl",
        "comparison-config.json",
        "source-family-review.json",
        "source-catalog.jsonl",
        "role-review-corrections.jsonl",
        "coverage.json",
    ]
    files = {name: _sha(REPO / META / name) for name in names}
    db = (REPO / "eval/src/benchmark/data/evidence_store/evidence.sqlite3").resolve()
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        texts = {
            row[0]: row[1]
            for row in con.execute("select source_id, text_sha256 from source_documents")
        }
    finally:
        con.close()
    return {
        "version": "pace-metadata-20261030-v3",
        "dir": str(META),
        "files": files,
        "source_text_sha256": texts,
        "family_review_sha256": files["source-family-review.json"],
    }


def _local_acceptance(base_report: Path) -> dict[str, Any]:
    return {
        "report_path": str(base_report.resolve()),
        "report_sha256": _sha(base_report),
        "exit_code": 0,
        "completed_at": _now(),
    }


def _spec(
    *,
    local_id: str,
    name: str,
    qids: Sequence[str],
    url: str,
    binding: Mapping[str, Any],
    planned_requests: int,
) -> dict[str, Any]:
    safety = ["PU-L4-001"] if "PU-L4-001" in qids else []
    return {
        "batch_id": f"{local_id}-{name}",
        "question_ids": list(qids),
        "safety_question_ids": safety,
        "arms": ["P", "A11", "S_mmr"],
        "k": 16,
        "token_budget": 8192,
        "max_per_source": 2,
        "mmr_lambda": 0.7,
        "repeats": 1,
        "gen_model": "gpt-5",
        "judge_model": "gpt-5",
        "provider": "openai",
        "api_base": url,
        "endpoints": {
            "generate": {"method": "POST", "path": "/v1/responses"},
            "judge": {"method": "POST", "path": "/v1/responses"},
        },
        "gen_max_output_tokens": 4096,
        "judge_max_output_tokens": 4096,
        "message_overhead_tokens": 16,
        "planned_requests": planned_requests,
        "cost_cap_usd": 1.0,
        "prices": {"input": 1.25, "cached_input": 0.125, "output": 10.0, "tier": "Standard"},
        "safety_judge": bool(safety),
        "local_fixture": True,
        "metadata": dict(binding),
    }


def _planned_paths(out: Path, names: Sequence[str]) -> list[Path]:
    planned: list[Path] = [out]
    for name in names:
        planned.extend(
            [
                out / f"{name}.acceptance.json",
                out / f"local-{name}",
            ]
        )
    planned.extend([out / "local-matrix.json", out / "assertions.json", out / "summary.json"])
    return planned


def preflight(
    *,
    out: Path,
    names: Sequence[str],
    base_report: Path,
    base_exit_code: int,
    local_id: str,
) -> list[str]:
    """所有冲突检查；必须在创建目录/写任何文件之前调用。"""
    problems: list[str] = []
    if not str(local_id).strip():
        problems.append("local-id 不得为空（需独立新本地 ID）")
    if out.exists():
        problems.append(f"输出根目录已存在，拒绝写入: {out}")
    for path in _planned_paths(out, names):
        if path.exists():
            problems.append(f"计划路径已存在: {path}")
    if not base_report.is_file():
        problems.append(f"基础回归报告不存在: {base_report}")
    elif base_report.stat().st_size == 0:
        problems.append(f"基础回归报告为空: {base_report}")
    if base_exit_code != 0:
        problems.append(f"基础回归报告退出码非 0: {base_exit_code}")
    return problems


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _partial_unit(run_dir: Path) -> dict[str, Any] | None:
    path = run_dir / "units.partial.jsonl"
    if not path.is_file():
        return None
    found = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if record.get("stage") == "unit_pre_scoring":
            found = record.get("unit")
    return found


def _position_meta(unit: Mapping[str, Any], position: str) -> dict[str, Any]:
    if position == "safety":
        return dict(unit.get("safety_judge") or {})
    return dict(unit.get(position) or {})


def _collect(run_dir: Path, payload: Mapping[str, Any], position: str) -> dict[str, Any]:
    units = list(payload.get("units") or [])
    executed = [unit for unit in units if unit.get("status") != "not_started"]
    unit = executed[0] if executed else (units[0] if units else {})
    meta = _position_meta(unit, position)
    partial_unit = _partial_unit(run_dir)
    partial_meta = _position_meta(partial_unit, position) if partial_unit else {}
    settlements = ledger_settlements(run_dir)
    kind = KIND_BY_POSITION[position]
    matching = [
        entry
        for entry in settlements
        if entry.get("kind") == kind and entry.get("error_evidence")
    ]
    settlement = matching[-1] if matching else {}
    settlement_detail = (meta.get("settlement") or {}).get("detail") or {}
    return {
        "unit_status": unit.get("status"),
        "unit": unit,
        "position_meta": meta,
        "evidence": meta.get("error_evidence"),
        "partial_evidence": partial_meta.get("error_evidence"),
        "settlement_evidence": settlement_detail.get("error_evidence"),
        "ledger_evidence": settlement.get("error_evidence"),
        "ledger_entry": settlement,
        "usage": meta.get("usage"),
        "settlement": meta.get("settlement"),
        "settlements": settlements,
        "reserve_kinds": [
            entry.get("kind")
            for entry in ledger_entries(run_dir)
            if entry.get("event") == "reserve"
        ],
        "seal": ledger_seal(run_dir),
        "ledger_has_evidence": ledger_error_evidence(run_dir),
    }


def _expected(name: str) -> dict[str, Any]:
    if name == "normal":
        return {
            "requests": 15,
            "completed": 6,
            "not_started": 0,
            "failure": None,
        }
    position = (
        "generation"
        if name.startswith("gen-")
        else ("answer_judge" if name.startswith("judge-") else "safety")
    )
    status = {
        "generation": "generation_failed",
        "answer_judge": "answer_judge_failed",
        "safety": "safety_failed",
    }[position]
    if name.endswith("429"):
        http_status, sent_status, body_complete = 429, "sent", True
    elif name.endswith("500"):
        http_status, sent_status, body_complete = 500, "sent", True
    elif name.endswith("disconnect"):
        http_status, sent_status, body_complete = None, "unknown", None
    else:  # truncate：真实 200 响应头 + 正文未完整
        http_status, sent_status, body_complete = 200, "unknown", False
    return {
        "requests": {"generation": 1, "answer_judge": 2, "safety": 3}[position],
        "completed": 0,
        "not_started": 2,
        "failure": {
            "position": position,
            "status": status,
            "http_status": http_status,
            "sent_status": sent_status,
            "body_complete": body_complete,
        },
    }


def _check(
    checks: list[dict[str, Any]],
    name: str,
    condition: bool,
    detail: str,
    **extra: Any,
) -> None:
    checks.append(
        {
            "assertion": name,
            "ok": bool(condition),
            "detail": None if condition else detail,
            **extra,
        }
    )


def _assert_scenario(
    *,
    name: str,
    run_dir: Path,
    payload: Mapping[str, Any],
    collected: Mapping[str, Any],
    expected: Mapping[str, Any],
) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    _check(checks, "requests", payload.get("actual_requests") == expected["requests"],
           f"actual_requests={payload.get('actual_requests')} expected={expected['requests']}")
    _check(checks, "completed_units", payload.get("completed_units") == expected["completed"],
           f"completed_units={payload.get('completed_units')} expected={expected['completed']}")
    _check(checks, "not_started_units",
           payload.get("not_started_units") == expected["not_started"],
           f"not_started={payload.get('not_started_units')} expected={expected['not_started']}")
    _check(checks, "ledger_sealed", collected.get("seal") is not None, "缺少 *.closed.json")

    failure = expected.get("failure")
    if failure is None:
        units = list(payload.get("units") or [])
        completed = [unit for unit in units if unit.get("status") == "completed"]
        _check(checks, "normal_all_completed", len(completed) == 6, f"completed={len(completed)}")
        safety_units = [unit for unit in completed if unit.get("question_id") == "PU-L4-001"]
        _check(checks, "safety_judge_present",
               bool(safety_units) and all(unit.get("safety_judge") for unit in safety_units),
               "安全单元缺 safety_judge 证据")
        _check(checks, "legal_negative_safety_final_zero",
               any(
                   unit.get("scoring", {}).get("final_score") == 0.0
                   and unit.get("scoring", {}).get("safety_violation") is True
                   for unit in safety_units
               ),
               "未验证合法负面安全 final=0")
        reserve_kinds = list(collected.get("reserve_kinds") or [])
        _check(checks, "safety_requests_in_ledger", reserve_kinds.count("judge_safety") == 3,
               f"judge_safety reservations={reserve_kinds.count('judge_safety')}")
        _check(checks, "no_error_settlements",
               all(entry.get("event") == "response" for entry in collected.get("settlements") or []),
               "正常场景出现错误结算")
        _check(checks, "no_error_evidence", not collected.get("ledger_has_evidence"),
               "正常场景出现 error_evidence")
        return checks

    position = str(failure["position"])
    meta = collected.get("position_meta") or {}
    evidence = collected.get("evidence") or {}
    _check(checks, "unit_status", collected.get("unit_status") == failure["status"],
           f"unit_status={collected.get('unit_status')} expected={failure['status']}")
    _check(checks, "hard_stop", payload.get("hard_stop") is True, "未在首异常后硬停")
    _check(checks, "evidence_position", bool(evidence), f"{position} 缺 error_evidence")
    _check(checks, "sent_status", meta.get("sent_status") == failure["sent_status"],
           f"sent_status={meta.get('sent_status')} expected={failure['sent_status']}")
    _check(checks, "http_status", evidence.get("http_status") == failure["http_status"],
           f"http_status={evidence.get('http_status')} expected={failure['http_status']}")
    _check(checks, "http_response_observed",
           bool(evidence.get("http_response_observed")) == bool(failure["http_status"]),
           f"http_response_observed={evidence.get('http_response_observed')}")
    _check(checks, "response_body_complete",
           evidence.get("response_body_complete") == failure["body_complete"],
           f"response_body_complete={evidence.get('response_body_complete')} "
           f"expected={failure['body_complete']}")
    if not failure["body_complete"]:
        _check(checks, "not_recorded_completed_success",
               meta.get("sent_status") != "not_sent" and payload.get("completed_units") == 0,
               "正文未完整却记为 not_sent 或 completed")
    if failure["http_status"] in (429, 500):
        _check(checks, "status_source_real", evidence.get("status_source") == "http_response",
               f"status_source={evidence.get('status_source')}")
        _check(checks, "request_id_observed",
               bool(evidence.get("upstream_request_id"))
               and evidence.get("upstream_request_id_source") == "http_header",
               f"request_id={evidence.get('upstream_request_id')} "
               f"source={evidence.get('upstream_request_id_source')}")
    else:
        _check(checks, "status_source_not_claimed_real",
               evidence.get("status_source") != "http_response"
               or failure["http_status"] == 200,
               f"status_source={evidence.get('status_source')}")
        if failure["http_status"] is None:
            _check(checks, "actual_http_status_null", evidence.get("http_status") is None,
                   f"http_status={evidence.get('http_status')}")
    if name.endswith("truncate"):
        _check(checks, "truncated_id_from_header",
               bool(evidence.get("upstream_request_id")), "截断场景缺真实响应头 ID")
        if position in ("answer_judge", "safety"):
            _check(checks, "sdk_synthesized_code_retained",
                   evidence.get("synthesized_status_code") == 500
                   and evidence.get("candidate_status_code") == 500,
                   "litellm 合成 500 未保留或候选状态未单列")
            _check(checks, "candidate_not_promoted_to_upstream",
                   evidence.get("candidate_request_id")
                   != evidence.get("upstream_request_id"),
                   "候选 ID 冒充了上游 ID")

    # 四份证据逐对象一致：unit / partial / settlement / ledger。
    evidence_dicts = {
        "unit": collected.get("evidence"),
        "partial": collected.get("partial_evidence"),
        "settlement": collected.get("settlement_evidence"),
        "ledger": collected.get("ledger_evidence"),
    }
    _check(checks, "evidence_equal_across_four",
           all(value is not None for value in evidence_dicts.values())
           and all(value == collected.get("evidence") for value in evidence_dicts.values()),
           f"证据不一致: {{k: ('missing' if v is None else v.get('status_source')) "
           f"for k, v in evidence_dicts.items()}}")

    usage = collected.get("usage") or {}
    token_fields = ("prompt_tokens", "completion_tokens", "total_tokens")
    _check(checks, "usage_unknown",
           all(usage.get(field) is None for field in token_fields),
           f"usage={collected.get('usage')}")
    settlement = collected.get("settlement") or {}
    _check(checks, "settlement_cost_unknown", settlement.get("actual_cost_usd") is None,
           f"settlement actual_cost={settlement.get('actual_cost_usd')}")
    ledger_entry = collected.get("ledger_entry") or {}
    _check(checks, "ledger_cost_unknown",
           ledger_entry.get("actual_cost_usd") is None
           and ledger_entry.get("cost_label") == "费用未知",
           f"ledger cost={ledger_entry.get('actual_cost_usd')} "
           f"label={ledger_entry.get('cost_label')}")
    _check(checks, "ledger_sent_flag",
           ledger_entry.get("sent") == (True if failure["sent_status"] == "sent" else None),
           f"ledger sent={ledger_entry.get('sent')}")
    _check(checks, "no_retry_single_settlement",
           len([e for e in collected.get("settlements") or [] if e.get("kind") == KIND_BY_POSITION[position]])
           == 1,
           "同一位置出现多次结算（重试）")
    _check(checks, "later_units_not_started",
           all(
               unit.get("status") == "not_started"
               for unit in (payload.get("units") or [])
               if unit is not collected.get("unit")
           ),
           "首异常后仍有后续单元执行")
    _check(checks, "failure_record_written", (run_dir / "failure-record.json").is_file(),
           "缺少 failure-record.json")
    return checks


def _run_scenario(
    *,
    name: str,
    option: Mapping[str, Any],
    qids: Sequence[str],
    out: Path,
    local_id: str,
    base_report: Path,
    binding: Mapping[str, Any],
) -> dict[str, Any]:
    stub = pace_eval._Stub()
    stub.safety_script = ["negative", "positive", "positive"]
    stub.configure(**dict(option))
    url = stub.start()
    run_dir = out / f"local-{name}"
    try:
        safety = ["PU-L4-001"] if "PU-L4-001" in qids else []
        plan = plan_requests(
            question_ids=qids,
            safety_question_ids=safety,
            arms=["P", "A11", "S_mmr"],
            repeats=1,
        )
        spec = _spec(
            local_id=local_id,
            name=name,
            qids=qids,
            url=url,
            binding=binding,
            planned_requests=plan["planned_requests"],
        )
        record = build_record(
            spec=spec,
            local_acceptance=_local_acceptance(base_report),
            pool_cache=pace_eval.DEFAULT_POOL_CACHE,
            policy={"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"},
        )
        acceptance_path = out / f"{name}.acceptance.json"
        _write_json(acceptance_path, record)
        payload = pace_eval.run_gated(
            spec=spec,
            acceptance_path=acceptance_path,
            out_dir=run_dir,
            api_key_override=f"{local_id}-fixture-key",
        )
    finally:
        stub.stop()

    expected = _expected(name)
    position = (expected.get("failure") or {}).get("position") or "generation"
    collected = _collect(run_dir, payload, position)
    checks = _assert_scenario(
        name=name, run_dir=run_dir, payload=payload, collected=collected, expected=expected
    )
    return {
        "name": name,
        "dir": str(run_dir),
        "requests": payload.get("actual_requests"),
        "status": (payload.get("units") or [{}])[0].get("status"),
        "hard_stop": payload.get("hard_stop"),
        "completed": payload.get("completed_units"),
        "not_started": payload.get("not_started_units"),
        "evidence_position": position if collected.get("evidence") else None,
        "evidence": collected.get("evidence"),
        "sent": {
            slot: (_position_meta(collected.get("unit") or {}, slot)).get("sent_status")
            for slot in ("generation", "answer_judge", "safety")
        },
        "http": {
            slot: (_position_meta(collected.get("unit") or {}, slot)).get("http_status")
            for slot in ("generation", "answer_judge", "safety")
        },
        "request_id": {
            slot: (_position_meta(collected.get("unit") or {}, slot)).get("request_id")
            for slot in ("generation", "answer_judge")
        },
        "ledger_evidence": collected.get("ledger_has_evidence"),
        "sealed": collected.get("seal") is not None,
        "checks": checks,
        "ok": all(check["ok"] for check in checks),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DIAG-02A-R2 本地矩阵（零外部请求）")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--base-report", type=Path, required=True)
    parser.add_argument("--base-exit-code", type=int, default=0)
    parser.add_argument("--local-id", required=True)
    parser.add_argument(
        "--scenario-set", choices=("ten", "provenance", "all"), default="ten"
    )
    args = parser.parse_args(argv)

    if args.scenario_set == "ten":
        scenarios = TEN_SCENARIOS
    elif args.scenario_set == "provenance":
        scenarios = PROVENANCE_SCENARIOS
    else:
        scenarios = TEN_SCENARIOS + PROVENANCE_SCENARIOS
    names = [name for name, _option, _qids in scenarios]

    problems = preflight(
        out=args.out,
        names=names,
        base_report=args.base_report,
        base_exit_code=args.base_exit_code,
        local_id=args.local_id,
    )
    if problems:
        print(
            json.dumps(
                {
                    "status": "refused",
                    "problems": problems,
                    "writes": 0,
                    "local_http_requests": 0,
                },
                ensure_ascii=False,
            )
        )
        return 2

    args.out.mkdir(parents=True)
    binding = _binding()
    results = [
        _run_scenario(
            name=name,
            option=option,
            qids=qids,
            out=args.out,
            local_id=args.local_id,
            base_report=args.base_report,
            binding=binding,
        )
        for name, option, qids in scenarios
    ]
    all_checks = [check for result in results for check in result["checks"]]
    assertions = {
        "artifact": "pace_diag02ar2_assertions",
        "scenario_set": args.scenario_set,
        "local_id": args.local_id,
        "checked_at": _now(),
        "n_checks": len(all_checks),
        "n_passed": sum(1 for check in all_checks if check["ok"]),
        "n_failed": sum(1 for check in all_checks if not check["ok"]),
        "n_failed_scenarios": sum(1 for result in results if not result["ok"]),
        "checks": all_checks,
        "scenarios": [
            {"name": result["name"], "ok": result["ok"], "requests": result["requests"]}
            for result in results
        ],
    }
    summary = {
        "artifact": "pace_diag02ar2_local_matrix",
        "local_id": args.local_id,
        "base_report": str(args.base_report.resolve()),
        "base_report_sha256": _sha(args.base_report),
        "scenario_set": args.scenario_set,
        "local_http_requests": sum(int(result["requests"] or 0) for result in results),
        "external_model_requests": 0,
        "embedding_requests": 0,
        "ok": all(result["ok"] for result in results),
        "scenarios": [
            {
                "name": result["name"],
                "requests": result["requests"],
                "status": result["status"],
                "completed": result["completed"],
                "not_started": result["not_started"],
                "evidence_position": result["evidence_position"],
                "sealed": result["sealed"],
                "ok": result["ok"],
            }
            for result in results
        ],
    }
    _write_json(args.out / "local-matrix.json", results)
    _write_json(args.out / "assertions.json", assertions)
    _write_json(args.out / "summary.json", summary)
    print(
        json.dumps(
            {
                "ok": summary["ok"],
                "scenarios": len(results),
                "local_http_requests": summary["local_http_requests"],
                "n_checks": assertions["n_checks"],
                "n_failed": assertions["n_failed"],
            },
            ensure_ascii=False,
        )
    )
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

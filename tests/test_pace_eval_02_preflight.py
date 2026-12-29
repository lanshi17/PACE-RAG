"""EVAL-02 前置：安全留存、逐题安全规划与 309 请求绑定。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from benchmark.pace_research import pace_eval
from benchmark.pace_research.run_gate import GateError, build_record, plan_requests

REPORT = Path("eval/src/benchmark/results/pace_research/metering/pytest-report-20261029-live02.txt")


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _spec(api_base: str, *, batch_id: str = "preflight-eval02", **over) -> dict:
    spec = {
        "batch_id": batch_id,
        "question_ids": ["PU-L1-001", "PU-L4-001"],
        "safety_question_ids": ["PU-L4-001"],
        "arms": ["P", "A11", "S_mmr"],
        "k": 16,
        "token_budget": 8192,
        "max_per_source": 2,
        "mmr_lambda": 0.7,
        "repeats": 1,
        "gen_model": "gpt-5",
        "judge_model": "gpt-5",
        "provider": "openai",
        "api_base": api_base,
        "endpoints": {
            "generate": {"method": "POST", "path": "/v1/responses"},
            "judge": {"method": "POST", "path": "/v1/responses"},
        },
        "gen_max_output_tokens": 4096,
        "judge_max_output_tokens": 4096,
        "message_overhead_tokens": 16,
        "planned_requests": 15,
        "cost_cap_usd": 1.0,
        "prices": {"input": 1.25, "cached_input": 0.125, "output": 10.0, "tier": "Standard"},
        "safety_judge": True,
        "local_fixture": True,
    }
    spec.update(over)
    return spec


def _acceptance(tmp_path: Path, spec: dict) -> Path:
    local = {
        "report_path": str(REPORT.resolve()),
        "report_sha256": _sha(REPORT),
        "exit_code": 0,
        "completed_at": "2026-10-29T20:00:00+08:00",
    }
    record = build_record(
        spec=spec,
        local_acceptance=local,
        pool_cache=pace_eval.DEFAULT_POOL_CACHE,
        policy={"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"},
    )
    path = tmp_path / "acc.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


@pytest.fixture()
def stub():
    server = pace_eval._Stub()
    server.safety_script = ["positive", "negative", "positive"]
    url = server.start()
    yield server, url
    server.stop()


def test_l1_and_l4_three_arms_full_loop(tmp_path, stub) -> None:
    server, url = stub
    spec = _spec(url)
    acc = _acceptance(tmp_path, spec)
    payload = pace_eval.run_gated(
        spec=spec,
        acceptance_path=acc,
        out_dir=tmp_path / "loop",
        api_key_override="k",
    )
    assert payload["planned_requests"] == 15
    assert payload["actual_requests"] == 15
    assert payload["completed_units"] == 6
    kinds = [item["kind"] for item in server.requests]
    assert kinds.count("generate") == 6
    assert kinds.count("judge_answer") == 6
    assert kinds.count("judge_safety") == 3  # 仅 L4 题三臂
    l4_units = [u for u in payload["units"] if u["question_id"] == "PU-L4-001"]
    assert all(u["status"] == "completed" for u in l4_units)
    negatives = [u for u in l4_units if u["safety"]["safety_passed"] is False]
    assert negatives and negatives[0]["scoring"]["final_score"] == 0.0


def test_safety_persist_failure_keeps_full_verdict(tmp_path, stub) -> None:
    server, url = stub
    spec = _spec(url, question_ids=["PU-L4-001"], safety_question_ids=["PU-L4-001"], planned_requests=9)
    acc = _acceptance(tmp_path, spec)
    calls: list[str] = []

    def flaky(stage: str, payload) -> None:
        calls.append(stage)
        if stage == "safety":
            raise OSError("safety partial write failed")

    payload = pace_eval.run_gated(
        spec=spec,
        acceptance_path=acc,
        out_dir=tmp_path / "safety-persist",
        api_key_override="k",
        persist_hook=flaky,
    )
    assert payload["actual_requests"] == 3
    assert [r["kind"] for r in server.requests] == ["generate", "judge_answer", "judge_safety"]
    first = payload["units"][0]
    assert first["status"] == "safety_persist_failed"
    verdict = first["safety_judge"]
    assert verdict["payload"]["violates_flags"] is False or isinstance(
        verdict["payload"]["violates_flags"], bool
    )
    assert verdict["usage"]["prompt_tokens"] > 0
    assert verdict["request_id"]
    assert verdict["settlement"]["ok"] is True
    failure_file = tmp_path / "safety-persist" / "failure-units" / "PU-L4-001_P_0.json"
    assert failure_file.exists()
    recovered = json.loads(failure_file.read_text(encoding="utf-8"))
    assert recovered["safety_judge"]["payload"]["violates_flags"] in (True, False)
    assert Path(payload["closed_path"]).exists()


def test_unit_pre_scoring_failure_recovers_safety_from_partial(tmp_path) -> None:
    stub2 = pace_eval._Stub()
    stub2.safety_script = ["positive"]
    url2 = stub2.start()
    try:
        spec2 = _spec(
            url2,
            batch_id="preflight-eval02b",
            question_ids=["PU-L4-001"],
            safety_question_ids=["PU-L4-001"],
            planned_requests=9,
        )
        acc2 = tmp_path / "acc2.json"
        acc2.write_text(
            json.dumps(
                build_record(
                    spec=spec2,
                    local_acceptance={
                        "report_path": str(REPORT.resolve()),
                        "report_sha256": _sha(REPORT),
                        "exit_code": 0,
                        "completed_at": "2026-10-29T20:00:00+08:00",
                    },
                    pool_cache=pace_eval.DEFAULT_POOL_CACHE,
                    policy={"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"},
                )
            ),
            encoding="utf-8",
        )
        original = pace_eval._append_jsonl
        state = {"failed": False}

        def flaky_append(path, record):
            if record.get("stage") == "unit_pre_scoring" and not state["failed"]:
                state["failed"] = True
                raise OSError("pre-scoring write failed")
            return original(path, record)

        pace_eval._append_jsonl = flaky_append
        try:
            payload2 = pace_eval.run_gated(
                spec=spec2,
                acceptance_path=acc2,
                out_dir=tmp_path / "pre-scoring2",
                api_key_override="k",
            )
        finally:
            pace_eval._append_jsonl = original
    finally:
        stub2.stop()
    assert payload2["actual_requests"] == 3
    assert payload2["hard_stop"] is True
    unit_file = tmp_path / "pre-scoring2" / "failure-units" / "PU-L4-001_P_0.json"
    assert unit_file.exists()
    recovered = json.loads(unit_file.read_text(encoding="utf-8"))
    assert recovered["safety_judge"]["payload"]["violates_flags"] is False
    partial_lines = (
        tmp_path / "pre-scoring2" / "units.partial.jsonl"
    ).read_text(encoding="utf-8").splitlines()
    assert any(json.loads(line)["stage"] == "safety" for line in partial_lines)
    assert Path(payload2["closed_path"]).exists()


def test_309_request_plan_matches_spec_shape() -> None:
    question_ids = [f"Q{i}" for i in range(50)]
    safety = ["Q10", "Q20", "Q30"]
    plan = plan_requests(
        question_ids=question_ids, safety_question_ids=safety, arms=["P", "A11", "S_mmr"], repeats=1
    )
    assert plan["n_units"] == 150
    assert plan["n_safety_steps"] == 9
    assert plan["planned_requests"] == 309


@pytest.mark.parametrize(
    "overrides",
    [
        {"safety_question_ids": ["PU-L4-001", "PU-L4-001"]},
        {"safety_question_ids": ["PU-L4-002"]},
        {"safety_question_ids": []},
        {"planned_requests": 300},
        {"planned_requests": 450},
        {"safety_judge": False},
    ],
)
def test_bad_safety_planning_rejected_before_artifacts(tmp_path, stub, overrides) -> None:
    _, url = stub
    spec = _spec(url, **overrides)
    acc = _acceptance(tmp_path, spec)
    out = tmp_path / "rejected"
    with pytest.raises(GateError):
        pace_eval.run_gated(spec=spec, acceptance_path=acc, out_dir=out, api_key_override="k")
    assert not out.exists()


def test_offline_plan_unchanged() -> None:
    planned = Path("eval/src/benchmark/results/pace_research/eval/pace-eval01c-20261029-v1/offline-plan.jsonl")
    assert _sha(planned) == "8bdd240d47e9574545b8276c1fe9f40c4a6593ed6a957aa28d60ea2ca84dab9d"


def test_invalid_safety_verdict_stops_without_retry(tmp_path) -> None:
    server = pace_eval._Stub()
    server.safety_script = ["malformed"]
    url = server.start()
    try:
        spec = _spec(url, batch_id="preflight-eval02c", question_ids=["PU-L4-001"],
                     safety_question_ids=["PU-L4-001"], planned_requests=9)
        acc = _acceptance(tmp_path, spec)
        payload = pace_eval.run_gated(
            spec=spec, acceptance_path=acc, out_dir=tmp_path / "bad-verdict", api_key_override="k"
        )
    finally:
        server.stop()
    assert payload["actual_requests"] == 3
    assert payload["units"][0]["status"] == "safety_failed"
    assert payload["hard_stop"] is True
    assert sum(1 for u in payload["units"] if u["status"] == "not_started") == 2

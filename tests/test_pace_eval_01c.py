"""EVAL-01C：配置绑定、响应标识与异常留存封存。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from benchmark.pace_research import pace_eval
from benchmark.pace_research.judge_adapter import DEFAULT_DATASET, load_gold
from benchmark.pace_research.run_gate import GateError, build_record

REPORT = Path("eval/src/benchmark/results/pace_research/metering/pytest-report-20261029-eval01b.txt")


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _spec(api_base: str, **overrides) -> dict:
    spec = {
        "batch_id": "local-gate-01c",
        "question_ids": ["PU-L1-001"],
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
        "planned_requests": 6,
        "cost_cap_usd": 1.0,
        "prices": {"input": 1.25, "cached_input": 0.125, "output": 10.0, "tier": "Standard"},
        "safety_judge": False,
        "local_fixture": True,
    }
    spec.update(overrides)
    return spec


def _acceptance(tmp_path: Path, spec: dict, report: Path = REPORT) -> Path:
    local = {
        "report_path": str(Path(report).resolve()),
        "report_sha256": _sha(report),
        "exit_code": 0,
        "completed_at": "2026-10-29T19:00:00+08:00",
    }
    record = build_record(
        spec=spec,
        local_acceptance=local,
        pool_cache=pace_eval.DEFAULT_POOL_CACHE,
        policy={"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"},
    )
    path = tmp_path / "acceptance.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


@pytest.fixture()
def stub():
    server = pace_eval._Stub()
    server.safety_script = []
    url = server.start()
    yield server, url
    server.stop()


def test_fixed_candidate_binds_cap_and_credentials(tmp_path, stub) -> None:
    server, url = stub
    spec = _spec(url, judge_max_output_tokens=128, generation_prompt_version="pace-v2")
    acc = _acceptance(tmp_path, spec)
    payload = pace_eval.run_gated(
        spec=spec,
        acceptance_path=acc,
        out_dir=tmp_path / "gated",
        api_key_override="gate-fixture-key",
    )
    assert payload["planned_requests"] == 6
    assert payload["actual_requests"] == 6
    assert payload["completed_units"] == 3
    caps = [item["body"]["max_output_tokens"] for item in server.requests]
    assert caps == [4096, 128] * 3
    assert payload["spec_echo"]["judge_max_output_tokens"] == 128
    assert payload["spec_echo"]["generation_prompt_version"] == "pace-v2"
    assert all(u["answer_judge"]["request_id"] for u in payload["units"])
    for unit in payload["units"]:
        assert unit["package"]["system_prompt_version"] == "pace-v2"
        assessments = unit["answer_judge"]["payload"]["claim_assessments"]
        expected_count = len(
            load_gold(DEFAULT_DATASET, unit["question_id"])["must_have_statements"]
        )
        assert len(assessments) == expected_count
        assert all(item["verdict"] == "cannot_determine" for item in assessments)
    assert payload["api_key_sha256"] != hashlib.sha256(b"").hexdigest()
    assert "gate-fixture-key" not in json.dumps(payload)
    assert Path(payload["closed_path"]).exists()
    assert (tmp_path / "gated" / "units.partial.jsonl").exists()


def test_selection_parameters_are_bound(tmp_path, stub) -> None:
    server, url = stub
    spec = _spec(url, k=1, token_budget=512)
    acc = _acceptance(tmp_path, spec)
    payload = pace_eval.run_gated(
        spec=spec,
        acceptance_path=acc,
        out_dir=tmp_path / "bound",
        api_key_override="k",
    )
    for unit in payload["units"]:
        assert len(unit["package"]["items"]) <= 1
        assert unit["package"]["budget"]["token_budget"] == 512
        assert unit["package"]["budget"]["evidence_block_tokens"] <= 512
    assert payload["spec_echo"]["k"] == 1
    assert payload["spec_echo"]["token_budget"] == 512


@pytest.mark.parametrize(
    "overrides",
    [
        {"repeats": 2},
        {"arms": ["P", "A11"]},
        {"gen_model": "o3"},
        {"batch_id": ""},
        {"k": 0},
        {"token_budget": 0},
        {"judge_max_output_tokens": 0},
        {"generation_prompt_version": "pace-v3"},
    ],
)
def test_unsupported_spec_rejected_before_any_artifact(tmp_path, stub, overrides) -> None:
    _, url = stub
    spec = _spec(url, **overrides)
    acc = _acceptance(tmp_path, spec)
    out = tmp_path / "should-not-exist"
    with pytest.raises(GateError):
        pace_eval.run_gated(
            spec=spec,
            acceptance_path=acc,
            out_dir=out,
            api_key_override="k",
        )
    assert not out.exists()


def test_missing_acceptance_or_key_rejected_before_artifacts(tmp_path, stub) -> None:
    _, url = stub
    spec = _spec(url)
    out = tmp_path / "nope"
    with pytest.raises(GateError, match="缺少验收记录"):
        pace_eval.run_gated(
            spec=spec,
            acceptance_path=tmp_path / "missing.json",
            out_dir=out,
            api_key_override="k",
        )
    assert not out.exists()

    no_fixture = _spec(url)
    no_fixture.pop("local_fixture")
    acc = _acceptance(tmp_path, no_fixture)
    with pytest.raises(GateError, match="credential_env|凭据"):
        pace_eval.run_gated(
            spec=no_fixture,
            acceptance_path=acc,
            out_dir=tmp_path / "nope2",
            api_key_override="k",
        )
    assert not (tmp_path / "nope2").exists()


def test_real_spec_without_key_env_is_rejected(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("RAG_API_KEY", raising=False)
    monkeypatch.delenv("JUDGE_API_KEY", raising=False)
    spec = _spec("https://linxi.chat/v1", local_fixture=False)
    spec["credential_env"] = {"generate": "RAG_API_KEY", "judge": "JUDGE_API_KEY"}
    acc = _acceptance(tmp_path, spec)
    out = tmp_path / "prod"
    with pytest.raises(GateError, match="凭据未配置"):
        pace_eval.run_gated(spec=spec, acceptance_path=acc, out_dir=out)
    assert not out.exists()


def test_scoring_exception_persists_and_seals(tmp_path, stub) -> None:
    _, url = stub
    spec = _spec(url)
    acc = _acceptance(tmp_path, spec)

    def boom(**_kwargs):
        raise RuntimeError("scoring exploded")

    payload = pace_eval.run_gated(
        spec=spec,
        acceptance_path=acc,
        out_dir=tmp_path / "bad-score",
        api_key_override="k",
        score_fn=boom,
    )
    assert payload["actual_requests"] == 2
    assert payload["hard_stop"] is True
    assert payload["units"][0]["status"] == "exception"
    assert payload["failure_record"]["step"] == "scoring"
    assert sum(1 for u in payload["units"] if u["status"] == "not_started") == 2
    partial = (tmp_path / "bad-score" / "units.partial.jsonl").read_text(encoding="utf-8")
    assert '"answer":' in partial and "依据证据" in partial  # 原始答案已落盘（未转义）
    assert Path(payload["closed_path"]).exists()
    closed = json.loads(Path(payload["closed_path"]).read_text(encoding="utf-8"))
    assert closed["historical"]["hard_stop"] is True


def test_report_write_failure_keeps_failure_record_and_seal(tmp_path, stub) -> None:
    _, url = stub
    spec = _spec(url)
    acc = _acceptance(tmp_path, spec)

    def bad_writer(path, payload):
        raise OSError("disk full")

    payload = pace_eval.run_gated(
        spec=spec,
        acceptance_path=acc,
        out_dir=tmp_path / "bad-report",
        api_key_override="k",
        report_writer=bad_writer,
    )
    assert payload["actual_requests"] == 6
    failure = json.loads(
        (tmp_path / "bad-report" / "report-failure.json").read_text(encoding="utf-8")
    )
    assert failure["step"] == "report_write"
    assert Path(failure["closed_path"]).exists()
    assert "units.partial.jsonl" in failure["units_recoverable_from"]


def test_sealed_batch_cannot_be_reopened(tmp_path, stub) -> None:
    _, url = stub
    spec = _spec(url)
    acc = _acceptance(tmp_path, spec)
    payload = pace_eval.run_gated(
        spec=spec,
        acceptance_path=acc,
        out_dir=tmp_path / "sealed",
        api_key_override="k",
    )
    ledger = Path(payload["closed_path"]).with_name(f"{spec['batch_id']}.jsonl")
    from benchmark.pace_research.budget_ledger import BatchClosed, BudgetLedger

    with pytest.raises(BatchClosed):
        BudgetLedger(ledger, batch_id=spec["batch_id"], max_requests=6, cost_cap_usd=1.0)


def test_first_generated_persist_failure_stops_before_judge(tmp_path, stub) -> None:
    server, url = stub
    spec = _spec(url)
    acc = _acceptance(tmp_path, spec)
    calls: list[str] = []

    def flaky(stage: str, payload) -> None:
        calls.append(stage)
        if stage == "generated":
            raise OSError("partial write failed")

    payload = pace_eval.run_gated(
        spec=spec,
        acceptance_path=acc,
        out_dir=tmp_path / "persist-gen",
        api_key_override="k",
        persist_hook=flaky,
    )
    assert payload["actual_requests"] == 1  # 仅生成
    assert [r["kind"] for r in server.requests] == ["generate"]
    first = payload["units"][0]
    assert first["status"] == "generation_persist_failed"
    assert first["stop_after_unit"] is True
    assert first["answer"]
    assert (tmp_path / "persist-gen" / "failure-record.json").exists()
    assert Path(payload["closed_path"]).exists()
    assert sum(1 for u in payload["units"] if u["status"] == "not_started") == 2


def test_judge_persist_failure_stops_before_later_units(tmp_path, stub) -> None:
    server, url = stub
    spec = _spec(url)
    acc = _acceptance(tmp_path, spec)

    def flaky(stage: str, payload) -> None:
        if stage == "judged":
            raise OSError("partial write failed")

    payload = pace_eval.run_gated(
        spec=spec,
        acceptance_path=acc,
        out_dir=tmp_path / "persist-judge",
        api_key_override="k",
        persist_hook=flaky,
    )
    assert payload["actual_requests"] == 2
    assert [r["kind"] for r in server.requests] == ["generate", "judge_answer"]
    first = payload["units"][0]
    assert first["status"] == "answer_judge_persist_failed"
    assert first["answer_judge"]["payload"]["scores"]
    assert first["answer_judge"]["request_id"]
    assert payload["hard_stop"] is True

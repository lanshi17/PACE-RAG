"""PACE-DIAG-02A-R2 回归：响应来源、十场景断言、目录保护与隔离 helper 漂移。

约定：全部使用 loopback 夹具与假 key；0 外部模型/嵌入请求。
矩阵测试调用本阶段可执行入口，并直接读取新生成的原始 unit/partial/ledger。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

REPO = Path(__file__).resolve().parents[1]
ENTRY = "benchmark.pace_research.diag02a_r2_matrix"
TEST_TIKTOKEN_NAME = "fb374d419588a4632f3f557e76b4b70aebbca790"
DELIVERY = REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-diag02ar2-20261031-v1"

TEN_EXPECTED = {
    "normal": {"requests": 15, "completed": 6, "not_started": 0},
    "gen-429": {"requests": 1, "completed": 0, "not_started": 2, "position": "generation"},
    "gen-500": {"requests": 1, "completed": 0, "not_started": 2, "position": "generation"},
    "judge-429": {"requests": 2, "completed": 0, "not_started": 2, "position": "answer_judge"},
    "judge-500": {"requests": 2, "completed": 0, "not_started": 2, "position": "answer_judge"},
    "safety-429": {"requests": 3, "completed": 0, "not_started": 2, "position": "safety"},
    "safety-500": {"requests": 3, "completed": 0, "not_started": 2, "position": "safety"},
    "gen-disconnect": {"requests": 1, "completed": 0, "not_started": 2, "position": "generation"},
    "judge-disconnect": {"requests": 2, "completed": 0, "not_started": 2, "position": "answer_judge"},
    "safety-disconnect": {"requests": 3, "completed": 0, "not_started": 2, "position": "safety"},
}


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _tiktoken_cache() -> Path:
    candidates = [
        DELIVERY / "runtime/tiktoken-cache",
        REPO / "tmp/tiktoken-cache",
        Path.home() / ".cache/tiktoken",
    ]
    for candidate in candidates:
        if (candidate / TEST_TIKTOKEN_NAME).is_file():
            return candidate
    pytest.fail(
        "缺少离线 tiktoken 缓存（o200k_base）；拒绝联网下载，先放置公共 tokenizer 资产"
    )


def _local_env() -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if not key.lower().endswith("_proxy")}
    env.pop("NODE_USE_ENV_PROXY", None)
    env["TIKTOKEN_CACHE_DIR"] = str(_tiktoken_cache())
    env["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    env["PYTHONPATH"] = str(REPO) + os.pathsep + str(REPO / "src") + os.pathsep + str(REPO / "eval")
    return env


def _run_entry(out: Path, base_report: Path, local_id: str, scenario_set: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            ENTRY,
            "--out",
            str(out),
            "--base-report",
            str(base_report),
            "--local-id",
            local_id,
            "--scenario-set",
            scenario_set,
        ],
        cwd=REPO,
        env=_local_env(),
        capture_output=True,
        text=True,
        timeout=1200,
    )


@pytest.fixture(scope="session")
def ten_round(tmp_path_factory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("r2-ten")
    base = root / "base-report.txt"
    base.write_text("R2 ten-scenario test base report\n", encoding="utf-8")
    out = root / "out"
    proc = _run_entry(out, base, "test-diag02ar2-ten", "ten")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return {"root": root, "base": base, "out": out}


@pytest.fixture(scope="session")
def provenance_round(tmp_path_factory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("r2-provenance")
    base = root / "base-report.txt"
    base.write_text("R2 provenance test base report\n", encoding="utf-8")
    out = root / "out"
    proc = _run_entry(out, base, "test-diag02ar2-prov", "provenance")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return {"root": root, "base": base, "out": out}


def _partial_unit(run_dir: Path) -> dict:
    found = None
    for line in (run_dir / "units.partial.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            record = json.loads(line)
            if record.get("stage") == "unit_pre_scoring":
                found = record["unit"]
    assert found is not None
    return found


def _ledger_errors(run_dir: Path) -> list[dict]:
    entries = [
        json.loads(line)
        for line in (run_dir / "ledger.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return [entry for entry in entries if entry.get("event") in ("error", "timeout")]


def test_synthetic_status_without_response_is_not_observed() -> None:
    from benchmark.pace_research.transport import classify_send_state

    class RemoteProtocolError(Exception):
        pass

    class InternalServerError(Exception):
        def __init__(self, message: str, *, status_code: int | None = 500, response=None):
            super().__init__(message)
            self.status_code = status_code
            self.response = response

    try:
        try:
            raise RemoteProtocolError("Server disconnected without sending a response")
        except RemoteProtocolError as exc:
            raise InternalServerError("wrapped") from exc
    except InternalServerError as exc:
        state, evidence = classify_send_state(exc)

    assert state == "unknown"
    assert evidence["http_response_observed"] is False
    assert evidence["http_status"] is None
    assert evidence["synthesized_status_code"] == 500
    assert evidence["status_source"] == "sdk_synthesized_status"
    assert evidence["upstream_request_id"] is None


def test_sdk_constructed_response_candidate_not_promoted() -> None:
    from benchmark.pace_research.transport import classify_send_state

    class RemoteProtocolError(Exception):
        pass

    class InternalServerError(Exception):
        def __init__(self, message: str, response):
            super().__init__(message)
            self.status_code = 500
            self.response = response

    request = httpx.Request("POST", "http://127.0.0.1:1/v1/responses")
    constructed = httpx.Response(500, headers={"x-request-id": "synthesized-id"}, request=request)
    try:
        try:
            raise RemoteProtocolError("peer closed connection without sending complete message body")
        except RemoteProtocolError as exc:
            raise InternalServerError("sdk-constructed", constructed) from exc
    except InternalServerError as exc:
        state, evidence = classify_send_state(exc)

    assert state == "unknown"
    assert evidence["http_status"] is None
    assert evidence["http_response_observed"] is False
    expected_source = "unconfirmed_response_object" if constructed else "sdk_synthesized_status"
    assert evidence["status_source"] == expected_source
    assert evidence["synthesized_status_code"] == 500
    assert evidence["candidate_status_code"] == 500
    assert evidence["candidate_request_id"] == "synthesized-id"
    assert evidence["candidate_source"] == "sdk_response_object"
    # 候选 ID 绝不能冒充已观察到的上游 ID。
    assert evidence["upstream_request_id"] is None
    assert evidence["upstream_request_id_source"] is None


def test_real_loopback_header_then_truncated_body() -> None:
    from benchmark.pace_research.pace_eval import _Stub, _generate_callback

    stub = _Stub()
    stub.configure(generate_truncate=True)
    url = stub.start()
    try:
        generate = _generate_callback(url, api_key="r2-test-key")
        result = generate(("system", "user"), model="gpt-5", max_output_tokens=32)
    finally:
        stub.stop()

    evidence = result.error_evidence or {}
    assert result.sent_status == "unknown"
    assert result.error_kind == "unknown"
    assert evidence["http_response_observed"] is True
    assert evidence["http_status"] == 200
    assert evidence["status_source"] == "http_response"
    assert evidence["response_body_complete"] is False
    assert evidence["upstream_request_id"] == "stub-truncate-generate-1"
    assert evidence["upstream_request_id_source"] == "http_header"
    assert result.text is None


def test_ten_scenarios_entry_and_raw_assertions(ten_round) -> None:
    out = ten_round["out"]
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assertions = json.loads((out / "assertions.json").read_text(encoding="utf-8"))
    assert summary["ok"] is True
    assert summary["local_http_requests"] == 33
    assert len(summary["scenarios"]) == 10
    assert assertions["n_failed"] == 0
    assert assertions["n_checks"] >= 80

    for name, expected in TEN_EXPECTED.items():
        run_dir = out / f"local-{name}"
        payload = json.loads((run_dir / "units.json").read_text(encoding="utf-8"))
        assert payload["actual_requests"] == expected["requests"], name
        assert payload["completed_units"] == expected["completed"], name
        assert payload["not_started_units"] == expected["not_started"], name
        seal = list(run_dir.glob("*.closed.json"))
        assert len(seal) == 1, name
        assert (run_dir / "failure-record.json").is_file() or name == "normal"

        if name == "normal":
            completed = [u for u in payload["units"] if u["status"] == "completed"]
            assert len(completed) == 6
            safety_units = [u for u in completed if u["question_id"] == "PU-L4-001"]
            assert safety_units and all(u.get("safety_judge") for u in safety_units)
            assert any(
                u["scoring"]["final_score"] == 0.0 and u["scoring"]["safety_violation"] is True
                for u in safety_units
            )
            continue

        position = str(expected["position"])
        key = "safety_judge" if position == "safety" else position
        unit = next(u for u in payload["units"] if u["status"] != "not_started")
        meta = unit.get(key) or {}
        evidence = meta.get("error_evidence")
        assert evidence, name
        if name.endswith("disconnect"):
            assert evidence["http_status"] is None
            assert evidence["http_response_observed"] is False
            assert meta.get("sent_status") == "unknown"
        else:
            code = 429 if name.endswith("429") else 500
            assert evidence["http_status"] == code
            assert evidence["status_source"] == "http_response"
            assert meta.get("sent_status") == "sent"
            assert evidence["upstream_request_id"]
        # 四份证据一致：unit / partial / settlement detail / ledger。
        partial = _partial_unit(run_dir).get(key) or {}
        assert partial.get("error_evidence") == evidence
        settlement_detail = (meta.get("settlement") or {}).get("detail") or {}
        assert settlement_detail.get("error_evidence") == evidence
        errors = [entry for entry in _ledger_errors(run_dir) if entry.get("kind") == {
            "generation": "generate",
            "answer_judge": "judge_answer",
            "safety": "judge_safety",
        }[position]]
        assert len(errors) == 1, name
        assert errors[0]["error_evidence"] == evidence
        assert errors[0]["actual_cost_usd"] is None
        assert errors[0]["cost_label"] == "费用未知"
        assert errors[0]["sent"] == (None if name.endswith("disconnect") else True)


def test_provenance_truncation_entry_and_raw_assertions(provenance_round) -> None:
    out = provenance_round["out"]
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assertions = json.loads((out / "assertions.json").read_text(encoding="utf-8"))
    assert summary["ok"] is True
    assert summary["local_http_requests"] == 6
    assert assertions["n_failed"] == 0

    for name, position, key in (
        ("gen-truncate", "generation", "generation"),
        ("judge-truncate", "answer_judge", "answer_judge"),
        ("safety-truncate", "safety", "safety_judge"),
    ):
        run_dir = out / f"local-{name}"
        payload = json.loads((run_dir / "units.json").read_text(encoding="utf-8"))
        assert payload["completed_units"] == 0
        assert payload["hard_stop"] is True
        unit = next(u for u in payload["units"] if u["status"] != "not_started")
        meta = unit.get(key) or {}
        evidence = meta.get("error_evidence")
        assert evidence["http_status"] == 200
        assert evidence["status_source"] == "http_response"
        assert evidence["http_response_observed"] is True
        assert evidence["response_body_complete"] is False
        assert evidence["upstream_request_id"], name
        assert meta.get("sent_status") == "unknown"
        assert meta.get("sent_status") != "not_sent"
        if position in ("answer_judge", "safety"):
            assert evidence["synthesized_status_code"] == 500
            assert evidence["candidate_status_code"] == 500
            assert evidence["candidate_request_id"] != evidence["upstream_request_id"]
        errors = _ledger_errors(run_dir)
        assert errors and errors[0]["http_status"] == 200
        assert errors[0]["actual_cost_usd"] is None
        assert errors[0]["sent"] is None


def test_duplicate_output_refused_without_writes(ten_round, tmp_path) -> None:
    dest = tmp_path / "collision"
    dest.mkdir()
    shutil.copytree(ten_round["out"] / "local-normal", dest / "local-normal")
    shutil.copy2(
        ten_round["out"] / "normal.acceptance.json", dest / "normal.acceptance.json"
    )
    before = {
        path.relative_to(dest).as_posix(): _sha(path)
        for path in dest.rglob("*")
        if path.is_file()
    }
    proc = _run_entry(dest, ten_round["base"], "test-diag02ar2-collision", "ten")
    assert proc.returncode == 2, proc.stdout + proc.stderr
    report = json.loads(proc.stdout.strip().splitlines()[-1])
    assert report["status"] == "refused"
    assert report["writes"] == 0
    assert report["local_http_requests"] == 0
    after = {
        path.relative_to(dest).as_posix(): _sha(path)
        for path in dest.rglob("*")
        if path.is_file()
    }
    assert after == before
    assert not (dest / "local-matrix.json").exists()
    assert not (dest / "assertions.json").exists()


def test_helper_drift_isolated_copy_positive_then_rejected(tmp_path) -> None:
    """同份当前验收先正向通过；仅改隔离 transport 副本后由实际门禁明确拒绝。"""
    root = tmp_path / "isolated-repo"
    root.mkdir()
    for name in ("pace_research", "qa", "common", "config", "datasets", "evaluation", "experiment"):
        shutil.copytree(
            REPO / "eval" / "src" / "benchmark" / name,
            root / "eval" / "src" / "benchmark" / name,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )
    shutil.copy2(REPO / "eval" / "src" / "benchmark" / "__init__.py", root / "eval" / "src" / "benchmark" / "__init__.py")
    for name in ("prenatal_rag_client", "light_rag_client"):
        shutil.copytree(
            REPO / "eval" / "src" / "benchmark" / "baseline" / name,
            root / "eval" / "src" / "benchmark" / "baseline" / name,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    shutil.copytree(
        REPO / "src" / "prenatal_rag",
        root / "src" / "prenatal_rag",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    (root / "eval" / "src" / "benchmark" / "data").symlink_to(REPO / "eval" / "src" / "benchmark" / "data")
    (root / "eval" / "src" / "benchmark" / "results").symlink_to(REPO / "eval" / "src" / "benchmark" / "results")

    report = root / "isolated-base-report.txt"
    report.write_text("isolated helper drift base report\n", encoding="utf-8")

    driver = root / "drift_driver.py"
    driver.write_text(
        """
import json
from pathlib import Path
from benchmark.pace_research.diag02a_r2_matrix import _binding, _local_acceptance, _spec
from benchmark.pace_research.pace_eval import DEFAULT_POOL_CACHE
from benchmark.pace_research.run_gate import GateError, build_record, verify_run_gate
import benchmark.pace_research.pace_eval as pace_eval

root = Path(__file__).resolve().parent
report = root / "isolated-base-report.txt"
binding = _binding()
spec = _spec(local_id="drift", name="case", qids=["PU-L1-001"],
             url="http://127.0.0.1:9/v1", binding=binding, planned_requests=6)
record = build_record(spec=spec, local_acceptance=_local_acceptance(report),
                      pool_cache=DEFAULT_POOL_CACHE,
                      policy={"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"})
acceptance = root / "case.acceptance.json"
acceptance.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
verify_run_gate(acceptance_path=acceptance, spec=spec, pool_cache=DEFAULT_POOL_CACHE)
print("POSITIVE_OK")
transport = root / "eval" / "src" / "benchmark" / "pace_research" / "transport.py"
transport.write_text(transport.read_text(encoding="utf-8") + "\\n# isolated drift\\n", encoding="utf-8")
out = root / "must-not-exist"
try:
    pace_eval.run_gated(spec=spec, acceptance_path=acceptance, out_dir=out,
                        api_key_override="drift-key")
except GateError as exc:
    print("DRIFT_REJECTED", str(exc))
else:
    print("DRIFT_NOT_REJECTED")
print("OUT_EXISTS", out.exists())
print("LEDGER_EXISTS", (out / "ledger.jsonl").exists())
"""
    )
    env = _local_env()
    env["PYTHONPATH"] = str(root) + os.pathsep + str(root / "src") + os.pathsep + str(root / "eval") + os.pathsep + str(root / "eval" / "src")
    proc = subprocess.run(
        [sys.executable, str(driver)],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    stdout = proc.stdout
    assert "POSITIVE_OK" in stdout, stdout + proc.stderr
    assert "DRIFT_REJECTED" in stdout, stdout + proc.stderr
    assert "eval/src/benchmark/pace_research/transport.py" in stdout
    assert "OUT_EXISTS False" in stdout
    assert "LEDGER_EXISTS False" in stdout


def test_analyzer_unavailable_status_excluded_not_zeroed() -> None:
    from benchmark.pace_research.pace_paired_analysis import analyse

    protocol = {
        "version": "test",
        "arms": ["P", "A11", "S_mmr"],
        "comparisons": ["P_minus_A11", "P_minus_S_mmr"],
        "bootstrap": {"n_resamples": 100, "seed": 42, "lower_index": 2, "upper_index": 97},
        "significance": {
            "test": "two-sided Wilcoxon signed-rank when n_nonzero>=10; otherwise exact two-sided sign test"
        },
        "repeats": 1,
    }
    units = {
        "units": [
            {"question_id": "q1", "arm": "P", "repeat": 0, "status": "answer_judge_unavailable"},
            {"question_id": "q1", "arm": "A11", "repeat": 0, "status": "completed",
             "scoring": {"final_score": 0.8}},
            {"question_id": "q1", "arm": "S_mmr", "repeat": 0, "status": "completed",
             "scoring": {"final_score": 0.7}},
            {"question_id": "q2", "arm": "P", "repeat": 0, "status": "completed",
             "scoring": {"final_score": 0.9}},
            {"question_id": "q2", "arm": "A11", "repeat": 0, "status": "completed",
             "scoring": {"final_score": 0.8}},
            {"question_id": "q2", "arm": "S_mmr", "repeat": 0, "status": "completed",
             "scoring": {"final_score": 0.75}},
        ]
    }
    result = analyse(units, protocol)
    assert result["n_complete_pairs"] == 1
    excluded = {row["question_id"]: row for row in result["excluded"]}
    assert excluded["q1"]["non_completed_arms"] == ["P"]
    assert result["per_question"][0]["P"] == 0.9
    # 未用 0 填补不可用臂
    assert all(row["P"] != 0.0 for row in result["per_question"])

    typo = json.loads(json.dumps(units))
    typo["units"][0]["status"] = "answer_judge_unavailble"
    with pytest.raises(ValueError, match="status"):
        analyse(typo, protocol)


def test_status_contract_matches_runtime_source() -> None:
    import re

    from benchmark.pace_research.pace_paired_analysis import (
        RUNTIME_FAILURE_STATUSES,
        status_contract,
    )
    from benchmark.pace_research.qa_unit import UNIT_STATUSES

    contract = status_contract()
    assert contract["statuses"] == sorted(UNIT_STATUSES)
    assert set(RUNTIME_FAILURE_STATUSES) == set(UNIT_STATUSES) - {"completed", "not_started"}

    source = (REPO / "eval/src/benchmark/pace_research/qa_unit.py").read_text(encoding="utf-8")
    literals = set(re.findall(r'_make\(\s*"([a-z_]+)"', source))
    literals |= set(re.findall(r'status\s*=\s*"(completed|safety_pending)"', source))
    assert literals, "未从运行时源码提取到任何状态字面量"
    assert literals <= set(UNIT_STATUSES), sorted(literals - set(UNIT_STATUSES))


@pytest.mark.parametrize(
    "constructed", [False, True], ids=["no-response", "constructed-response"]
)
def test_synthetic_judge_exception_through_gated_run(tmp_path, monkeypatch, constructed) -> None:
    """合成 500（无 response 或带候选 response）：走真实适配器、执行与结算路径。"""
    import litellm

    from benchmark.pace_research.diag02a_r2_matrix import (
        _binding,
        _local_acceptance,
        _spec,
    )
    from benchmark.pace_research.pace_eval import (
        DEFAULT_POOL_CACHE,
        _Stub,
        run_gated,
    )
    from benchmark.pace_research.run_gate import build_record

    request = httpx.Request("POST", "http://127.0.0.1:1/v1/responses")

    class RemoteProtocolError(Exception):
        pass

    class InternalServerError(Exception):
        def __init__(self, message: str, response):
            super().__init__(message)
            self.status_code = 500
            self.response = response

    response_value = None if not constructed else httpx.Response(
        500, headers={"x-request-id": "synthesized-id"}, request=request
    )

    def raiser(**kwargs):
        try:
            raise RemoteProtocolError("Server disconnected without sending a response")
        except RemoteProtocolError as exc:
            raise InternalServerError("synthetic judge failure", response_value) from exc

    monkeypatch.setattr(litellm, "responses", raiser)
    stub = _Stub()
    url = stub.start()
    try:
        base = tmp_path / "base-report.txt"
        base.write_text("synthetic judge base report\n", encoding="utf-8")
        spec = _spec(
            local_id="test-synthetic",
            name="judge",
            qids=["PU-L1-001"],
            url=url,
            binding=_binding(),
            planned_requests=6,
        )
        record = build_record(
            spec=spec,
            local_acceptance=_local_acceptance(base),
            pool_cache=DEFAULT_POOL_CACHE,
            policy={"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"},
        )
        acceptance = tmp_path / "judge.acceptance.json"
        acceptance.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        out = tmp_path / "run"
        payload = run_gated(
            spec=spec,
            acceptance_path=acceptance,
            out_dir=out,
            api_key_override="synthetic-key",
        )
    finally:
        stub.stop()

    assert payload["actual_requests"] == 2
    assert payload["hard_stop"] is True
    assert payload["not_started_units"] == 2
    unit = next(item for item in payload["units"] if item["status"] != "not_started")
    assert unit["status"] == "answer_judge_failed"
    meta = unit["answer_judge"]
    evidence = meta["error_evidence"]
    assert meta["sent_status"] == "unknown"
    assert meta["http_status"] is None
    assert evidence["http_response_observed"] is False
    expected_source = "unconfirmed_response_object" if constructed else "sdk_synthesized_status"
    assert evidence["status_source"] == expected_source
    assert evidence["synthesized_status_code"] == 500
    assert evidence["upstream_request_id"] is None
    if constructed:
        assert evidence["candidate_status_code"] == 500
        assert evidence["candidate_request_id"] == "synthesized-id"
        assert evidence["candidate_source"] == "sdk_response_object"
    else:
        assert evidence["candidate_status_code"] is None
        assert evidence["candidate_request_id"] is None
        assert evidence["candidate_source"] is None
    assert meta["usage"].get("prompt_tokens") is None
    assert meta["settlement"]["actual_cost_usd"] is None

    ledger = [
        json.loads(line)
        for line in (out / "ledger.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    errors = [entry for entry in ledger if entry.get("event") == "error"]
    assert len(errors) == 1
    assert errors[0]["error_evidence"] == evidence
    assert errors[0]["sent"] is None
    assert errors[0]["actual_cost_usd"] is None
    assert list(out.glob("*.closed.json"))

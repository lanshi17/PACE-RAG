"""PACE-DIAG-02A-R3 回归：无观测合成 response 不得成为真实观测。

重点：三个位置（生成 / 答案 Judge / 安全 Judge）× 两种（response=None、
SDK 构造 response=500 + 候选 ID），且异常**不带** transport cause/context。
注入发生在真实 SDK 调用点，随后走真实适配、执行、预留、结算、partial 与账本。

保留 R2 中带 transport cause 的对照（在 ``tests/test_pace_diag_02a_r2.py``，
本模块不改动它），并复用其已通过的矩阵入口做目录冲突保护验证。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
RUNNER = "benchmark.pace_research.diag02a_r3_synthetic"
R2_DELIVERY = (
    REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-diag02ar2-20261031-v1"
)
TIKTOKEN_NAME = "fb374d419588a4632f3f557e76b4b70aebbca790"
CANDIDATE_ID = "sdk-candidate-only"


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _tiktoken_cache() -> Path:
    candidates = [
        R2_DELIVERY / "runtime/tiktoken-cache",
        REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-diag02ar3-20261031-v1"
        "/runtime/tiktoken-cache",
    ]
    for candidate in candidates:
        if (candidate / TIKTOKEN_NAME).is_file():
            return candidate
    pytest.fail("缺少 R2 tokenizer 缓存；本轮禁止下载新资产")


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
    env.pop("NODE_USE_ENV_PROXY", None)
    env["TIKTOKEN_CACHE_DIR"] = str(_tiktoken_cache())
    env["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    env["PYTHONPATH"] = str(REPO) + os.pathsep + str(REPO / "src") + os.pathsep + str(REPO / "eval")
    return env


def _run(out: Path, base: Path, local_id: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", RUNNER, "--out", str(out),
         "--base-report", str(base), "--local-id", local_id],
        cwd=REPO, env=_env(), capture_output=True, text=True, timeout=900,
    )


@pytest.fixture(scope="session")
def synthetic_round(tmp_path_factory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("r3-synthetic")
    base = root / "base-report.txt"
    base.write_text("R3 synthetic base report\n", encoding="utf-8")
    out = root / "out"
    proc = _run(out, base, "test-diag02ar3-synthetic")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return {"root": root, "base": base, "out": out}


def test_six_no_cause_cases_contract(synthetic_round) -> None:
    out = synthetic_round["out"]
    evidence = json.loads((out / "synthetic-origin.json").read_text(encoding="utf-8"))
    assert evidence["ok"] is True
    assert evidence["n_cases"] == 6
    assert evidence["n_injections"] == 6
    assert evidence["actual_fixture_http_requests"] == 6
    assert evidence["n_failed"] == 0
    assert evidence["network_nonloopback_attempts"] == []

    for case in evidence["cases"]:
        position = case["position"]
        constructed = case["constructed"]
        assert case["exception_chain"] == [case["exception_type"]], case["case"]
        assert len(case["exception_chain"]) == 1, "cause/context must be lost for this case"
        assert case["sent_status"] == "unknown"
        assert case["http_status"] is None
        assert case["http_response_observed"] is False
        assert case["upstream_request_id"] is None
        assert case["meta_request_id"] is None
        assert case["synthesized_status_code"] == 500
        assert case["status_source"] != "http_response"
        assert case["cost_usd"] is None
        assert case["hard_stop"] is True
        assert case["not_started_units"] == 2
        assert case["reserved_requests"] == {
            "generation": 1, "answer_judge": 2, "safety": 3,
        }[position]
        if constructed:
            assert case["candidate_status_code"] == 500
            assert case["candidate_request_id"] == CANDIDATE_ID
            assert case["ledger_request_id"] is None
            assert case["ledger_sent"] is None
        else:
            assert case["candidate_status_code"] is None
            assert case["candidate_request_id"] is None
            assert case["status_source"] == "sdk_synthesized_status"


def test_six_cases_raw_files_agree(synthetic_round) -> None:
    """直接读新生成的原始文件，不依赖 runner 自报摘要。"""
    out = synthetic_round["out"]
    for position, key in (
        ("generation", "generation"),
        ("answer_judge", "answer_judge"),
        ("safety", "safety_judge"),
    ):
        for suffix, constructed in (("none", False), ("constructed", True)):
            name = f"{position}-{suffix}"
            run_dir = out / name / "run"
            units = json.loads((run_dir / "units.json").read_text(encoding="utf-8"))
            unit = next(u for u in units["units"] if u["status"] != "not_started")
            meta = unit[key]
            evidence = meta["error_evidence"]
            assert evidence["http_response_observed"] is False
            assert evidence["http_status"] is None
            assert evidence["upstream_request_id"] is None
            assert meta["request_id"] is None
            assert meta["sent_status"] == "unknown"
            assert evidence["synthesized_status_code"] == 500
            if constructed:
                assert evidence["candidate_status_code"] == 500
                assert evidence["candidate_request_id"] == CANDIDATE_ID
                assert evidence["status_source"] == "unobserved_response_object"
            else:
                assert evidence["candidate_status_code"] is None
                assert evidence["candidate_request_id"] is None

            partial_unit = None
            for line in (run_dir / "units.partial.jsonl").read_text(
                encoding="utf-8"
            ).splitlines():
                if line.strip():
                    record = json.loads(line)
                    if record.get("stage") == "unit_pre_scoring":
                        partial_unit = record["unit"]
            assert partial_unit is not None
            detail = (meta.get("settlement") or {}).get("detail") or {}
            ledger = [
                json.loads(line)
                for line in (run_dir / "ledger.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            errors = [e for e in ledger if e.get("event") == "error"]
            assert len(errors) == 1
            assert errors[0]["error_evidence"] == evidence
            assert partial_unit[key]["error_evidence"] == evidence
            assert detail["error_evidence"] == evidence
            assert errors[0]["sent"] is None
            assert errors[0]["request_id"] is None
            assert errors[0]["actual_cost_usd"] is None
            assert list(run_dir.glob("*.closed.json"))


def test_no_cause_exception_is_not_promoted_directly() -> None:
    """共享判定器层面：裸 response 属性 + 无 cause 只能是候选。"""
    import httpx

    from benchmark.pace_research.transport import classify_send_state

    class InternalServerError(Exception):
        def __init__(self, message: str, response):
            super().__init__(message)
            self.status_code = 500
            self.response = response

    request = httpx.Request("POST", "http://127.0.0.1:1/v1/responses")
    try:
        raise InternalServerError(
            "injected", httpx.Response(500, headers={"x-request-id": CANDIDATE_ID}, request=request)
        )
    except InternalServerError as exc:
        exc.__cause__ = None
        exc.__context__ = None
        state, evidence = classify_send_state(exc)

    assert state == "unknown"
    assert evidence["http_response_observed"] is False
    assert evidence["http_status"] is None
    assert evidence["status_source"] == "unobserved_response_object"
    assert evidence["upstream_request_id"] is None
    assert evidence["upstream_request_id_source"] is None
    assert evidence["candidate_status_code"] == 500
    assert evidence["candidate_request_id"] == CANDIDATE_ID
    assert evidence["synthesized_status_code"] == 500


def test_real_header_observation_still_sent() -> None:
    """有真实响应头观测时仍判 sent；真实 429 保留状态与 ID。"""
    import httpx

    from benchmark.pace_research.transport import ObservationSink, classify_send_state

    class RateLimit(Exception):
        def __init__(self, message: str, response):
            super().__init__(message)
            self.response = response

    request = httpx.Request("POST", "http://127.0.0.1:1/v1/responses")
    sink = ObservationSink()
    sink.hook(httpx.Response(429, headers={"x-request-id": "actual-local"}, request=request))
    state, evidence = classify_send_state(RateLimit("429", None), observation=sink.snapshot())
    assert state == "sent"
    assert evidence["http_status"] == 429
    assert evidence["http_response_observed"] is True
    assert evidence["upstream_request_id"] == "actual-local"
    assert evidence["status_source"] == "http_response"


def test_synthetic_runner_refuses_existing_output(synthetic_round, tmp_path) -> None:
    dest = tmp_path / "collision"
    shutil.copytree(synthetic_round["out"], dest)
    before = {p.relative_to(dest).as_posix(): _sha(p) for p in dest.rglob("*") if p.is_file()}
    proc = _run(dest, synthetic_round["base"], "test-diag02ar3-collision")
    assert proc.returncode == 2, proc.stdout + proc.stderr
    report = json.loads(proc.stdout.strip().splitlines()[-1])
    assert report["status"] == "refused"
    assert report["writes"] == 0
    assert report["local_http_requests"] == 0
    after = {p.relative_to(dest).as_posix(): _sha(p) for p in dest.rglob("*") if p.is_file()}
    assert after == before

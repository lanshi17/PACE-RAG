"""预算账本与受控补全的计量测试(本地模拟 HTTP,零真实 API)。"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from benchmark.pace_research.budget_ledger import BudgetExceeded, BudgetLedger
from benchmark.pace_research.llm_client import build_client, complete_once


class _Stub:
    mode = "ok"
    send_count = 0
    lock = threading.Lock()


def _responses_body(req_id: str, content: str, *, usage: bool = True) -> str:
    payload = {
        "id": req_id,
        "object": "response",
        "created_at": 0,
        "status": "completed",
        "model": "stub-model",
        "output": [
            {
                "id": f"msg-{req_id}",
                "type": "message",
                "status": "completed",
                "role": "assistant",
                "content": [{"type": "output_text", "text": content, "annotations": []}],
            }
        ],
    }
    if usage:
        payload["usage"] = {"input_tokens": 10, "output_tokens": 2, "total_tokens": 12}
    return json.dumps(payload)


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401 - 静默
        return

    def _send(self, body: str, *, status: int = 200, request_id: str | None = None) -> None:
        encoded = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        if request_id:
            self.send_header("x-request-id", request_id)
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        try:
            self.wfile.write(encoded)
        except (BrokenPipeError, ConnectionResetError):
            return  # 超时测试中客户端已断开,属预期

    def do_POST(self):  # noqa: N802
        with _Stub.lock:
            _Stub.send_count += 1
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        if _Stub.mode in ("401", "403"):
            self._send(json.dumps({"error": {"message": "auth", "type": "auth_error"}}), status=int(_Stub.mode))
            return
        if _Stub.mode == "badscores":
            content = '{"scores":{"faithfulness":"high","answer_relevance":1,"completeness":1,"answer_correctness":1},"rationale":"x"}'
            self._send(_responses_body("req-badscore", content), request_id="req-badscore")
            return
        if _Stub.mode == "429":
            self._send(json.dumps({"error": {"message": "rate limited", "type": "rate_limit"}}), status=429)
            return
        if _Stub.mode == "500":
            self._send(json.dumps({"error": {"message": "boom", "type": "server_error"}}), status=500)
            return
        if _Stub.mode == "slow":
            time.sleep(1.5)
            self._send(_ok_body(), request_id="req-1")
            return
        if _Stub.mode == "badjson":
            self._send(_responses_body("req-bad", "not-json"), request_id="req-bad")
            return
        if _Stub.mode == "no_usage":
            self._send(_responses_body("req-no-usage", "hi", usage=False), request_id="req-no-usage")
            return
        self._send(_ok_body(), request_id="req-1")


def _ok_body() -> str:
    return _responses_body("req-1", "pong")


@pytest.fixture(scope="module")
def stub_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()


@pytest.fixture()
def ledger(tmp_path):
    return BudgetLedger(
        tmp_path / "ledger.jsonl", batch_id="b1", max_requests=3, cost_cap_usd=1.0
    )


def _call(server, *, mode, timeout=5.0):
    _Stub.mode = mode
    client = build_client(base_url=server, api_key="test", timeout_seconds=timeout)
    return complete_once(client, model="stub-model", system_prompt="s", user_prompt="u", max_output_tokens=32)


def test_429_counts_once_and_records_error(ledger, stub_server):
    _Stub.send_count = 0
    seq = ledger.reserve(kind="generate", est_cost_usd=0.001)
    with pytest.raises(Exception):
        _run(_call(stub_server, mode="429"))
    ledger.error(seq, kind="generate", detail="429", sent=True)
    assert _Stub.send_count == 1  # 无隐藏重试
    state = ledger.state()
    assert state.n_reserved == 1 and state.n_errors == 1


def test_5xx_counts_once_and_records_error(ledger, stub_server):
    _Stub.send_count = 0
    seq = ledger.reserve(kind="judge", est_cost_usd=0.001)
    with pytest.raises(Exception):
        _run(_call(stub_server, mode="500"))
    ledger.error(seq, kind="judge", detail="500", sent=True)
    assert _Stub.send_count == 1
    assert ledger.state().n_errors == 1


def test_fail_before_send_does_not_reach_server(ledger, tmp_path):
    _Stub.send_count = 0
    seq = ledger.reserve(kind="generate", est_cost_usd=0.001)
    client = build_client(base_url="http://127.0.0.1:9/v1", api_key="test", timeout_seconds=1.0)
    with pytest.raises(Exception):
        _run(complete_once(client, model="m", system_prompt="s", user_prompt="u", max_output_tokens=8))
    ledger.error(seq, kind="generate", detail="connection refused", sent=False)
    assert _Stub.send_count == 0
    assert ledger.state().n_reserved == 1  # 扣占不回滚,保守计费


def test_timeout_after_send_consumes_quota(ledger, stub_server):
    _Stub.send_count = 0
    seq = ledger.reserve(kind="generate", est_cost_usd=0.001)
    with pytest.raises(Exception):
        _run(_call(stub_server, mode="slow", timeout=0.3))
    ledger.error(seq, kind="generate", detail="timeout", sent=True)
    assert _Stub.send_count == 1
    assert ledger.state().n_errors == 1


def test_restart_resume_shares_quota(tmp_path):
    path = tmp_path / "ledger.jsonl"
    first = BudgetLedger(path, batch_id="b1", max_requests=2, cost_cap_usd=None)
    first.reserve(kind="generate", est_cost_usd=0.0)
    first.reserve(kind="judge", est_cost_usd=0.0)
    # 新实例模拟重启;额度不重置。
    second = BudgetLedger(path, batch_id="b1", max_requests=2, cost_cap_usd=None)
    with pytest.raises(BudgetExceeded):
        second.reserve(kind="generate", est_cost_usd=0.0)
    assert second.state().n_reserved == 2


def test_usage_missing_is_unknown_not_zero(ledger, stub_server):
    seq = ledger.reserve(kind="generate", est_cost_usd=0.002)
    res = _run(_call(stub_server, mode="no_usage"))
    assert res["usage"] is None
    ledger.response(seq, actual_cost_usd=None, usage=None)
    state = ledger.state()
    assert state.unknown_cost_entries == 1
    assert state.known_actual_cost_usd == 0.0


def test_cost_cap_blocks_send(tmp_path, stub_server):
    _Stub.send_count = 0
    led = BudgetLedger(tmp_path / "ledger.jsonl", batch_id="b1", max_requests=10, cost_cap_usd=0.015)
    led.reserve(kind="generate", est_cost_usd=0.006)
    led.reserve(kind="generate", est_cost_usd=0.006)
    with pytest.raises(BudgetExceeded, match="费用上限"):
        led.reserve(kind="generate", est_cost_usd=0.006)
    assert _Stub.send_count == 0
    led.response(1, actual_cost_usd=0.001, usage={"prompt_tokens": 1})
    # 结算替换预留,不重复占用:已知 0.001 + 未结算预留 0.006 + 新预留 0.002 = 0.009 ≤ 0.015。
    led.reserve(kind="generate", est_cost_usd=0.002)
    # 超过上限的新预留仍被拒绝。
    with pytest.raises(BudgetExceeded):
        led.reserve(kind="generate", est_cost_usd=0.01)


def test_quota_exhausted_then_no_send(tmp_path, stub_server):
    _Stub.send_count = 0
    led = BudgetLedger(tmp_path / "ledger.jsonl", batch_id="b1", max_requests=2, cost_cap_usd=None)
    for _ in range(2):
        seq = led.reserve(kind="generate", est_cost_usd=0.0)
        _run(_call(stub_server, mode="ok"))
        led.response(seq, actual_cost_usd=0.0, usage={"prompt_tokens": 1})
    assert _Stub.send_count == 2
    with pytest.raises(BudgetExceeded):
        led.reserve(kind="generate", est_cost_usd=0.0)
    assert _Stub.send_count == 2  # 额度用尽后不再发送


def _run(coro):
    import asyncio

    return asyncio.run(coro)


def test_judge_request_carries_output_cap_and_no_implicit_retry(monkeypatch):
    import sys
    import types

    from benchmark.qa.judge import JudgeConfig, judge_answer

    captured: dict = {}

    class _Resp:
        output_text = '{"scores":{"faithfulness":1,"answer_relevance":1,"completeness":1,"answer_correctness":1},"rationale":"ok"}'
        usage = types.SimpleNamespace(input_tokens=10, output_tokens=5, total_tokens=15)
        id = "resp-judge"
        model = "served-model"
        _hidden_params = {"headers": {"x-request-id": "req-judge"}}

    def fake_responses(**kwargs):
        captured.update(kwargs)
        return _Resp()

    monkeypatch.setitem(
        sys.modules, "litellm", types.SimpleNamespace(responses=fake_responses, cache=None)
    )
    monkeypatch.setenv("JUDGE_API_KEY", "k")
    out = judge_answer(
        question="q",
        answer="a",
        context="c",
        gold_answer="g",
        must_have_statements=[],
        config=JudgeConfig(model="m", max_output_tokens=64),
    )
    assert out["error"] is None
    assert captured["num_retries"] == 0
    assert captured["max_output_tokens"] == 64
    assert captured["text"] == {"format": {"type": "json_object"}}
    assert captured["input"][0]["role"] == "system"
    assert out["usage"]["request_count"] == 1
    assert out["usage"]["prompt_tokens"] == 10
    assert out["usage"]["request_id"] == "req-judge"


def test_manifest_immutable_on_restart(tmp_path):
    path = tmp_path / "ledger.jsonl"
    BudgetLedger(path, batch_id="b1", max_requests=2, cost_cap_usd=1.0)
    from benchmark.pace_research.budget_ledger import BatchManifestMismatch

    # 重启后放大请求额度:拒绝。
    with pytest.raises(BatchManifestMismatch):
        BudgetLedger(path, batch_id="b1", max_requests=10, cost_cap_usd=1.0)
    # 重启后放大费用上限:拒绝。
    with pytest.raises(BatchManifestMismatch):
        BudgetLedger(path, batch_id="b1", max_requests=2, cost_cap_usd=99.0)
    # 参数一致:允许。
    BudgetLedger(path, batch_id="b1", max_requests=2, cost_cap_usd=1.0)


def test_closed_batch_refused(tmp_path):
    path = tmp_path / "ledger.jsonl"
    led = BudgetLedger(path, batch_id="old", max_requests=2, cost_cap_usd=None)
    led.reserve(kind="generate", est_cost_usd=0.0)
    BudgetLedger.seal(path, batch_id="old", reason="超额封存", historical={"http_sends_lower_bound": 42})
    from benchmark.pace_research.budget_ledger import BatchClosed

    with pytest.raises(BatchClosed):
        BudgetLedger(path, batch_id="old", max_requests=2, cost_cap_usd=None)


def test_concurrent_reservations_do_not_exceed_quota(tmp_path):
    path = tmp_path / "ledger.jsonl"
    BudgetLedger(path, batch_id="b1", max_requests=5, cost_cap_usd=None)
    results: list[int] = []
    errors: list[str] = []
    lock = threading.Lock()

    def worker() -> None:
        led = BudgetLedger(path, batch_id="b1", max_requests=5, cost_cap_usd=None)
        try:
            seq = led.reserve(kind="generate", est_cost_usd=0.0)
            with lock:
                results.append(seq)
        except BudgetExceeded:
            with lock:
                errors.append("exceeded")

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 5
    assert len(errors) == 15
    assert len(set(results)) == 5  # 序号唯一,无覆盖


@pytest.mark.parametrize("bad", [-1.0, float("nan"), float("inf")])
def test_nonfinite_amounts_rejected(tmp_path, bad):
    path = tmp_path / "ledger.jsonl"
    with pytest.raises(ValueError):
        BudgetLedger(path, batch_id="b1", max_requests=1, cost_cap_usd=bad)
    led = BudgetLedger(path, batch_id="b2", max_requests=1, cost_cap_usd=None)
    with pytest.raises(ValueError):
        led.reserve(kind="generate", est_cost_usd=bad)
    seq = led.reserve(kind="generate", est_cost_usd=0.0)
    with pytest.raises(ValueError):
        led.response(seq, actual_cost_usd=bad, usage=None)


def test_unknown_cost_keeps_reservation_occupied(tmp_path):
    path = tmp_path / "ledger.jsonl"
    led = BudgetLedger(path, batch_id="b1", max_requests=5, cost_cap_usd=0.02)
    seq = led.reserve(kind="judge", est_cost_usd=0.01)
    led.response(seq, actual_cost_usd=None, usage=None)
    st = led.state()
    assert st.unknown_cost_entries == 1
    assert st.reserved_upper_bound_usd == pytest.approx(0.01)
    # 未知费用继续占用预留:再预留 0.02 会超过上限。
    with pytest.raises(BudgetExceeded):
        led.reserve(kind="judge", est_cost_usd=0.02)


def _judge_call(api_base: str, *, timeout: float | None = None, mode: str = "ok"):
    from benchmark.qa.judge import JudgeConfig, judge_answer

    _Stub.mode = mode
    return judge_answer(
        question="q",
        answer="a",
        context="c",
        gold_answer="g",
        must_have_statements=[],
        config=JudgeConfig(model="openai/stub-model", api_base=api_base, max_output_tokens=32, timeout_seconds=timeout),
    )


def test_real_judge_path_429_single_http_request(stub_server, monkeypatch):
    monkeypatch.setenv("JUDGE_API_KEY", "k")
    _Stub.send_count = 0
    out = _judge_call(stub_server, mode="429")
    assert _Stub.send_count == 1  # litellm num_retries=0 生效
    assert out["error"] and out["error_kind"] == "sent"
    assert out["usage"]["request_count"] == 1


def test_real_judge_path_5xx_single_http_request(stub_server, monkeypatch):
    monkeypatch.setenv("JUDGE_API_KEY", "k")
    _Stub.send_count = 0
    out = _judge_call(stub_server, mode="500")
    assert _Stub.send_count == 1
    assert out["error_kind"] == "sent"


def test_real_judge_path_timeout_single_send_state_unknown(stub_server, monkeypatch):
    monkeypatch.setenv("JUDGE_API_KEY", "k")
    _Stub.send_count = 0
    out = _judge_call(stub_server, timeout=0.3, mode="slow")
    assert _Stub.send_count == 1
    assert out["error_kind"] == "unknown"


def test_judge_parse_failure_preserves_usage(stub_server, monkeypatch):
    monkeypatch.setenv("JUDGE_API_KEY", "k")
    out = _judge_call(stub_server, mode="badjson")
    assert out["error_kind"] == "sent"  # 解析失败=已收到响应
    assert out["usage"]["prompt_tokens"] == 10
    assert out["usage"]["request_id"] == "req-bad"


def test_closed_only_batch_rejected_at_init_without_creating_files(tmp_path):
    from benchmark.pace_research.budget_ledger import BatchClosed

    path = tmp_path / "ledger.jsonl"
    (tmp_path / "old.closed.json").write_text(json.dumps({"batch_id": "old"}), encoding="utf-8")
    with pytest.raises(BatchClosed):
        BudgetLedger(path, batch_id="old", max_requests=36, cost_cap_usd=1.0)
    assert not (tmp_path / "old.manifest.json").exists()
    assert not path.exists()


@pytest.mark.parametrize("status", ["401", "403"])
def test_real_judge_path_auth_errors_classified_sent(stub_server, monkeypatch, status):
    monkeypatch.setenv("JUDGE_API_KEY", "k")
    _Stub.send_count = 0
    out = _judge_call(stub_server, mode=status)
    assert _Stub.send_count == 1
    assert out["error_kind"] == "sent"  # 有 HTTP 响应即已发送,不误判为 not_sent


def test_judge_score_cast_error_keeps_usage_and_is_sent(stub_server, monkeypatch):
    monkeypatch.setenv("JUDGE_API_KEY", "k")
    _Stub.send_count = 0
    out = _judge_call(stub_server, mode="badscores")
    assert _Stub.send_count == 1
    assert out["error_kind"] == "sent"
    assert out["error"].startswith("score_cast_error")
    assert out["usage"]["prompt_tokens"] == 10
    assert out["usage"]["request_id"] == "req-badscore"


def test_state_counts_mixed_exact_and_upper(tmp_path):
    """内部汇总:精确 + 上界混合时,合计仍标为上界。"""
    led = BudgetLedger(tmp_path / "ledger.jsonl", batch_id="b1", max_requests=10, cost_cap_usd=None)
    exact = led.reserve(kind="generate", est_cost_usd=0.0018)
    led.response(
        exact,
        actual_cost_usd=0.0018,
        usage={
            "prompt_tokens": 1000,
            "cached_input_tokens": 400,
            "completion_tokens": 100,
            "total_tokens": 1100,
        },
        upper_bound=False,
    )
    upper = led.reserve(kind="judge", est_cost_usd=0.00225)
    led.response(
        upper,
        actual_cost_usd=0.00225,
        usage={"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100},
        upper_bound=True,
    )
    state = led.state()
    assert state.n_exact_cost_entries == 1
    assert state.n_upper_bound_entries == 1
    assert state.known_cost_is_upper_bound is True
    assert state.known_actual_cost_usd == pytest.approx(0.00405, rel=1e-9)
    assert state.prompt_tokens == 2000
    assert state.cached_input_tokens == 400
    assert state.completion_tokens == 200
    assert state.total_tokens == 2200
    assert state.n_usage_known == 2
    assert state.n_usage_unknown == 0

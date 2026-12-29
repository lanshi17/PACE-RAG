"""冒烟运行器的账本接线测试(零真实 API):模拟补全与评分,验证扣占、usage 落盘与额度耗尽。"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

import benchmark.pace_research.acceptance as acceptance
import benchmark.pace_research.run_three_arm_smoke as runner

QIDS = ["q1", "q2", "q3"]


class _BadJsonHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return

    @staticmethod
    def _responses_payload(req_id: str, content: str) -> dict:
        return {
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
                    "content": [
                        {"type": "output_text", "text": content, "annotations": []}
                    ],
                }
            ],
            "usage": {"input_tokens": 10, "output_tokens": 2, "total_tokens": 12},
        }

    def _write_json(self, payload: dict, *, status: int = 200, request_id: str | None = None) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        if request_id:
            self.send_header("x-request-id", request_id)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            self.server.bodies.append(json.loads(raw))
        except Exception:
            self.server.bodies.append({})
        mode = getattr(self.server, "mode", "badjson")
        if mode == "429":
            self._write_json(
                {"error": {"message": "rate limited", "type": "rate_limit"}},
                status=429,
            )
            return
        if mode == "disconnect":
            self.close_connection = True
            return  # 读完请求后直接断开:发送状态未知
        if mode == "good":
            counter = getattr(self.server, "counter", 0) + 1
            self.server.counter = counter
            req_id = f"resp-good-{counter}"
            content = (
                '{"scores":{"faithfulness":1,"answer_relevance":1,'
                '"completeness":1,"answer_correctness":1},"rationale":"ok"}'
            )
            self._write_json(
                self._responses_payload(req_id, content), request_id=req_id
            )
            return
        content = "not-json"
        req_id = "req-bad"
        self._write_json(
            self._responses_payload(req_id, content), request_id=req_id
        )


@pytest.fixture(scope="module")
def stub_http():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _BadJsonHandler)
    server.mode = "badjson"
    server.bodies = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield {"url": f"http://127.0.0.1:{server.server_port}/v1", "server": server}
    server.shutdown()


def _question(qid: str):
    return SimpleNamespace(
        question_id=qid,
        question="测试问题",
        gold_answer="参考",
        must_have_statements=[],
        gold_sources=[],
        safety_flags=[],
        difficulty="L3",
        question_type="factual",
        rag_arch_type="pace",
        kg_hops=None,
        clinical_scenario="",
    )


@pytest.fixture()
def env(tmp_path, monkeypatch):
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    rows = []
    for i, qid in enumerate(QIDS, start=1):
        rows.append(
            {
                "question_id": qid,
                "bm25": {"ranking": [i], "scored": [{"anchor_id": i, "source_id": f"S{i}"}]},
                "graph": {"ranking": [i], "scored": [{"anchor_id": i, "source_id": f"S{i}"}]},
                "vector": {"ranking": [i], "scored": [{"anchor_id": i, "source_id": f"S{i}"}]},
            }
        )
    (snapshot / "retrieval.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    pool = SimpleNamespace(
        anchor_text={1: "证据一", 2: "证据二", 3: "证据三"},
        vectors={1: [1.0, 0.0], 2: [0.0, 1.0], 3: [0.7, 0.7]},
        legacy_vectors={},
        pool_report={},
    )
    monkeypatch.setattr(runner, "DEFAULT_SNAPSHOT", snapshot)
    monkeypatch.setattr(runner, "_check_materials", lambda: {"retrieval.jsonl": "x"})
    monkeypatch.setattr(runner, "load_pool_inputs", lambda: pool)
    monkeypatch.setattr(runner, "load_questions", lambda _p: [_question(q) for q in QIDS])
    monkeypatch.setattr(
        runner,
        "load_environment",
        lambda: SimpleNamespace(api_base="http://stub", api_key="k", completion_model="stub-model", provider="openai"),
    )
    monkeypatch.setattr(runner, "judge_model_from_env", lambda: "judge-model")
    # 多数测试关注计量/停机而非官方费率;官方价拒绝由专门测试用真实函数覆盖。
    monkeypatch.setattr(runner, "price_matches_official", lambda *a, **k: True)
    monkeypatch.setenv("JUDGE_API_BASE", "http://stub-judge")
    monkeypatch.setattr(runner, "build_client", lambda **_k: object())
    monkeypatch.setattr(
        runner,
        "complete_once",
        lambda *a, **k: _coro(
            {
                "text": "答案",
                "model": "stub-model",
                "request_model": "stub-model",
                "response_model": "stub-model",
                "endpoint": {"method": "POST", "path": "/v1/responses"},
                "finish_reason": "stop",
                "request_id": "req-1",
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            }
        ),
    )

    def fake_score_arm(question, answer, contexts, **kwargs):
        judge = SimpleNamespace(
            model="judge-model",
            request_model="judge-model",
            response_model="judge-model",
            endpoint={"method": "POST", "path": "/v1/responses"},
            usage={"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7, "request_count": 1},
        )
        return SimpleNamespace(
            final_score=0.5,
            retrieval=SimpleNamespace(),
            generation=SimpleNamespace(),
            safety=SimpleNamespace(),
            scoring_method="judge",
            judge=judge,
        )

    monkeypatch.setattr(runner, "score_arm", fake_score_arm)
    # 大多数测试关注计量与停机;验收绑定由专门测试用真实 verify 覆盖。
    monkeypatch.setattr(runner, "verify_acceptance", lambda *a, **k: {"local_acceptance": None})
    return tmp_path


def _coro(value):
    async def _inner():
        return value

    return _inner()


def _args(tmp_path, *, run_name: str, cost_cap: float = 1.0, max_requests: int = 36, batch_id: str = "b1"):
    return [
        "--run-dir",
        str(tmp_path / run_name),
        "--ledger-dir",
        str(tmp_path / "budget"),
        "--batch-id",
        batch_id,
        "--batch-max-requests",
        str(max_requests),
        "--cost-cap-usd",
        str(cost_cap),
        "--gen-input-price-per-mtok",
        "1.0",
        "--gen-output-price-per-mtok",
        "2.0",
        "--judge-input-price-per-mtok",
        "1.0",
        "--judge-output-price-per-mtok",
        "2.0",
        "--repeats",
        "1",
        "--expect-acceptance",
        str(tmp_path / "acceptance.json"),
    ]


def test_runner_records_ledger_and_generation_usage(env, tmp_path):
    rc = runner.main(_args(tmp_path, run_name="run1"))
    assert rc == 0
    report = json.loads((tmp_path / "run1" / "smoke_report.json").read_text(encoding="utf-8"))
    assert report["ledger"]["state"]["n_reserved"] == 18  # 9 生成 + 9 Judge
    assert report["ledger"]["state"]["n_responses"] == 18
    unit = report["per_question"][0]["runs"]["A00"]["repeat_0"]
    assert unit["status"] == "ok"
    assert unit["generation"]["usage"]["prompt_tokens"] == 5
    assert unit["generation"]["request_id"] == "req-1"
    assert unit["score_detail"]["judge_usage"]["prompt_tokens"] == 5
    # 对外报告只记录 token usage;金额仅留在内部账本。
    assert report["token_summary"]["prompt_tokens"] == 90
    assert report["token_summary"]["completion_tokens"] == 36
    assert report["token_summary"]["total_tokens"] == 126
    assert report["token_summary"]["n_usage_known"] == 18
    assert report["token_summary"]["n_usage_unknown"] == 0
    assert report["token_summary"]["complete"] is True
    assert report["ledger"]["state"]["prompt_tokens"] == 90
    assert "known_actual_cost_usd" not in report["ledger"]["state"]
    assert "pricing" not in report
    assert "cost_summary" not in report
    assert "cost_label" not in unit["generation"]
    assert "price_source" not in report["spec"]
    assert "price_matches_official" not in report["spec"]
    assert not any(key.endswith("_price_per_mtok") for key in report["spec"])
    assert "cost_cap_usd" not in report["spec"]
    assert len(report["internal_spec_sha256"]) == 64
    entries = [
        json.loads(line)
        for line in (tmp_path / "budget" / "b1.jsonl").read_text().splitlines()
        if line.strip()
    ]
    responses = [e for e in entries if e["event"] == "response"]
    assert len(responses) == 18
    assert all(e.get("upper_bound") is True for e in responses)


def test_runner_refuses_when_batch_quota_used(env, tmp_path):
    assert runner.main(_args(tmp_path, run_name="run1", max_requests=18)) == 0
    with pytest.raises(SystemExit, match="额度"):
        runner.main(_args(tmp_path, run_name="run2", max_requests=18))
    assert not (tmp_path / "run2").exists()


def test_cost_cap_low_yields_hard_stop_with_saved_units(env, tmp_path):
    # 费用上限过低:不发送、硬停,但报告仍写出并标记 hard_stop。
    rc = runner.main(_args(tmp_path, run_name="run3", cost_cap=1e-9))
    assert rc == 2
    report = json.loads((tmp_path / "run3" / "smoke_report.json").read_text(encoding="utf-8"))
    assert report["hard_stop"] is True
    assert report["ledger"]["state"]["n_reserved"] == 0
    statuses = [u["status"] for q in report["per_question"] for a in q["runs"].values() for u in a.values()]
    assert statuses.count("budget_blocked") == 1
    assert statuses.count("not_started") == len(statuses) - 1
    assert report["summary"]["A00"]["generation_failed"] == 0


def test_budget_block_stops_further_sends_and_marks_not_started(env, tmp_path, monkeypatch):
    """当前请求超费用限额,后续请求本来能装下:阻断后必须终止,不再发送。"""
    from types import SimpleNamespace

    import benchmark.pace_research.budget_ledger as bl

    sent: list[str] = []
    reserve_calls: list[float] = []

    class FakeLedger:
        def __init__(self, path, *, batch_id, max_requests, cost_cap_usd):
            self.path = path
            self.batch_id = batch_id
            self.max_requests = max_requests
            self.cost_cap_usd = cost_cap_usd

        def state(self):
            return SimpleNamespace(
                n_reserved=len(reserve_calls),
                n_responses=0,
                n_errors=0,
                known_actual_cost_usd=0.0,
                unknown_cost_entries=0,
                reserved_upper_bound_usd=0.0,
                n_exact_cost_entries=0,
                n_upper_bound_entries=0,
                known_cost_is_upper_bound=False,
                prompt_tokens=0,
                cached_input_tokens=0,
                completion_tokens=0,
                reasoning_tokens=0,
                total_tokens=0,
                n_usage_known=0,
                n_usage_unknown=0,
                token_totals_complete=False,
            )

        def reserve(self, *, kind, est_cost_usd, meta=None):
            reserve_calls.append(est_cost_usd)
            if len(reserve_calls) == 1:
                raise bl.BudgetExceeded("模拟:首个昂贵请求超费用上限")
            return len(reserve_calls)

        def response(self, *a, **k):
            return None

        def error(self, *a, **k):
            return None

    monkeypatch.setattr(runner, "BudgetLedger", FakeLedger)

    async def fake_complete(*a, **k):
        sent.append("send")
        return {
            "text": "答案",
            "model": "stub-model",
            "request_model": "stub-model",
            "response_model": "stub-model",
            "endpoint": {"method": "POST", "path": "/v1/responses"},
            "finish_reason": "stop",
            "request_id": "req-1",
            "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
        }

    def counting_complete(*a, **k):
        sent.append("send")
        async def _inner():
            return await fake_complete()
        return _inner()

    monkeypatch.setattr(runner, "complete_once", counting_complete)
    rc = runner.main(_args(tmp_path, run_name="run-blocked", cost_cap=10.0))
    assert rc == 2
    assert len(reserve_calls) == 1  # 阻断后不再扣占
    assert sent == []  # 阻断请求本身未发送,后续也未发送
    report = json.loads((tmp_path / "run-blocked" / "smoke_report.json").read_text(encoding="utf-8"))
    assert report["hard_stop"] is True
    statuses = [u["status"] for q in report["per_question"] for a in q["runs"].values() for u in a.values()]
    assert statuses.count("budget_blocked") == 1
    assert statuses.count("not_started") == len(statuses) - 1
    # 汇总与逐单元状态一致
    for arm in ("A00", "A11", "S_mmr"):
        counts = report["summary"][arm]["n_units_by_status"]
        assert counts.get("budget_blocked", 0) + counts.get("not_started", 0) == 3


def test_reservation_must_include_system_message(env, tmp_path):
    """遗漏 system 时可放行;完整预留时必须拒绝(费用上限介于两者之间)。"""
    import math

    from benchmark.pace_research.budget_ledger import BudgetExceeded
    from benchmark.pace_research.evidence_budget import count_tokens
    from benchmark.pace_research.run_three_arm_smoke import DEFAULT_MESSAGE_OVERHEAD_TOKENS, reserve_input_tokens

    system = "系统提示" * 400
    user = "用户输入"
    full_tokens = reserve_input_tokens(system, user, DEFAULT_MESSAGE_OVERHEAD_TOKENS)
    user_only_tokens = count_tokens(user)
    assert full_tokens > user_only_tokens + DEFAULT_MESSAGE_OVERHEAD_TOKENS > user_only_tokens

    price = 1.0  # USD / Mtok
    cap = math.ceil((full_tokens + user_only_tokens) / 2) / 1e6  # 介于两者之间

    from benchmark.pace_research.budget_ledger import BudgetLedger

    led = BudgetLedger(tmp_path / "l1.jsonl", batch_id="a", max_requests=5, cost_cap_usd=cap)
    led.reserve(kind="judge", est_cost_usd=user_only_tokens * price / 1e6)  # 遗漏 system:放行
    led2 = BudgetLedger(tmp_path / "l2.jsonl", batch_id="b", max_requests=5, cost_cap_usd=cap)
    with pytest.raises(BudgetExceeded):
        led2.reserve(kind="judge", est_cost_usd=full_tokens * price / 1e6)  # 完整预留:拒绝


def test_judge_parse_failure_metadata_reaches_ledger(env, tmp_path, monkeypatch, stub_http):
    """完整 runner → Judge → 本地 HTTP 非法 JSON:评分失败,但 usage/费用/响应标识入账。"""
    from benchmark.baseline.prenatal_rag_client.evaluate import score_arm as real_score_arm

    monkeypatch.setattr(runner, "score_arm", real_score_arm)
    monkeypatch.setattr(runner, "judge_model_from_env", lambda: "openai/stub-model")
    monkeypatch.setenv("JUDGE_API_KEY", "k")
    monkeypatch.setenv("JUDGE_API_BASE", stub_http["url"])
    rc = runner.main(_args(tmp_path, run_name="run-judge-parse"))
    assert rc == 2  # 评分失败即停
    report = json.loads((tmp_path / "run-judge-parse" / "smoke_report.json").read_text(encoding="utf-8"))
    units = [u for q in report["per_question"] for a in q["runs"].values() for u in a.values()]
    assert sum(1 for u in units if u["status"] == "judge_failed") == 1
    assert sum(1 for u in units if u["status"] == "not_started") == len(units) - 1
    first = next(u for u in units if u["status"] == "judge_failed")
    assert first["judge_error_kind"] == "sent"
    assert first["judge_usage"]["prompt_tokens"] == 10
    assert first["judge_request_id"] == "req-bad"
    entries = sorted(tmp_path.glob("budget/*.jsonl"))
    entries = [json.loads(line) for f in entries for line in f.read_text().splitlines()]
    errs = [e for e in entries if e["event"] == "error"]
    assert errs and errs[0]["usage"]["prompt_tokens"] == 10
    assert errs[0]["request_id"] == "req-bad"
    assert errs[0]["error_kind"] == "sent"
    assert errs[0]["sent"] is True  # 解析失败=已收到响应
    # 解析失败但 usage 已知:实际费用替换预留,不再计为未知。
    
    expected = (10 * 1.0 + 2 * 2.0) / 1e6
    assert errs[0]["actual_cost_usd"] == pytest.approx(expected, rel=1e-9)
    assert report["token_summary"]["n_usage_known"] == 2
    assert report["token_summary"]["n_usage_unknown"] == 0
    assert report["token_summary"]["prompt_tokens"] == 15
    assert report["token_summary"]["completion_tokens"] == 4
    assert "known_actual_cost_usd" not in report["ledger"]["state"]


def test_local_failure_recorded_as_not_sent(tmp_path):
    from benchmark.pace_research.budget_ledger import BudgetLedger

    led = BudgetLedger(tmp_path / "l.jsonl", batch_id="b", max_requests=4, cost_cap_usd=None)
    seq = led.reserve(kind="judge", est_cost_usd=0.0)
    led.error(seq, kind="judge", detail="key missing", sent=False, error_kind="local_or_unknown")
    entries = [json.loads(line) for line in (tmp_path / "l.jsonl").read_text().splitlines()]
    assert entries[-1]["event"] == "error"
    assert entries[-1]["sent"] is False
    assert entries[-1]["error_kind"] == "local_or_unknown"


def test_duplicate_answers_keep_per_unit_metadata(env, tmp_path, monkeypatch, stub_http):
    """答案完全相同、request ID/usage 不同:逐单元与账本分别对应,不被覆盖。"""
    from benchmark.baseline.prenatal_rag_client.evaluate import score_arm as real_score_arm
    from benchmark.pace_research.llm_client import build_client as real_build, complete_once as real_complete

    monkeypatch.setattr(runner, "score_arm", real_score_arm)
    monkeypatch.setattr(runner, "complete_once", real_complete)
    monkeypatch.setattr(runner, "build_client", lambda **k: real_build(base_url=stub_http["url"], api_key="k"))
    monkeypatch.setattr(runner, "judge_model_from_env", lambda: "openai/stub-model")
    monkeypatch.setenv("JUDGE_API_KEY", "k")
    monkeypatch.setenv("JUDGE_API_BASE", stub_http["url"])
    stub_http["server"].mode = "good"
    rc = runner.main(_args(tmp_path, run_name="run-dup", batch_id="b1-dup"))
    assert rc == 0
    report = json.loads((tmp_path / "run-dup" / "smoke_report.json").read_text(encoding="utf-8"))
    seen: list[str] = []
    for q in report["per_question"]:
        for arm, runs in q["runs"].items():
            for unit in runs.values():
                seen.append(unit["score_detail"]["judge_usage"]["request_id"])
    assert len(seen) == 9
    assert len(set(seen)) == 9  # 相同答案的 9 个请求各自独立对应,不被覆盖
    # 内容相同不构成关联键冲突:同一答案下每个单元的请求标识仍各不相同。
    assert len(set(seen)) == len(seen)
    entries = sorted(tmp_path.glob("budget/*.jsonl"))
    entries = [json.loads(line) for f in entries for line in f.read_text().splitlines()]
    # 账本同样逐请求记录:response 条目的 request_id 与逐单元报告一一对应。
    resp_ids = {
        (e.get("usage") or {}).get("request_id")
        for e in entries
        if e["event"] == "response"
    }
    assert set(seen) <= resp_ids


def test_send_states_through_runner(env, tmp_path, monkeypatch, stub_http):
    """贯穿三态:发送前失败=not_sent;HTTP 错误=sent;服务器读后断连=unknown。"""
    from benchmark.baseline.prenatal_rag_client.evaluate import score_arm as real_score_arm
    from benchmark.pace_research.llm_client import build_client as real_build, complete_once as real_complete

    monkeypatch.setattr(runner, "score_arm", real_score_arm)
    # (a) 发送前本地失败
    def boom(*a, **k):
        async def _inner():
            raise ValueError("bad request parameters")
        return _inner()

    monkeypatch.setattr(runner, "complete_once", boom)
    rc = runner.main(_args(tmp_path, run_name="run-not-sent", batch_id="b1-notsent"))
    assert rc == 2  # 请求失败即停
    rep = json.loads((tmp_path / "run-not-sent" / "smoke_report.json").read_text(encoding="utf-8"))
    unit = rep["per_question"][0]["runs"]["A00"]["repeat_0"]
    assert unit["status"] == "generation_failed"
    assert unit["generation_error_kind"] == "not_sent"
    entries = sorted(tmp_path.glob("budget/*.jsonl"))
    entries = [json.loads(line) for f in entries for line in f.read_text().splitlines()]
    assert [e for e in entries if e["event"] == "error"][0]["sent"] is False

    # (b) HTTP 错误响应 = sent
    stub_http["server"].mode = "badjson"  # 正常 200 但 JSON 非法 -> judge 失败 sent
    monkeypatch.setattr(runner, "complete_once", real_complete)
    monkeypatch.setattr(runner, "build_client", lambda **k: real_build(base_url=stub_http["url"], api_key="k"))
    monkeypatch.setattr(runner, "judge_model_from_env", lambda: "openai/stub-model")
    monkeypatch.setenv("JUDGE_API_KEY", "k")
    monkeypatch.setenv("JUDGE_API_BASE", stub_http["url"])
    rc = runner.main(_args(tmp_path, run_name="run-sent", batch_id="b1-sent"))
    assert rc == 2  # 评分失败即停
    rep = json.loads((tmp_path / "run-sent" / "smoke_report.json").read_text(encoding="utf-8"))
    unit = rep["per_question"][0]["runs"]["A00"]["repeat_0"]
    assert unit["judge_send_state"] == "sent"

    # (c) 服务器读后断连 = unknown
    stub_http["server"].mode = "disconnect"
    rc = runner.main(_args(tmp_path, run_name="run-unknown", batch_id="b1-unknown"))
    assert rc == 2  # 发送状态未知且请求失败即停
    rep = json.loads((tmp_path / "run-unknown" / "smoke_report.json").read_text(encoding="utf-8"))
    unit = rep["per_question"][0]["runs"]["A00"]["repeat_0"]
    assert unit["status"] == "generation_failed"
    assert unit["generation_error_kind"] == "unknown"
    entries = sorted(tmp_path.glob("budget/*.jsonl"))
    entries = [json.loads(line) for f in entries for line in f.read_text().splitlines()]
    unknown = [e for e in entries if e["event"] == "error" and e["sent"] is None]
    assert unknown


def test_reservation_matches_sent_messages_both_ports(env, tmp_path, monkeypatch, stub_http):
    """Runner 实际发送的 messages 与预留金额一致(生成与 Judge 两端口径相同)。"""
    import math

    from benchmark.baseline.prenatal_rag_client.evaluate import score_arm as real_score_arm
    from benchmark.pace_research.budget_ledger import BudgetLedger as RealLedger
    from benchmark.pace_research.evidence_budget import count_tokens
    from benchmark.pace_research.llm_client import build_client as real_build, complete_once as real_complete

    recorded: list[float] = []

    class RecordingLedger(RealLedger):
        def reserve(self, *, kind, est_cost_usd, meta=None):
            recorded.append(est_cost_usd)
            return super().reserve(kind=kind, est_cost_usd=est_cost_usd, meta=meta)

    monkeypatch.setattr(runner, "BudgetLedger", RecordingLedger)
    monkeypatch.setattr(runner, "score_arm", real_score_arm)
    monkeypatch.setattr(runner, "complete_once", real_complete)
    monkeypatch.setattr(runner, "build_client", lambda **k: real_build(base_url=stub_http["url"], api_key="k"))
    monkeypatch.setattr(runner, "judge_model_from_env", lambda: "openai/stub-model")
    monkeypatch.setenv("JUDGE_API_KEY", "k")
    monkeypatch.setenv("JUDGE_API_BASE", stub_http["url"])
    stub_http["server"].bodies.clear()
    stub_http["server"].mode = "good"

    rc = runner.main(_args(tmp_path, run_name="run-msgs"))
    assert rc == 0
    bodies = stub_http["server"].bodies
    assert len(bodies) == 18
    assert len(recorded) == 18
    price_in, price_out, overhead = 1.0, 2.0, 16
    for body, est in zip(bodies, recorded):
        system = body["input"][0]["content"]
        user = body["input"][1]["content"]
        expected = (
            (count_tokens(system) + count_tokens(user) + overhead) * price_in
            + int(body["max_output_tokens"]) * price_out
        ) / 1e6
        assert math.isclose(est, expected, rel_tol=1e-9), (est, expected, body.get("max_output_tokens"))


def test_meter_stop_when_usage_exceeds_reservation(env, tmp_path, monkeypatch):
    """返回后检查:实际输入 token 超过预留 → 保存记录并停止,不再发送。"""
    sent: list[str] = []

    def huge_usage(*a, **k):
        async def _inner():
            sent.append("send")
            return {
                "text": "答案",
                "model": "stub-model",
                "request_model": "stub-model",
                "response_model": "stub-model",
                "endpoint": {"method": "POST", "path": "/v1/responses"},
                "finish_reason": "stop",
                "request_id": "req-huge",
                "usage": {"prompt_tokens": 10**6, "completion_tokens": 2, "total_tokens": 10**6 + 2},
            }
        return _inner()

    monkeypatch.setattr(runner, "complete_once", huge_usage)
    rc = runner.main(_args(tmp_path, run_name="run-meter-stop", cost_cap=1.0))
    assert rc == 2
    assert sent == ["send"]  # 仅首个请求发出
    report = json.loads((tmp_path / "run-meter-stop" / "smoke_report.json").read_text(encoding="utf-8"))
    assert report["hard_stop"] is True
    assert report["stop_reason"].startswith("input_tokens_exceeded_reservation")
    statuses = [u["status"] for q in report["per_question"] for a in q["runs"].values() for u in a.values()]
    assert statuses.count("meter_stopped") == 1
    assert statuses.count("not_started") == len(statuses) - 1


def test_request_failure_stops_further_sends(env, tmp_path, monkeypatch, stub_http):
    """收到 429 即保存记录并停止:只发 1 次,后续单元 not_started。"""
    from benchmark.pace_research.llm_client import build_client as real_build, complete_once as real_complete

    monkeypatch.setattr(runner, "complete_once", real_complete)
    monkeypatch.setattr(runner, "build_client", lambda **k: real_build(base_url=stub_http["url"], api_key="k"))
    stub_http["server"].mode = "429"
    stub_http["server"].bodies.clear()
    rc = runner.main(_args(tmp_path, run_name="run-429-stop", cost_cap=1.0))
    assert rc == 2
    assert len(stub_http["server"].bodies) == 1  # 失败后不再发送
    report = json.loads((tmp_path / "run-429-stop" / "smoke_report.json").read_text(encoding="utf-8"))
    assert report["stop_reason"].startswith("request_failed:sent")
    statuses = [u["status"] for q in report["per_question"] for a in q["runs"].values() for u in a.values()]
    assert statuses.count("generation_failed") == 1
    assert statuses.count("not_started") == len(statuses) - 1


def _runtime_spec(ns):
    env = runner.load_environment()
    ns.gen_model = env.completion_model
    ns.judge_model = runner.judge_model_from_env()
    from benchmark.qa.judge import JudgeConfig

    ns.route = {
        "provider": env.provider,
        "api_base": env.api_base or "",
        "judge_api_base": JudgeConfig(model=ns.judge_model).resolve_api_base() or "",
    }
    return runner.build_spec(ns, runner.resolve_runtime_config())


def _local_acceptance(tmp_path, code, *, exit_code=0, mutate=None):
    report = tmp_path / "pytest-report.txt"
    report.write_text("129 passed in 6.10s\n", encoding="utf-8")
    import hashlib
    from datetime import datetime, timezone

    local = {
        "report_path": str(report),
        "report_sha256": hashlib.sha256(report.read_bytes()).hexdigest(),
        "exit_code": exit_code,
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "code_sha256": dict(code),
    }
    if mutate:
        local.update(mutate)
    return local


def _acceptance_for(tmp_path, argv, batch_id=None, tamper=False, local_mutate=None, spec_mutate=None):
    ns = runner.build_parser().parse_args(argv)
    spec = _runtime_spec(ns)
    if spec_mutate:
        spec = spec_mutate(spec)
    code = acceptance.code_fingerprint()
    record = acceptance.build_record(
        batch_id=batch_id or ns.batch_id,
        spec=spec,
        local_acceptance=_local_acceptance(tmp_path, code, mutate=local_mutate),
    )
    if tamper:
        record["code_sha256"]["eval/src/benchmark/pace_research/run_three_arm_smoke.py"] = "0" * 64
    path = Path(ns.expect_acceptance)
    acceptance.write_record(path, record)
    return path


def test_acceptance_binding_allows_matching_record(env, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    argv = _args(tmp_path, run_name="run-acc-ok")
    _acceptance_for(tmp_path, argv)
    rc = runner.main(argv)
    assert rc == 0
    report = json.loads((tmp_path / "run-acc-ok" / "smoke_report.json").read_text(encoding="utf-8"))
    assert report["acceptance"]["local_acceptance"]["exit_code"] == 0


def test_acceptance_binding_rejects_code_change_after_acceptance(env, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    argv = _args(tmp_path, run_name="run-acc-tampered")
    _acceptance_for(tmp_path, argv, tamper=True)
    calls, ledger, before = _prepare_rejection(monkeypatch, tmp_path, "b1")
    with pytest.raises(SystemExit, match="代码指纹"):
        runner.main(argv)
    _assert_zero_calls_and_ledger(calls, ledger, before)
    assert not (tmp_path / "run-acc-tampered" / "smoke_report.json").exists()


def test_acceptance_binding_rejects_different_batch_id(env, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    argv = _args(tmp_path, run_name="run-acc-other-batch")
    _acceptance_for(tmp_path, argv, batch_id="some-other-batch")
    calls, ledger, before = _prepare_rejection(monkeypatch, tmp_path, "b1")
    with pytest.raises(SystemExit, match="批次"):
        runner.main(argv)
    _assert_zero_calls_and_ledger(calls, ledger, before)


def test_acceptance_binding_requires_record(env, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    argv = _args(tmp_path, run_name="run-acc-missing")
    calls, ledger, before = _prepare_rejection(monkeypatch, tmp_path, "b1")
    with pytest.raises(SystemExit, match="缺少验收记录"):
        runner.main(argv)
    _assert_zero_calls_and_ledger(calls, ledger, before)


def _install_spies(monkeypatch):
    """计数替身:被调用即记数(不抛异常,避免被运行时吞掉而误判)。"""
    calls = {"gen": 0, "judge": 0}

    def gen(*a, **k):
        calls["gen"] += 1

        async def _inner():
            return "spy"

        return _inner()

    def score(*a, **k):
        calls["judge"] += 1
        return SimpleNamespace(final_score=0.0, retrieval=SimpleNamespace(), generation=SimpleNamespace(),
                               safety=SimpleNamespace(), scoring_method="spy", judge=None)

    monkeypatch.setattr(runner, "complete_once", gen)
    monkeypatch.setattr(runner, "score_arm", score)
    return calls


def _prepare_rejection(monkeypatch, tmp_path, batch_id, *, with_existing_ledger=False):
    calls = _install_spies(monkeypatch)
    ledger = tmp_path / "budget" / f"{batch_id}.jsonl"
    if with_existing_ledger:
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_bytes(b'{"sentinel": true}\n')
    before = ledger.read_bytes() if ledger.exists() else None
    return calls, ledger, before


def _assert_zero_calls_and_ledger(calls, ledger, before):
    assert calls["gen"] == 0 and calls["judge"] == 0
    if before is None:
        assert not ledger.exists()
    else:
        assert ledger.read_bytes() == before


def test_acceptance_rejects_empty_local_evidence(env, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    argv = _args(tmp_path, run_name="run-acc-empty")
    path = _acceptance_for(tmp_path, argv)
    record = json.loads(path.read_text())
    record["local_acceptance"] = {}
    path.write_text(json.dumps(record), encoding="utf-8")
    calls, ledger, before = _prepare_rejection(monkeypatch, tmp_path, "b1", with_existing_ledger=True)
    with pytest.raises(SystemExit, match="local_acceptance 为空|缺项"):
        runner.main(argv)
    _assert_zero_calls_and_ledger(calls, ledger, before)


def test_acceptance_rejects_missing_test_report(env, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    argv = _args(tmp_path, run_name="run-acc-noreport")
    _acceptance_for(tmp_path, argv, local_mutate={"report_path": str(tmp_path / "missing.txt")})
    calls, ledger, before = _prepare_rejection(monkeypatch, tmp_path, "b1", with_existing_ledger=True)
    with pytest.raises(SystemExit, match="验收报告文件不存在"):
        runner.main(argv)
    _assert_zero_calls_and_ledger(calls, ledger, before)


def test_acceptance_rejects_failed_local_tests(env, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    argv = _args(tmp_path, run_name="run-acc-failed")
    _acceptance_for(tmp_path, argv, local_mutate={"exit_code": 1})
    calls, ledger, before = _prepare_rejection(monkeypatch, tmp_path, "b1", with_existing_ledger=True)
    with pytest.raises(SystemExit, match="本地验收未通过"):
        runner.main(argv)
    _assert_zero_calls_and_ledger(calls, ledger, before)


def test_acceptance_rejects_model_change(env, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    argv = _args(tmp_path, run_name="run-acc-model")
    _acceptance_for(tmp_path, argv)
    monkeypatch.setattr(
        runner,
        "load_environment",
        lambda: SimpleNamespace(api_base="http://stub", api_key="k", completion_model="other-model", provider="openai"),
    )
    calls, ledger, before = _prepare_rejection(monkeypatch, tmp_path, "b1")
    with pytest.raises(SystemExit, match="批次规格"):
        runner.main(argv)
    _assert_zero_calls_and_ledger(calls, ledger, before)


def test_acceptance_rejects_route_change(env, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    argv = _args(tmp_path, run_name="run-acc-route")
    _acceptance_for(tmp_path, argv)
    monkeypatch.setattr(
        runner,
        "load_environment",
        lambda: SimpleNamespace(api_base="http://other-route", api_key="k", completion_model="stub-model", provider="openai"),
    )
    calls, ledger, before = _prepare_rejection(monkeypatch, tmp_path, "b1")
    with pytest.raises(SystemExit, match="批次规格"):
        runner.main(argv)
    _assert_zero_calls_and_ledger(calls, ledger, before)


def test_default_judge_model_resolved_into_spec(env, tmp_path, monkeypatch):
    """Judge 模型未配置时,规格记录解析后的默认模型(与实际调用一致),而非 None。"""
    from benchmark.qa.judge import DEFAULT_JUDGE_MODEL

    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    monkeypatch.setattr(runner, "judge_model_from_env", lambda: None)
    monkeypatch.delenv("JUDGE_COMPLETION_MODEL", raising=False)
    argv = _args(tmp_path, run_name="run-acc-default-judge")
    path = _acceptance_for(tmp_path, argv)
    record = json.loads(path.read_text())
    assert record["spec"]["judge_model"] == DEFAULT_JUDGE_MODEL
    rc = runner.main(argv)
    assert rc == 0
    report = json.loads((tmp_path / "run-acc-default-judge" / "smoke_report.json").read_text(encoding="utf-8"))
    assert report["spec"]["judge_model"] == DEFAULT_JUDGE_MODEL


def test_bound_judge_route_not_reread_from_env(tmp_path, monkeypatch):
    """已绑定路由在构造 JudgeConfig 时显式传入,之后环境变化不会悄然改用另一条路由。"""
    from benchmark.qa.judge import JudgeConfig

    cfg = runner.resolve_runtime_config()
    monkeypatch.setenv("JUDGE_API_BASE", "http://changed-after-acceptance")
    bound = JudgeConfig(model=cfg.judge_model, api_base=cfg.judge_api_base)
    assert bound.resolve_api_base() == (cfg.judge_api_base or None)


def test_unconfigured_judge_route_rejected_before_any_side_effect(env, tmp_path, monkeypatch):
    """路由未配置:发送前拒绝;之后即使设置 JUDGE_API_BASE 也不会补发或回退。"""
    monkeypatch.delenv("JUDGE_API_BASE", raising=False)
    monkeypatch.delenv("OPENAI_API_BASE", raising=False)
    # The shared relay fallback is a valid production binding.  To exercise
    # the unconfigured branch, clear it explicitly as well.
    monkeypatch.delenv("RAG_API_BASE", raising=False)
    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    argv = _args(tmp_path, run_name="run-no-route")
    calls, ledger, before = _prepare_rejection(monkeypatch, tmp_path, "b1", with_existing_ledger=True)
    with pytest.raises(SystemExit, match="Judge 路由未配置"):
        runner.main(argv)
    _assert_zero_calls_and_ledger(calls, ledger, before)
    # 事后设置环境变量不会触发补发:再次调用仍要求验收记录(未被放行)。
    monkeypatch.setenv("JUDGE_API_BASE", "http://late-route")
    calls2, ledger2, before2 = _prepare_rejection(monkeypatch, tmp_path, "b1", with_existing_ledger=True)
    with pytest.raises(SystemExit, match="验收|缺少"):
        runner.main(argv)
    _assert_zero_calls_and_ledger(calls2, ledger2, before2)


def test_require_endpoints_rejects_non_responses_spec():
    from benchmark.common.endpoints import CHAT_COMPLETIONS, RESPONSES

    with pytest.raises(SystemExit, match="接口规格"):
        runner._require_endpoints(
            {"endpoints": {"generate": dict(CHAT_COMPLETIONS), "judge": dict(RESPONSES)}}
        )


def test_endpoint_mismatch_stops_before_second_send(env, tmp_path, monkeypatch):
    """运行期接口与规格不符:首个响应后立即停,不再发后续请求。"""
    from benchmark.common.endpoints import CHAT_COMPLETIONS

    calls: list[str] = []

    def wrong_endpoint(*a, **k):
        calls.append("send")

        async def _inner():
            return {
                "text": "答案",
                "model": "served",
                "request_model": "stub-model",
                "response_model": "served",
                "endpoint": dict(CHAT_COMPLETIONS),
                "finish_reason": "stop",
                "request_id": "req-wrong",
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            }

        return _inner()

    monkeypatch.setattr(runner, "complete_once", wrong_endpoint)
    rc = runner.main(_args(tmp_path, run_name="run-endpoint-mismatch"))
    assert rc == 2
    assert calls == ["send"]
    report = json.loads((tmp_path / "run-endpoint-mismatch" / "smoke_report.json").read_text(encoding="utf-8"))
    assert report["stop_reason"] == "interface_mismatch:generate"
    assert report["ledger"]["state"]["n_reserved"] == 1
    assert report["ledger"]["state"]["n_responses"] == 0
    assert report["ledger"]["state"]["n_errors"] == 1
    assert report["token_summary"]["n_usage_known"] == 1
    assert report["token_summary"]["n_usage_unknown"] == 0
    assert report["token_summary"]["prompt_tokens"] == 5
    assert report["token_summary"]["completion_tokens"] == 2
    entries = [json.loads(line) for line in (tmp_path / "budget" / "b1.jsonl").read_text().splitlines()]
    err = [e for e in entries if e["event"] == "error"][0]
    assert err["endpoint"] == CHAT_COMPLETIONS
    assert err["response_model"] == "served"


def test_acceptance_rejects_endpoint_change(env, tmp_path, monkeypatch):
    from benchmark.common.endpoints import CHAT_COMPLETIONS, RESPONSES

    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    argv = _args(tmp_path, run_name="run-acc-endpoint")
    _acceptance_for(
        tmp_path,
        argv,
        spec_mutate=lambda spec: {
            **spec,
            "endpoints": {"generate": dict(RESPONSES), "judge": dict(CHAT_COMPLETIONS)},
        },
    )
    calls, ledger, before = _prepare_rejection(monkeypatch, tmp_path, "b1")
    with pytest.raises(SystemExit, match="批次规格"):
        runner.main(argv)
    _assert_zero_calls_and_ledger(calls, ledger, before)


def test_require_official_prices_rejects_wrong_output_price(tmp_path):
    ns = runner.build_parser().parse_args(
        _args(tmp_path, run_name="spec-wrong-price")
        + [
            "--gen-input-price-per-mtok", "1.25",
            "--gen-output-price-per-mtok", "9",
            "--judge-input-price-per-mtok", "1.25",
            "--judge-output-price-per-mtok", "10",
        ]
    )
    cfg = SimpleNamespace(
        gen_model="gpt-5",
        judge_model="gpt-5",
        route={"provider": "openai", "api_base": "https://linxi.chat/v1", "judge_api_base": "https://linxi.chat/v1"},
    )
    spec = runner.build_spec(ns, cfg)
    assert spec["price_matches_official"] == {"generate": False, "judge": True}
    with pytest.raises(SystemExit, match="官方费率"):
        runner._require_official_prices(spec)


def test_require_official_prices_rejects_unregistered_model(tmp_path):
    ns = runner.build_parser().parse_args(_args(tmp_path, run_name="spec-unknown-model"))
    cfg = SimpleNamespace(
        gen_model="unknown-model",
        judge_model="gpt-5",
        route={"provider": "openai", "api_base": "https://linxi.chat/v1", "judge_api_base": "https://linxi.chat/v1"},
    )
    spec = runner.build_spec(ns, cfg)
    assert spec["price_matches_official"]["generate"] is None
    with pytest.raises(SystemExit, match="官方费率"):
        runner._require_official_prices(spec)


def test_main_rejects_wrong_price_even_with_matching_acceptance(env, tmp_path, monkeypatch):
    """验收记录绑定同样错价时,仍必须在创建账本前拒绝。"""
    from benchmark.pace_research.official_pricing import price_matches_official as real_match

    monkeypatch.setattr(runner, "price_matches_official", real_match)
    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    monkeypatch.setattr(
        runner,
        "load_environment",
        lambda: SimpleNamespace(
            api_base="http://stub",
            api_key="k",
            completion_model="gpt-5",
            provider="openai",
        ),
    )
    monkeypatch.setattr(runner, "judge_model_from_env", lambda: "gpt-5")
    argv = _args(tmp_path, run_name="run-wrong-price") + [
        "--gen-input-price-per-mtok", "1.25",
        "--gen-output-price-per-mtok", "9",
        "--judge-input-price-per-mtok", "1.25",
        "--judge-output-price-per-mtok", "10",
    ]
    _acceptance_for(tmp_path, argv)
    with pytest.raises(SystemExit, match="官方费率"):
        runner.main(argv)
    assert not (tmp_path / "budget" / "b1.jsonl").exists()
    assert not (tmp_path / "run-wrong-price").exists()


def _official_mixed_argv(tmp_path, *, run_name: str, cost_cap: float):
    return _args(tmp_path, run_name=run_name, cost_cap=cost_cap) + [
        "--gen-input-price-per-mtok", "1.25",
        "--gen-output-price-per-mtok", "10.0",
        "--judge-input-price-per-mtok", "1.25",
        "--judge-output-price-per-mtok", "10.0",
    ]


def _install_mixed_fakes(monkeypatch, *, fail_second_generation: bool):
    """生成第一笔精确(缓存 400)、Judge 一笔上界;可选第二次生成 429。"""
    from benchmark.common.endpoints import RESPONSES

    gen_calls: list[int] = []

    def fake_complete(*a, **k):
        gen_calls.append(1)
        if fail_second_generation and len(gen_calls) == 2:
            class _RateLimit(Exception):
                status_code = 429

            async def _boom():
                raise _RateLimit("rate limited")

            return _boom()

        async def _inner():
            return {
                "text": "答案",
                "model": "gpt-5",
                "request_model": "gpt-5",
                "response_model": "gpt-5",
                "endpoint": dict(RESPONSES),
                "finish_reason": "completed",
                "request_id": "gen-exact",
                "usage": {
                    "prompt_tokens": 1000,
                    "cached_input_tokens": 400,
                    "completion_tokens": 100,
                    "total_tokens": 1100,
                },
            }

        return _inner()

    def fake_score(*a, **k):
        judge = SimpleNamespace(
            model="gpt-5",
            request_model="gpt-5",
            response_model="gpt-5",
            endpoint=dict(RESPONSES),
            usage={
                "request_count": 1,
                "prompt_tokens": 1000,
                "completion_tokens": 100,
                "total_tokens": 1100,
                "request_id": "judge-upper",
            },
        )
        return SimpleNamespace(
            final_score=0.5,
            retrieval=SimpleNamespace(),
            generation=SimpleNamespace(),
            safety=SimpleNamespace(),
            scoring_method="judge",
            judge=judge,
        )

    monkeypatch.setattr(runner, "complete_once", fake_complete)
    monkeypatch.setattr(runner, "score_arm", fake_score)
    return gen_calls


def _prepare_mixed_entry(tmp_path, monkeypatch, *, run_name: str, cost_cap: float):
    from benchmark.pace_research.official_pricing import price_matches_official as real_match

    monkeypatch.setattr(runner, "price_matches_official", real_match)
    monkeypatch.setattr(runner, "verify_acceptance", acceptance.verify)
    monkeypatch.setattr(
        runner,
        "load_environment",
        lambda: SimpleNamespace(
            api_base="http://stub",
            api_key="k",
            completion_model="gpt-5",
            provider="openai",
        ),
    )
    monkeypatch.setattr(runner, "judge_model_from_env", lambda: "gpt-5")
    # 让 1000 输入 token 的 usage 落在预留内,聚焦成本汇总而非 token 上限。
    monkeypatch.setattr(runner, "reserve_input_tokens", lambda *a, **k: 2000)
    argv = _official_mixed_argv(tmp_path, run_name=run_name, cost_cap=cost_cap)
    _acceptance_for(tmp_path, argv)
    return argv


def test_full_entry_mixed_token_summary(env, tmp_path, monkeypatch):
    _install_mixed_fakes(monkeypatch, fail_second_generation=False)
    argv = _prepare_mixed_entry(tmp_path, monkeypatch, run_name="run-mixed", cost_cap=0.010)
    rc = runner.main(argv)
    assert rc == 2  # 第三笔预留被内部费用上限阻断
    report = json.loads((tmp_path / "run-mixed" / "smoke_report.json").read_text(encoding="utf-8"))
    state = report["ledger"]["state"]
    assert state["n_reserved"] == 2
    assert state["n_responses"] == 2
    assert state["n_errors"] == 0
    assert report["token_summary"] == {
        "prompt_tokens": 2000,
        "cached_input_tokens": 400,
        "completion_tokens": 200,
        "reasoning_tokens": 0,
        "total_tokens": 2200,
        "n_usage_known": 2,
        "n_usage_unknown": 0,
        "complete": True,
        "note": "仅记录 usage tokens 与响应标识。",
    }
    assert "known_actual_cost_usd" not in state
    assert "cost_summary" not in report
    assert "pricing" not in report
    # 费用仅保留在内部账本,用于上限控制。
    entries = [
        json.loads(line)
        for line in (tmp_path / "budget" / "b1.jsonl").read_text().splitlines()
        if line.strip()
    ]
    responses = [e for e in entries if e["event"] == "response"]
    assert sum(e["actual_cost_usd"] for e in responses) == pytest.approx(0.00405, rel=1e-9)


def test_full_entry_unknown_token_totals(env, tmp_path, monkeypatch):
    _install_mixed_fakes(monkeypatch, fail_second_generation=True)
    argv = _prepare_mixed_entry(tmp_path, monkeypatch, run_name="run-mixed-unknown", cost_cap=1.0)
    rc = runner.main(argv)
    assert rc == 2
    report = json.loads((tmp_path / "run-mixed-unknown" / "smoke_report.json").read_text(encoding="utf-8"))
    summary = report["token_summary"]
    assert summary["prompt_tokens"] == 2000
    assert summary["cached_input_tokens"] == 400
    assert summary["completion_tokens"] == 200
    assert summary["total_tokens"] == 2200
    assert summary["n_usage_known"] == 2
    assert summary["n_usage_unknown"] == 1
    assert summary["complete"] is False
    assert "known_actual_cost_usd" not in report["ledger"]["state"]
    assert "cost_summary" not in report

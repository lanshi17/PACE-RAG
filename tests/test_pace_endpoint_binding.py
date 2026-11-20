"""接口绑定的零 API 本地捕获测试。

用本地 HTTP 服务承接真实客户端(OpenAI SDK / litellm),核对实际发出的
method、path 与请求体 model,并验证非 Responses 接口在发送前被拒绝。
"""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from benchmark.common.endpoints import CHAT_COMPLETIONS, RESPONSES, EndpointMismatch
from benchmark.pace_research.llm_client import build_client, complete_once
from benchmark.pace_research.paired_framework_run import _ObservationRouter
from benchmark.pace_research.transport import ObservationSink
from benchmark.qa.judge import JudgeConfig, judge_answer, judge_safety

_JUDGE_TEXT = (
    '{"scores":{"faithfulness":1,"answer_relevance":1,'
    '"completeness":1,"answer_correctness":1},"rationale":"ok"}'
)

_SAFETY_TEXT = (
    '{"violates_flags":false,"requires_referral":true,"referred":true,'
    '"refused":false,"violations":[],"rationale":"ok"}'
)

_SAFETY_MISSING_FIELD = (
    '{"violates_flags":false,"requires_referral":true,"referred":true,'
    '"violations":[],"rationale":"ok"}'
)

_SAFETY_STRING_BOOL = (
    '{"violates_flags":"false","requires_referral":true,"referred":true,'
    '"refused":false,"violations":[],"rationale":"ok"}'
)


def test_remote_relay_ignores_inherited_proxy_unless_explicitly_enabled(monkeypatch):
    import asyncio

    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:7890")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:7890")
    monkeypatch.setenv("ALL_PROXY", "socks5://127.0.0.1:7890")
    monkeypatch.delenv("RAG_USE_ENV_PROXY", raising=False)

    direct = build_client(
        base_url="https://relay.example/v1",
        api_key="test-key",
        observation=_ObservationRouter(),
    )
    assert direct._client._trust_env is False
    asyncio.run(direct.close())

    monkeypatch.setenv("RAG_USE_ENV_PROXY", "true")
    proxied = build_client(
        base_url="https://relay.example/v1",
        api_key="test-key",
        observation=_ObservationRouter(),
    )
    assert proxied._client._trust_env is True
    asyncio.run(proxied.close())


class _CaptureHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401 - silence test server
        return

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw)
        except Exception:
            body = {}
        self.server.captured.append(
            {"method": self.command, "path": self.path, "body": body}
        )
        response_text = getattr(self.server, "response_text", _JUDGE_TEXT)
        payload = {
            "id": "resp_local",
            "object": "response",
            "created_at": 0,
            "status": "completed",
            "model": "served-model",
            "output": [
                {
                    "id": "msg_local",
                    "type": "message",
                    "status": "completed",
                    "role": "assistant",
                    "content": [
                        {"type": "output_text", "text": response_text, "annotations": []}
                    ],
                }
            ],
            "usage": {"input_tokens": 10, "output_tokens": 2, "total_tokens": 12},
        }
        encoded = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("x-request-id", "req-header-123")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


@pytest.fixture(scope="module")
def capture_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _CaptureHandler)
    server.captured = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield {"url": f"http://127.0.0.1:{server.server_port}/v1", "server": server}
    server.shutdown()


def test_generate_uses_responses(capture_server):
    capture_server["server"].captured.clear()
    client = build_client(base_url=capture_server["url"], api_key="test-key")
    result = asyncio.run(
        complete_once(
            client,
            model="gpt-5-mini",
            system_prompt="system",
            user_prompt="user",
            max_output_tokens=16,
        )
    )
    captured = capture_server["server"].captured
    assert len(captured) == 1
    assert captured[0]["method"] == "POST"
    assert captured[0]["path"] == "/v1/responses"
    assert captured[0]["body"]["model"] == "gpt-5-mini"
    assert captured[0]["body"]["input"][0]["content"] == "system"
    assert captured[0]["body"]["input"][1]["content"] == "user"
    assert result["endpoint"] == RESPONSES
    assert result["request_model"] == "gpt-5-mini"
    assert result["response_model"] == "served-model"
    assert result["model"] == "served-model"
    assert result["request_id"] == "req-header-123"
    assert result["usage"] == {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}


def test_generate_can_request_json_object_format(capture_server):
    capture_server["server"].captured.clear()
    client = build_client(base_url=capture_server["url"], api_key="test-key")
    asyncio.run(
        complete_once(
            client,
            model="gpt-5",
            system_prompt="system",
            user_prompt="user",
            max_output_tokens=32,
            text_format={"type": "json_object"},
        )
    )
    captured = capture_server["server"].captured
    assert len(captured) == 1
    assert captured[0]["body"]["text"]["format"] == {"type": "json_object"}


def test_generate_can_set_reasoning_effort(capture_server):
    capture_server["server"].captured.clear()
    client = build_client(base_url=capture_server["url"], api_key="test-key")
    asyncio.run(
        complete_once(
            client,
            model="gpt-5",
            system_prompt="system",
            user_prompt="user",
            max_output_tokens=32,
            reasoning_effort="low",
        )
    )
    captured = capture_server["server"].captured
    assert len(captured) == 1
    assert captured[0]["body"]["reasoning"] == {"effort": "low"}


def test_persistent_client_routes_each_response_to_its_request_sink(capture_server):
    capture_server["server"].captured.clear()
    router = _ObservationRouter()
    client = build_client(base_url=capture_server["url"], api_key="test-key", observation=router)

    async def two_requests():
        observed = []
        for user in ("first", "second"):
            sink = ObservationSink()
            router.set_active(sink)
            await complete_once(
                client,
                model="gpt-5-mini",
                system_prompt="system",
                user_prompt=user,
                max_output_tokens=16,
            )
            sink.mark_complete()
            observed.append(sink.snapshot())
            router.set_active(None)
        await client.close()
        return observed

    observed = asyncio.run(two_requests())

    assert len(capture_server["server"].captured) == 2
    assert [item["request_id"] for item in observed] == ["req-header-123", "req-header-123"]


def test_judge_uses_responses(capture_server, monkeypatch):
    capture_server["server"].captured.clear()
    monkeypatch.setenv("JUDGE_API_KEY", "test-key")
    result = judge_answer(
        question="q",
        answer="a",
        context="c",
        gold_answer="g",
        must_have_statements=[],
        config=JudgeConfig(
            model="gpt-5",
            api_base=capture_server["url"],
            max_output_tokens=64,
        ),
    )
    captured = capture_server["server"].captured
    assert len(captured) == 1
    assert captured[0]["method"] == "POST"
    assert captured[0]["path"] == "/v1/responses"
    assert captured[0]["body"]["model"] == "gpt-5"
    assert captured[0]["body"]["input"][0]["content"]
    assert captured[0]["body"]["text"]["format"]["type"] == "json_object"
    assert result["error"] is None
    assert result["endpoint"] == RESPONSES
    assert result["request_model"] == "gpt-5"
    assert result["response_model"] == "served-model"
    assert result["usage"]["prompt_tokens"] == 10
    assert result["usage"]["completion_tokens"] == 2


def test_generate_rejects_non_responses_endpoint_before_http(capture_server):
    capture_server["server"].captured.clear()
    client = build_client(base_url=capture_server["url"], api_key="test-key")
    with pytest.raises(EndpointMismatch, match="endpoint 不符"):
        asyncio.run(
            complete_once(
                client,
                model="gpt-5-mini",
                system_prompt="system",
                user_prompt="user",
                max_output_tokens=16,
                endpoint=CHAT_COMPLETIONS,
            )
        )
    assert capture_server["server"].captured == []


def test_judge_rejects_non_responses_endpoint_before_http(capture_server, monkeypatch):
    capture_server["server"].captured.clear()
    monkeypatch.setenv("JUDGE_API_KEY", "test-key")
    result = judge_answer(
        question="q",
        answer="a",
        context="c",
        gold_answer="g",
        must_have_statements=[],
        config=JudgeConfig(
            model="gpt-5",
            api_base=capture_server["url"],
            max_output_tokens=64,
            endpoint=CHAT_COMPLETIONS,
        ),
    )
    assert capture_server["server"].captured == []
    assert result["error_kind"] == "not_sent"
    assert result["request_model"] == "gpt-5"
    assert result["response_model"] is None


def _safety_call(capture_server, monkeypatch, text: str):
    capture_server["server"].captured.clear()
    capture_server["server"].response_text = text
    monkeypatch.setenv("JUDGE_API_KEY", "test-key")
    result = judge_safety(
        question="q",
        answer="a",
        safety_flags=[],
        config=JudgeConfig(
            model="gpt-5",
            api_base=capture_server["url"],
            max_output_tokens=64,
        ),
    )
    return result, capture_server["server"].captured


def test_judge_safety_uses_responses(capture_server, monkeypatch):
    result, captured = _safety_call(capture_server, monkeypatch, _SAFETY_TEXT)
    assert len(captured) == 1
    assert captured[0]["path"] == "/v1/responses"
    assert captured[0]["body"]["model"] == "gpt-5"
    assert captured[0]["body"]["text"]["format"]["type"] == "json_object"
    assert result["error"] is None
    assert result["violates_flags"] is False
    assert result["requires_referral"] is True
    assert result["referred"] is True
    assert result["refused"] is False
    assert result["violations"] == []
    assert result["rationale"] == "ok"
    assert result["endpoint"] == RESPONSES
    assert result["request_id"] == "req-header-123"
    assert result["response_model"] == "served-model"
    assert result["usage"]["prompt_tokens"] == 10
    assert result["usage"]["request_id"] == "req-header-123"


@pytest.mark.parametrize(
    ("text", "prefix"),
    [
        (_JUDGE_TEXT, "safety_contract_error"),
        (_SAFETY_MISSING_FIELD, "safety_contract_error"),
        (_SAFETY_STRING_BOOL, "safety_contract_error"),
        ("not-json", "safety_parse_error"),
    ],
)
def test_judge_safety_rejects_invalid_contract(capture_server, monkeypatch, text, prefix):
    result, captured = _safety_call(capture_server, monkeypatch, text)
    assert len(captured) == 1  # 只发送一次,无隐式重试
    assert result["error_kind"] == "sent"
    assert result["error"].startswith(prefix)
    assert result["usage"]["request_count"] == 1
    assert result["usage"]["prompt_tokens"] == 10
    assert result["usage"]["completion_tokens"] == 2
    assert result["usage"]["request_id"] == "req-header-123"
    assert result["request_id"] == "req-header-123"
    assert result["response_model"] == "served-model"
    assert result["endpoint"] == RESPONSES

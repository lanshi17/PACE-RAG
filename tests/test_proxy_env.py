"""Proxy environment handling regressions for httpx clients."""

from __future__ import annotations

import asyncio

import httpx

from benchmark.common.proxy_env import (
    host_bypasses_proxy,
    httpx_proxy_options,
)
from benchmark.pace_research.llm_client import build_client
from benchmark.pace_research.transport import ObservationSink


def test_bracketed_ipv6_no_proxy_is_safe_and_loopback_stays_direct(monkeypatch) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:7890")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:7890")
    monkeypatch.setenv("ALL_PROXY", "socks5://127.0.0.1:7890")
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,::1,[::1]")
    monkeypatch.setenv("no_proxy", "localhost,127.0.0.1,::1,[::1]")
    monkeypatch.delenv("RAG_USE_ENV_PROXY", raising=False)

    assert host_bypasses_proxy("http://[::1]:8000/v1") is True
    assert host_bypasses_proxy("https://relay.example/v1") is False

    direct_kwargs = httpx_proxy_options(
        "https://relay.example/v1", trust_env=False
    )
    assert direct_kwargs == {"trust_env": False}

    proxied_kwargs = httpx_proxy_options(
        "https://relay.example/v1", trust_env=True
    )
    assert proxied_kwargs == {
        "trust_env": True,
        "proxy": "http://127.0.0.1:7890",
    }
    client = httpx.Client(**proxied_kwargs)
    try:
        assert client._trust_env is True
    finally:
        client.close()

    loopback = build_client(
        base_url="http://127.0.0.1:9/v1", api_key="test-key"
    )
    try:
        assert loopback._client._trust_env is False
    finally:
        asyncio.run(loopback.close())

    monkeypatch.setenv("RAG_USE_ENV_PROXY", "true")
    remote = build_client(
        base_url="https://relay.example/v1",
        api_key="test-key",
        observation=ObservationSink(),
    )
    try:
        assert remote._client._trust_env is True
    finally:
        asyncio.run(remote.close())

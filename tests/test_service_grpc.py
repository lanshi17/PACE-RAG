"""PACE gRPC transport tests: Search/Verify/Read, fail-closed and status mapping."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import grpc
import pytest
from google.protobuf import json_format, struct_pb2
from google.rpc import error_details_pb2, status_pb2
from grpc_health.v1 import health_pb2, health_pb2_grpc
from grpc_reflection.v1alpha import reflection_pb2, reflection_pb2_grpc

from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.retrieval import OverlapBridge, VectorIndex
from prenatal_rag.service.grpc_server import (
    SERVICE_NAME,
    PaceGrpcConfig,
    PaceGrpcServer,
    start_grpc_server,
)
from prenatal_rag.service.http import PaceKbHttpService
from upc.pace.v1 import pace_kb_pb2, pace_kb_pb2_grpc

_QUESTION = "What is the CRL range for NT screening?"


def _store(tmp_path: Path) -> EvidenceStore:
    store = EvidenceStore(tmp_path / "store")
    store.ingest_document(
        "Guide-A",
        "## Page 1\n\nNuchal translucency should be measured in a midsagittal plane.\n\n"
        "For standardized NT screening the crown-rump length should be 45-84 mm.\n",
        family_id="Guide-A",
        page1_doi="10.0000/guide-a",
    )
    return store


def _service(tmp_path: Path, *, resources: bool = True) -> PaceKbHttpService:
    store = _store(tmp_path)
    kwargs: dict[str, Any] = {
        "store": store,
        "source_roles": lambda _source: frozenset({EvidenceRole.GUIDELINE}),
    }
    if resources:
        chunks = tuple(store.iter_chunks())
        keys = tuple(f"projection-{chunk.anchor_id:06d}" for chunk in chunks)
        kwargs.update(
            bridge=OverlapBridge(
                {key: chunk.anchor_id for key, chunk in zip(keys, chunks, strict=True)}
            ).bind(store),
            vectors=VectorIndex(keys, [[1.0, 0.0] for _ in chunks]),
            embed_query=lambda _query: [1.0, 0.0],
            count_tokens=lambda text: len(text.split()),
        )
    return PaceKbHttpService(**kwargs)


@asynccontextmanager
async def _running(tmp_path: Path, *, resources: bool = True) -> AsyncIterator[tuple[str, PaceGrpcServer]]:
    server = await start_grpc_server(_service(tmp_path, resources=resources), port=0)
    try:
        yield f"127.0.0.1:{server.port}", server
    finally:
        await server.stop(0)


def _error_info(error: grpc.aio.AioRpcError) -> error_details_pb2.ErrorInfo:
    metadata = dict(error.trailing_metadata() or ())
    raw = metadata.get("grpc-status-details-bin")
    assert raw, "missing grpc-status-details-bin trailer"
    status = status_pb2.Status()
    status.ParseFromString(raw)
    assert len(status.details) == 1
    info = error_details_pb2.ErrorInfo()
    assert status.details[0].type_url.endswith("google.rpc.ErrorInfo")
    info.ParseFromString(status.details[0].value)
    return info


def _struct(value: struct_pb2.Struct) -> dict[str, Any]:
    return json_format.MessageToDict(value)


async def _search(stub: pace_kb_pb2_grpc.PaceKbServiceStub, **kwargs: Any) -> pace_kb_pb2.SearchResponse:
    return await stub.Search(pace_kb_pb2.SearchRequest(question=_QUESTION, **kwargs))


def test_grpc_search_roundtrip_and_health(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with _running(tmp_path) as (target, _server):
            async with grpc.aio.insecure_channel(target) as channel:
                stub = pace_kb_pb2_grpc.PaceKbServiceStub(channel)
                health = health_pb2_grpc.HealthStub(channel)
                response = await health.Check(
                    health_pb2.HealthCheckRequest(service=SERVICE_NAME)
                )
                assert response.status == health_pb2.HealthCheckResponse.SERVING

                result = await _search(stub, k=2, token_budget=2048)
                assert result.schema_version == "pace-kb-v2"
                assert result.question == _QUESTION
                assert result.fingerprint
                assert result.evidence_block
                assert list(result.coverage.facets) == [_QUESTION]
                assert result.items
                item = result.items[0]
                assert item.index == 1
                assert item.anchor_id.isdigit()
                assert item.source_id == "Guide-A"
                assert item.roles == ["guideline"]
                assert item.text
                assert item.text_sha256
                assert item.line.startswith("[E")
                assert item.direct_support is True
                assert "required_roles" in _struct(result.budget)
                trace_stages = [_struct(step.fields).get("stage") for step in result.trace]
                assert "query_recall" in trace_stages
                assert "facet_evidence_attribution" in trace_stages

    asyncio.run(scenario())


def test_grpc_search_missing_channel_is_failed_precondition(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with _running(tmp_path) as (target, _server):
            async with grpc.aio.insecure_channel(target) as channel:
                stub = pace_kb_pb2_grpc.PaceKbServiceStub(channel)
                with pytest.raises(grpc.aio.AioRpcError) as caught:
                    await _search(stub, channels=["vector"])
                assert caught.value.code() == grpc.StatusCode.FAILED_PRECONDITION
                info = _error_info(caught.value)
                assert info.reason == "PACE_RETRIEVAL_UNCONFIGURED"
                assert info.domain == "upc"

    asyncio.run(scenario())


def test_grpc_search_missing_retrieval_resources_is_failed_precondition(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        async with _running(tmp_path, resources=False) as (target, _server):
            async with grpc.aio.insecure_channel(target) as channel:
                stub = pace_kb_pb2_grpc.PaceKbServiceStub(channel)
                with pytest.raises(grpc.aio.AioRpcError) as caught:
                    await _search(stub)
                assert caught.value.code() == grpc.StatusCode.FAILED_PRECONDITION
                info = _error_info(caught.value)
                assert info.reason == "PACE_RETRIEVAL_UNCONFIGURED"
                assert "vector_index" in info.metadata["missing_channels"]

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "kwargs",
    [
        {"question": "   "},
        {"question": _QUESTION, "optimization_profile": "unknown"},
        {"question": _QUESTION, "channels": ["nope"]},
        {"question": _QUESTION, "patient": {"question": "duplicate"}},
    ],
)
def test_grpc_search_invalid_arguments(tmp_path: Path, kwargs: dict[str, Any]) -> None:
    async def scenario() -> None:
        async with _running(tmp_path) as (target, _server):
            async with grpc.aio.insecure_channel(target) as channel:
                stub = pace_kb_pb2_grpc.PaceKbServiceStub(channel)
                request = pace_kb_pb2.SearchRequest(**kwargs)
                with pytest.raises(grpc.aio.AioRpcError) as caught:
                    await stub.Search(request)
                assert caught.value.code() == grpc.StatusCode.INVALID_ARGUMENT
                info = _error_info(caught.value)
                assert info.reason == "PACE_INVALID_ARGUMENT"

    asyncio.run(scenario())


def test_grpc_search_forwards_conditions_and_comparison(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with _running(tmp_path) as (target, _server):
            async with grpc.aio.insecure_channel(target) as channel:
                stub = pace_kb_pb2_grpc.PaceKbServiceStub(channel)
                request = pace_kb_pb2.SearchRequest(
                    question=_QUESTION,
                    queries=["CRL range NT"],
                    k=1,
                    token_budget=2048,
                    conditions=pace_kb_pb2.Conditions(
                        gestational_age="77:97",
                        population=["singleton"],
                        technique=["ultrasound"],
                    ),
                    comparison_intent=True,
                    comparison=pace_kb_pb2.ComparisonRequirement(
                        groups={"arm": pace_kb_pb2.SideGroup(sides=["a", "b"])},
                        relations_verified=True,
                        basis="same population",
                    ),
                )
                result = await stub.Search(request)
                assert result.items
                assert list(result.coverage.facets) == [_QUESTION, "CRL range NT"]

    asyncio.run(scenario())


def test_grpc_verify_roundtrip_and_fail_closed_default(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with _running(tmp_path) as (target, _server):
            async with grpc.aio.insecure_channel(target) as channel:
                stub = pace_kb_pb2_grpc.PaceKbServiceStub(channel)
                search = await _search(stub, k=1, token_budget=2048)
                item = search.items[0]
                answer = f"The validated range is 45-84 mm [E{item.index}]."

                verified = await stub.Verify(
                    pace_kb_pb2.VerifyRequest(
                        answer=answer,
                        items=[item],
                        safety_required=False,
                    )
                )
                assert verified.publishable is True
                assert verified.semantic_support == "unverified"
                assert verified.citations.status == "mapped"
                assert list(verified.citations.mapped_indices) == [item.index]
                assert _struct(verified.claim_binding)["safe_to_publish"] is True
                assert _struct(verified.safety)["status"] == "safety_skipped"
                assert _struct(verified.version)["status"]

                default = await stub.Verify(
                    pace_kb_pb2.VerifyRequest(answer=answer, items=[item])
                )
                assert default.publishable is False
                assert _struct(default.safety)["status"] == "safety_pending"

    asyncio.run(scenario())


def test_grpc_verify_invalid_argument(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with _running(tmp_path) as (target, _server):
            async with grpc.aio.insecure_channel(target) as channel:
                stub = pace_kb_pb2_grpc.PaceKbServiceStub(channel)
                with pytest.raises(grpc.aio.AioRpcError) as caught:
                    await stub.Verify(pace_kb_pb2.VerifyRequest(answer=""))
                assert caught.value.code() == grpc.StatusCode.INVALID_ARGUMENT
                assert _error_info(caught.value).reason == "PACE_INVALID_ARGUMENT"

    asyncio.run(scenario())


def test_grpc_read_roundtrip_and_not_found(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with _running(tmp_path) as (target, _server):
            async with grpc.aio.insecure_channel(target) as channel:
                stub = pace_kb_pb2_grpc.PaceKbServiceStub(channel)
                search = await _search(stub, k=1, token_budget=2048)
                anchor_id = int(search.items[0].anchor_id)
                read = await stub.Read(pace_kb_pb2.ReadRequest(anchor_id=anchor_id))
                assert read.anchor_id == anchor_id
                assert read.source_id == "Guide-A"
                assert "Nuchal translucency" in read.text
                assert read.text_sha256

                with pytest.raises(grpc.aio.AioRpcError) as caught:
                    await stub.Read(pace_kb_pb2.ReadRequest(anchor_id=987654321))
                assert caught.value.code() == grpc.StatusCode.NOT_FOUND
                assert _error_info(caught.value).reason == "PACE_ANCHOR_NOT_FOUND"

    asyncio.run(scenario())


def test_grpc_reflection_lists_pace_service(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with _running(tmp_path) as (target, _server):
            async with grpc.aio.insecure_channel(target) as channel:
                stub = reflection_pb2_grpc.ServerReflectionStub(channel)
                call = stub.ServerReflectionInfo(
                    iter([reflection_pb2.ServerReflectionRequest(list_services="")])
                )
                response = await call.read()
                services = {
                    service.name for service in response.list_services_response.service
                }
                assert SERVICE_NAME in services
                call.cancel()

    asyncio.run(scenario())


def test_grpc_config_from_env_reads_overrides() -> None:
    config = PaceGrpcConfig.from_env(
        {
            "PACE_GRPC_HOST": "0.0.0.0",
            "PACE_GRPC_PORT": "9001",
            "PACE_GRPC_MAX_MESSAGE_BYTES": "2048",
            "PACE_GRPC_REFLECTION_ENABLED": "off",
            "PACE_GRPC_TLS_ENABLED": "yes",
            "PACE_GRPC_TLS_CERT": "/tmp/cert.pem",
            "PACE_GRPC_TLS_KEY": "/tmp/key.pem",
            "PACE_GRPC_TLS_CLIENT_CA": "/tmp/ca.pem",
        }
    )
    assert config.host == "0.0.0.0"
    assert config.port == 9001
    assert config.max_message_bytes == 2048
    assert config.reflection_enabled is False
    assert config.tls_enabled is True
    assert config.tls_cert_path == "/tmp/cert.pem"
    assert config.tls_key_path == "/tmp/key.pem"
    assert config.tls_client_ca_path == "/tmp/ca.pem"
    assert PaceGrpcConfig.from_env({}).host == "127.0.0.1"
    assert PaceGrpcConfig.from_env({}).port == 8101

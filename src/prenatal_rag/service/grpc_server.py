"""gRPC transport adapter for the PACE knowledge-base service.

The core service contract in :mod:`prenatal_rag.service` is deliberately
transport-neutral.  This module only converts gRPC messages to the same payload
shapes consumed by :class:`prenatal_rag.service.http.PaceKbHttpService` and maps
fail-closed service failures to stable gRPC status codes.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

import grpc
from google.protobuf import any_pb2, json_format, struct_pb2
from google.rpc import error_details_pb2, status_pb2
from grpc_health.v1 import health, health_pb2, health_pb2_grpc
from grpc_reflection.v1alpha import reflection

from prenatal_rag.service.http import PaceKbHttpService
from prenatal_rag.service.search import RetrievalConfigurationError
from upc.pace.v1 import pace_kb_pb2, pace_kb_pb2_grpc

__all__ = [
    "DEFAULT_GRPC_MAX_MESSAGE_BYTES",
    "PaceGrpcConfig",
    "PaceGrpcServer",
    "PaceKbGrpcService",
    "start_grpc_server",
]

logger = logging.getLogger(__name__)

SERVICE_NAME = pace_kb_pb2.DESCRIPTOR.services_by_name["PaceKbService"].full_name
DEFAULT_GRPC_MAX_MESSAGE_BYTES = 32 * 1024 * 1024

_SEARCH_CHANNEL_ERRORS = (
    "channels must not be empty",
    "production retrieval requires BM25 + vector channels",
)


def _normalize_numbers(value: Any) -> Any:
    """Struct numbers are doubles; restore integral counts for Python callers."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {key: _normalize_numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalize_numbers(item) for item in value]
    return value


def _struct_to_dict(value: struct_pb2.Struct) -> dict[str, Any]:
    return _normalize_numbers(json_format.MessageToDict(value))


def _dict_to_struct(value: Mapping[str, Any]) -> struct_pb2.Struct:
    message = struct_pb2.Struct()
    json_format.ParseDict(dict(value), message)
    return message


async def _abort(
    context: grpc.aio.ServicerContext,
    code: grpc.StatusCode,
    reason: str,
    message: str,
    *,
    metadata: Mapping[str, str] | None = None,
) -> NoReturn:
    # ``abort`` overwrites the status message, so build details with the same
    # message we are about to abort with.
    info = error_details_pb2.ErrorInfo(
        reason=reason,
        domain="upc",
        metadata={str(key): str(value) for key, value in (metadata or {}).items()},
    )
    packed = any_pb2.Any()
    packed.Pack(info)
    status = status_pb2.Status(
        code=code.value[0],
        message=message,
        details=[packed],
    )
    context.set_trailing_metadata(
        (("grpc-status-details-bin", status.SerializeToString()),)
    )
    await context.abort(code, message)


def _optional_value(message: Any, field: str) -> Any:
    return getattr(message, field) if message.HasField(field) else None


def _conditions_payload(request: pace_kb_pb2.SearchRequest) -> dict[str, Any]:
    if not request.HasField("conditions"):
        return {}
    conditions: dict[str, Any] = {}
    if request.conditions.HasField("gestational_age"):
        conditions["gestational_age"] = request.conditions.gestational_age
    if request.conditions.population:
        conditions["population"] = list(request.conditions.population)
    if request.conditions.technique:
        conditions["technique"] = list(request.conditions.technique)
    return conditions


def _search_payload(request: pace_kb_pb2.SearchRequest) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "question": request.question,
        "queries": list(request.queries),
    }
    conditions = _conditions_payload(request)
    if request.HasField("conditions"):
        payload["conditions"] = conditions
    if request.k:
        payload["k"] = int(request.k)
    if request.token_budget:
        payload["token_budget"] = int(request.token_budget)
    if request.candidate_limit:
        payload["candidate_limit"] = int(request.candidate_limit)
    if request.channels:
        payload["channels"] = list(request.channels)
    if request.HasField("as_of_year"):
        payload["as_of_year"] = int(request.as_of_year)
    if request.required_roles:
        payload["required_roles"] = list(request.required_roles)
    if request.comparison_intent:
        payload["comparison_intent"] = True
    if request.HasField("comparison"):
        payload["comparison"] = {
            "groups": {
                str(group): list(side.sides)
                for group, side in request.comparison.groups.items()
            },
            "relations_verified": bool(request.comparison.relations_verified),
            "basis": request.comparison.basis,
        }
    if request.HasField("fragment_threshold_tokens"):
        payload["fragment_threshold_tokens"] = int(request.fragment_threshold_tokens)
    if request.fragment_max_tokens:
        payload["fragment_max_tokens"] = int(request.fragment_max_tokens)
    if request.optimization_profile:
        payload["optimization_profile"] = request.optimization_profile
    if request.HasField("patient"):
        patient = _struct_to_dict(request.patient)
        overlap = sorted(set(patient) & set(payload))
        if overlap:
            raise ValueError(
                f"patient fields must not overlap search request fields: {overlap}"
            )
        payload.update(patient)
    return payload


def _item_payload(item: pace_kb_pb2.EvidenceItem) -> dict[str, Any]:
    return {
        "index": int(item.index),
        "anchor_id": item.anchor_id,
        "source_id": item.source_id,
        "bucket": item.bucket,
        "role_status": item.role_status,
        "applicability": item.applicability,
        "roles": list(item.roles),
        "version_status": item.version_status,
        "version_basis": item.version_basis,
        "comparison_group": _optional_value(item, "comparison_group"),
        "comparison_side": _optional_value(item, "comparison_side"),
        "supersedes": (
            _struct_to_dict(item.supersedes)
            if item.HasField("supersedes")
            else None
        ),
        "clause_id": _optional_value(item, "clause_id"),
        "selection_step": int(item.selection_step),
        "direct_support": bool(item.direct_support),
        "text": item.text,
        "text_sha256": item.text_sha256,
        "line": item.line,
        "line_tokens": int(item.line_tokens),
        "fragment_id": _optional_value(item, "fragment_id"),
        "fragment_char_start": _optional_value(item, "fragment_char_start"),
        "fragment_char_end": _optional_value(item, "fragment_char_end"),
        "evidence_level": _optional_value(item, "evidence_level"),
    }


def _item_proto(payload: Mapping[str, Any]) -> pace_kb_pb2.EvidenceItem:
    message = pace_kb_pb2.EvidenceItem(
        index=int(payload.get("index") or 0),
        anchor_id=str(payload.get("anchor_id") or ""),
        source_id=str(payload.get("source_id") or ""),
        bucket=str(payload.get("bucket") or ""),
        role_status=str(payload.get("role_status") or ""),
        applicability=str(payload.get("applicability") or ""),
        roles=[str(role) for role in payload.get("roles") or ()],
        version_status=str(payload.get("version_status") or ""),
        version_basis=str(payload.get("version_basis") or ""),
        selection_step=int(payload.get("selection_step") or 0),
        direct_support=bool(payload.get("direct_support")),
        text=str(payload.get("text") or ""),
        text_sha256=str(payload.get("text_sha256") or ""),
        line=str(payload.get("line") or ""),
        line_tokens=int(payload.get("line_tokens") or 0),
    )
    for field in (
        "comparison_group",
        "comparison_side",
        "clause_id",
        "fragment_id",
        "fragment_char_start",
        "fragment_char_end",
        "evidence_level",
    ):
        value = payload.get(field)
        if value is not None:
            setattr(message, field, value)
    supersedes = payload.get("supersedes")
    if isinstance(supersedes, Mapping):
        message.supersedes.CopyFrom(_dict_to_struct(supersedes))
    return message


def _verify_payload(request: pace_kb_pb2.VerifyRequest) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "answer": request.answer,
        "items": [_item_payload(item) for item in request.items],
    }
    if request.HasField("as_of_year"):
        payload["as_of_year"] = int(request.as_of_year)
    if request.HasField("safety_verdict"):
        payload["safety_verdict"] = _struct_to_dict(request.safety_verdict)
    if request.HasField("safety_required"):
        payload["safety_required"] = bool(request.safety_required)
    return payload


def _search_response(result: Mapping[str, Any]) -> pace_kb_pb2.SearchResponse:
    coverage = result.get("coverage") or {}
    message = pace_kb_pb2.SearchResponse(
        schema_version=str(result.get("schema_version") or ""),
        question=str(result.get("question") or ""),
        items=[_item_proto(item) for item in result.get("items") or ()],
        coverage=pace_kb_pb2.Coverage(
            facets=[str(item) for item in coverage.get("facets") or ()],
            uncovered_facets=[
                str(item) for item in coverage.get("uncovered_facets") or ()
            ],
            missing_roles=[str(item) for item in coverage.get("missing_roles") or ()],
            incomplete_reasons=[
                str(item) for item in coverage.get("incomplete_reasons") or ()
            ],
            comparison_missing=[
                str(item) for item in coverage.get("comparison_missing") or ()
            ],
        ),
        trace=[
            pace_kb_pb2.TraceStep(fields=_dict_to_struct(step))
            for step in result.get("trace") or ()
        ],
        fingerprint=str(result.get("fingerprint") or ""),
        evidence_block=str(result.get("evidence_block") or ""),
    )
    message.budget.CopyFrom(_dict_to_struct(result.get("budget") or {}))
    return message


def _citation_report(
    payload: Mapping[str, Any],
) -> pace_kb_pb2.CitationReport:
    report = pace_kb_pb2.CitationReport(
        status=str(payload.get("status") or ""),
        cited_indices=[int(item) for item in payload.get("cited_indices") or ()],
        invalid_indices=[int(item) for item in payload.get("invalid_indices") or ()],
        mapped_indices=[int(item) for item in payload.get("mapped_indices") or ()],
        unmapped_indices=[int(item) for item in payload.get("unmapped_indices") or ()],
        mapping_errors=[str(item) for item in payload.get("mapping_errors") or ()],
        semantic_support=str(payload.get("semantic_support") or ""),
    )
    return report


def _verify_response(result: Mapping[str, Any]) -> pace_kb_pb2.VerifyResponse:
    response = pace_kb_pb2.VerifyResponse(
        citations=_citation_report(result.get("citations") or {}),
        publishable=bool(result.get("publishable")),
        semantic_support=str(result.get("semantic_support") or "unverified"),
    )
    response.version.CopyFrom(_dict_to_struct(result.get("version") or {}))
    response.safety.CopyFrom(_dict_to_struct(result.get("safety") or {}))
    response.claim_binding.CopyFrom(
        _dict_to_struct(result.get("claim_binding") or {})
    )
    return response


def _read_response(result: Mapping[str, Any]) -> pace_kb_pb2.ReadResponse:
    return pace_kb_pb2.ReadResponse(
        anchor_id=int(result.get("anchor_id") or 0),
        source_id=str(result.get("source_id") or ""),
        page_start=int(result.get("page_start") or 0),
        page_end=int(result.get("page_end") or 0),
        char_start=int(result.get("char_start") or 0),
        char_end=int(result.get("char_end") or 0),
        text_sha256=str(result.get("text_sha256") or ""),
        text=str(result.get("text") or ""),
    )


class PaceKbGrpcService(pace_kb_pb2_grpc.PaceKbServiceServicer):
    """Thin gRPC facade over :class:`PaceKbHttpService` payload handlers."""

    def __init__(self, service: PaceKbHttpService) -> None:
        self._service = service

    async def Search(  # noqa: N802 - generated servicer method name
        self,
        request: pace_kb_pb2.SearchRequest,
        context: grpc.aio.ServicerContext,
    ) -> pace_kb_pb2.SearchResponse:
        try:
            payload = _search_payload(request)
            result = await asyncio.to_thread(self._service.handle_search, payload)
            return _search_response(result)
        except RetrievalConfigurationError as exc:
            await _abort(
                context,
                grpc.StatusCode.FAILED_PRECONDITION,
                "PACE_RETRIEVAL_UNCONFIGURED",
                str(exc),
                metadata={"missing_channels": ",".join(exc.missing_channels)},
            )
        except (ValueError, TypeError, json_format.ParseError) as exc:
            if isinstance(exc, ValueError) and any(
                marker in str(exc) for marker in _SEARCH_CHANNEL_ERRORS
            ):
                await _abort(
                    context,
                    grpc.StatusCode.FAILED_PRECONDITION,
                    "PACE_RETRIEVAL_UNCONFIGURED",
                    str(exc),
                )
            await _abort(
                context,
                grpc.StatusCode.INVALID_ARGUMENT,
                "PACE_INVALID_ARGUMENT",
                str(exc),
            )
        except Exception as exc:  # noqa: BLE001 - transport boundary
            logger.exception("PACE gRPC Search failed")
            await _abort(
                context,
                grpc.StatusCode.INTERNAL,
                "PACE_INTERNAL",
                f"{type(exc).__name__}: {exc}",
            )

    async def Verify(  # noqa: N802 - generated servicer method name
        self,
        request: pace_kb_pb2.VerifyRequest,
        context: grpc.aio.ServicerContext,
    ) -> pace_kb_pb2.VerifyResponse:
        try:
            payload = _verify_payload(request)
            result = await asyncio.to_thread(self._service.handle_verify, payload)
            return _verify_response(result)
        except (ValueError, TypeError, KeyError, json_format.ParseError) as exc:
            await _abort(
                context,
                grpc.StatusCode.INVALID_ARGUMENT,
                "PACE_INVALID_ARGUMENT",
                str(exc),
            )
        except Exception as exc:  # noqa: BLE001 - transport boundary
            logger.exception("PACE gRPC Verify failed")
            await _abort(
                context,
                grpc.StatusCode.INTERNAL,
                "PACE_INTERNAL",
                f"{type(exc).__name__}: {exc}",
            )

    async def Read(  # noqa: N802 - generated servicer method name
        self,
        request: pace_kb_pb2.ReadRequest,
        context: grpc.aio.ServicerContext,
    ) -> pace_kb_pb2.ReadResponse:
        anchor_id = int(request.anchor_id)
        try:
            result = await asyncio.to_thread(self._service.handle_read, anchor_id)
            return _read_response(result)
        except KeyError as exc:
            await _abort(
                context,
                grpc.StatusCode.NOT_FOUND,
                "PACE_ANCHOR_NOT_FOUND",
                str(exc),
            )
        except (ValueError, TypeError) as exc:
            await _abort(
                context,
                grpc.StatusCode.INVALID_ARGUMENT,
                "PACE_INVALID_ARGUMENT",
                str(exc),
            )
        except Exception as exc:  # noqa: BLE001 - transport boundary
            logger.exception("PACE gRPC Read failed")
            await _abort(
                context,
                grpc.StatusCode.INTERNAL,
                "PACE_INTERNAL",
                f"{type(exc).__name__}: {exc}",
            )


@dataclass(frozen=True)
class PaceGrpcConfig:
    """Environment-driven gRPC server configuration."""

    host: str = "127.0.0.1"
    port: int = 8101
    max_message_bytes: int = DEFAULT_GRPC_MAX_MESSAGE_BYTES
    reflection_enabled: bool = True
    tls_enabled: bool = False
    tls_cert_path: str | None = None
    tls_key_path: str | None = None
    tls_client_ca_path: str | None = None

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> PaceGrpcConfig:
        env = os.environ if environ is None else environ
        return cls(
            host=env.get("PACE_GRPC_HOST", "127.0.0.1"),
            port=int(env.get("PACE_GRPC_PORT", "8101")),
            max_message_bytes=int(
                env.get(
                    "PACE_GRPC_MAX_MESSAGE_BYTES",
                    str(DEFAULT_GRPC_MAX_MESSAGE_BYTES),
                )
            ),
            reflection_enabled=env.get("PACE_GRPC_REFLECTION_ENABLED", "1")
            .strip()
            .lower()
            not in {"0", "false", "no", "off"},
            tls_enabled=env.get("PACE_GRPC_TLS_ENABLED", "0")
            .strip()
            .lower()
            in {"1", "true", "yes", "on"},
            tls_cert_path=env.get("PACE_GRPC_TLS_CERT") or None,
            tls_key_path=env.get("PACE_GRPC_TLS_KEY") or None,
            tls_client_ca_path=env.get("PACE_GRPC_TLS_CLIENT_CA") or None,
        )


@dataclass
class PaceGrpcServer:
    server: grpc.aio.Server
    port: int
    health: Any

    async def stop(self, grace: float = 0.5) -> None:
        await self.health.enter_graceful_shutdown()
        await self.server.stop(grace)


def _server_credentials(config: PaceGrpcConfig) -> grpc.ServerCredentials:
    if not config.tls_cert_path or not config.tls_key_path:
        raise ValueError("PACE_GRPC_TLS_CERT and PACE_GRPC_TLS_KEY are required when TLS is enabled")
    root_certificates = (
        Path(config.tls_client_ca_path).read_bytes()
        if config.tls_client_ca_path
        else None
    )
    return grpc.ssl_server_credentials(
        [
            (
                Path(config.tls_cert_path).read_bytes(),
                Path(config.tls_key_path).read_bytes(),
            )
        ],
        root_certificates,
        root_certificates is not None,
    )


async def start_grpc_server(
    service: PaceKbHttpService,
    config: PaceGrpcConfig | None = None,
    *,
    host: str | None = None,
    port: int | None = None,
) -> PaceGrpcServer:
    """Start a grpc.aio server; caller owns shutdown via :meth:`PaceGrpcServer.stop`."""
    cfg = config or PaceGrpcConfig()
    bind_host = host if host is not None else cfg.host
    bind_port = port if port is not None else cfg.port
    server = grpc.aio.server(
        options=(
            ("grpc.max_receive_message_length", cfg.max_message_bytes),
            ("grpc.max_send_message_length", cfg.max_message_bytes),
        )
    )
    pace_kb_pb2_grpc.add_PaceKbServiceServicer_to_server(
        PaceKbGrpcService(service), server
    )
    health_servicer = health.aio.HealthServicer()
    health_pb2_grpc.add_HealthServicer_to_server(health_servicer, server)
    bind = f"{bind_host}:{bind_port}"
    if cfg.tls_enabled:
        actual_port = server.add_secure_port(bind, _server_credentials(cfg))
    else:
        actual_port = server.add_insecure_port(bind)
    if cfg.reflection_enabled:
        reflection.enable_server_reflection(
            (
                SERVICE_NAME,
                health_pb2.DESCRIPTOR.services_by_name["Health"].full_name,
                reflection.SERVICE_NAME,
            ),
            server,
        )
    await health_servicer.set("", health_pb2.HealthCheckResponse.SERVING)
    await health_servicer.set(SERVICE_NAME, health_pb2.HealthCheckResponse.SERVING)
    await server.start()
    return PaceGrpcServer(server=server, port=actual_port, health=health_servicer)

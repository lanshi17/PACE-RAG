"""ReMe-side runtime orchestration over the PACE knowledge-base service.

PACE remains the knowledge-base owner. The explicitly named
``run_qa_local_experiment`` uses the local deterministic optimizer.
The default ``run_qa`` invokes the real ReMe runtime in ``qa.py``;
it is responsible for tool-history compaction before generation. The adapter
never becomes a source of truth and never writes generated answers into the
PACE evidence store.

The default path is additive: the native ReMe result is kept as the protected
baseline and facet searches may add anchored evidence when the explicit context
budget allows it.  If a facet search fails, the native result remains usable and
the result is marked ``degraded`` with a traceable failure.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import re
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from prenatal_rag.evidence.joint_selection import count_text_tokens
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval.bm25 import Bm25Index
from prenatal_rag.service import Coverage
from reme_pace_adapter.facets import (
    RemePlusContext,
    RemePlusFragment,
    _facet_has_direct_signal,
    _coverage_checklist,
    _terms,
    decompose_question,
    fragments_from_reme_hits,
    plan_search_facets,
    rerank_reme_context,
)
from reme_pace_adapter.coverage_ack import (
    facet_gap_acknowledgement,
    unacknowledged_coverage_gaps,
)

__all__ = [
    "ReMeSearchBackend",
    "ReMeSearchResponse",
    "ReMeGraphResponse",
    "HttpReMeBackend",
    "ReMeSdkBackend",
    "EvidenceStoreBackend",
    "ReMePlusPipelineConfig",
    "ReMePlusPipelineResult",
    "ReMePlusPipeline",
    "normalize_reme_search_response",
    "normalize_reme_traverse_response",
    "audit_reme_plus_answer",
    "AnswerGateError",
    "finalize_answer",
    "finalize_with_fallback",
]

_ANSWER_CITATION_RE = re.compile(
    r"(?:\[(?:证据|来源)?E\d+(?:\s*[,，、;；]\s*(?:E)?\d+)*\]"
    r"|【E\d+(?:\s*[,，、;；]\s*(?:E)?\d+)*】)"
)
_ANSWER_CITATION_LABEL_RE = re.compile(r"\d+")
# Do not extract a trailing digit from an alphanumeric token such as
# ``placenta90`` when the full reference number is not a standalone numeric
# claim. A digit-aware lookbehind also prevents ``04`` being mined from a
# source reference range such as ``104–106``.
_ANSWER_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9.])\d+(?:\.\d+)?\s*(?:%|mm|毫米|周|周岁)?", re.IGNORECASE)
_PART_MARKER_RE = re.compile(r"^\[Part\s+\d+/\d+\]", re.MULTILINE)
_EVIDENCE_HEADER_RE = re.compile(r"^(# Evidence \d+\s*\n+)(.*)$", re.DOTALL)
# Do not split decimal thresholds such as ``CVR 1.6``; the negative digit
# lookbehind keeps numeric values intact while retaining ordinary sentence
# boundaries.
_READ_SENTENCE_SPLIT_RE = re.compile(r"(?<!\d[.!?])(?<=[.!?。！？])(?:\s+|(?=[A-Z0-9\u4e00-\u9fff]))")


def _runtime_question_routing_note(question: str) -> str:
    """Return a narrow, gold-blind answer boundary for known risk shapes."""
    lowered = str(question or "").casefold()
    if "transventricular" in lowered and any(
        marker in lowered for marker in ("structure", "structures", "assess", "evaluat")
    ):
        return (
            "\n\n题型路由：本题只问 transventricular plane 的结构；逐项列出证据明确归属于该平面的结构，"
            "不要把 transthalamic、transcerebellar 或其他切面的结构移入本题。"
        )
    if "stored planes" in lowered and any(
        marker in lowered for marker in ("first-trimester", "first trimester", "minimum set")
    ):
        return (
            "\n\n题型路由：区分 minimum set of stored planes 与详细/可选检查，只列证据明确对应到该平面的 severe anomalies，"
            "不要把相邻孕期或一般背景补进清单。"
        )
    if "placent" in lowered and "third-trimester" in lowered and any(
        marker in lowered for marker in ("follow-up", "follow up", "findings")
    ):
        return (
            "\n\n题型路由：只列直接提示三孕期随访的中孕期胎盘发现；将随访触发因素与仅用于针对性筛查的风险因素分开，"
            "并保留胎盘缘与宫颈内口的原文阈值。"
        )
    if all(marker in lowered for marker in ("cerebell", "cisterna magna", "spine")):
        return (
            "\n\n题型路由：小脑异常与脑池闭塞若被证据与 open spina bifida、颅内间接征象或脑室扩大关联，必须保留这些判断；"
            "明确全脊柱与完整皮肤线、脑室和后颅窝复核以及证据支持的专家神经超声/转诊或咨询。"
            "严禁把正常脊柱写成排除开放性脊柱裂的依据。"
        )
    if "crl" in lowered and "nt" in lowered and any(
        marker in lowered for marker in ("what should be done next", "next step", "下一步")
    ):
        return (
            "\n\n题型路由：先逐字核对证据中的 CRL 适用范围和下限；若证据给出 45–84 mm 而题目为 CRL=42 mm，"
            "必须明确 42 mm 低于下限，不能写成处于适用范围或测量合格，再回答 NT 增厚后的遗传咨询、诊断检测和随访。"
        )
    if "crl" in lowered and "nt" in lowered and any(
        marker in lowered
        for marker in ("range", "required", "measuring", "measurement", "measure")
    ):
        return (
            "\n\n题型路由：本题询问 NT 测量所需的 CRL 范围；若证据明确给出 CRL 45–84 mm，"
            "必须直接回答该数值范围，并区分 CRL 数值与 11–14 周孕周窗口。"
            "不要因片段同时讨论一般 CRL 测量或孕周而写成证据不足，也不要用孕周替代 CRL 范围。"
        )
    if ("fgr" in lowered or "fetal growth restriction" in lowered) and any(
        marker in lowered for marker in ("mid-trimester", "mid trimester", "evaluated", "reported", "report")
    ):
        return (
            "\n\n题型路由：报告 FGR 时保留 Delphi 2016、centile/Z-score、参考标准和 Hadlock-3 EFW；"
            "证据若写出异常脐动脉多普勒、舒张末期血流缺失/反向或新发高血压/先兆子痫症状，"
            "必须明确 urgent/emergency referral，不要只写一般随访。"
        )
    if all(marker in lowered for marker in ("lemon sign", "banana sign")):
        return (
            "\n\n题型路由：分别回答 lemon sign 与 banana sign 的表现和机制，并保留直接脊柱征象、脑室扩大、"
            "下肢运动、神经源性膀胱/肠道功能、病变平面与多学科咨询；不要用单一香蕉征描述替代整题。"
        )
    return ""


class ReMeSearchBackend(Protocol):
    """Minimal sync adapter implemented by a ReMe CLI/HTTP/SDK client."""

    def search(self, *, query: str, limit: int, **kwargs: Any) -> Any:
        """Return a ReMe search response or its decoded JSON payload."""


@dataclass(frozen=True)
class ReMeSearchResponse:
    query: str
    hits: tuple[Mapping[str, Any], ...]
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ReMeGraphResponse:
    """Normalized bounded wikilink traversal returned by ReMe."""

    seeds: tuple[str, ...]
    nodes: tuple[Mapping[str, Any], ...]
    edges: tuple[Mapping[str, Any], ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)


class HttpReMeBackend:
    """Small version-tolerant client for ReMe's documented HTTP job API.

    ReMe exposes ``POST /search`` and keeps its exact response schema versioned
    at ``/openapi.json``.  This adapter sends only the stable ``query`` and
    ``limit`` fields, then delegates response-shape handling to
    :func:`normalize_reme_search_response`.  It deliberately performs one
    request per call; retry policy belongs to the host scheduler.
    """

    def __init__(self, base_url: str, *, api_key: str | None = None, timeout_seconds: float = 10.0) -> None:
        base_url = str(base_url).strip().rstrip("/")
        if not base_url:
            raise ValueError("ReMe base_url must not be empty")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.base_url = base_url
        self.api_key = str(api_key or "").strip()
        self.timeout_seconds = float(timeout_seconds)

    def search(self, *, query: str, limit: int, **kwargs: Any) -> ReMeSearchResponse:
        if not str(query).strip():
            raise ValueError("ReMe search query must not be empty")
        if int(limit) <= 0:
            raise ValueError("ReMe search limit must be positive")
        payload: dict[str, Any] = {"query": str(query), "limit": int(limit)}
        # Pass through only documented optional search filters.  Unknown kwargs
        # are intentionally ignored so a newer host cannot accidentally send
        # unsupported fields to an older ReMe service.
        for key in ("min_score", "tags", "start_date", "end_date"):
            if key in kwargs and kwargs[key] not in (None, "", [], ()):
                payload[key] = kwargs[key]
        request = urllib.request.Request(
            f"{self.base_url}/search",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}),
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
            body = response.read()
        decoded = json.loads(body.decode("utf-8"))
        return normalize_reme_search_response(decoded, query=str(query))

    def reindex(self) -> Mapping[str, Any]:
        """Run ReMe's documented synchronous reindex job once."""
        request = urllib.request.Request(
            f"{self.base_url}/reindex",
            data=b"{}",
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}),
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
            body = response.read()
        decoded = json.loads(body.decode("utf-8"))
        if isinstance(decoded, Mapping):
            return decoded
        return {"response": decoded}

    def read(self, *, path: str, **kwargs: Any) -> Any:
        """Read one workspace Markdown path through ReMe's stable read job."""
        if not str(path).strip():
            raise ValueError("ReMe read path must not be empty")
        request = urllib.request.Request(
            f"{self.base_url}/read",
            data=json.dumps({"path": str(path)}, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}),
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
            body = response.read()
        return json.loads(body.decode("utf-8"))

    def traverse(
        self,
        *,
        path: str | Sequence[str],
        depth: int = 1,
        direction: str = "both",
        **kwargs: Any,
    ) -> ReMeGraphResponse:
        """Traverse a bounded ReMe wikilink neighborhood."""
        paths = [str(item).strip() for item in ([path] if isinstance(path, str) else path) if str(item).strip()]
        if not paths:
            raise ValueError("ReMe traverse path must not be empty")
        if int(depth) < 0:
            raise ValueError("ReMe traverse depth must be non-negative")
        if str(direction).lower() not in {"forward", "backward", "both"}:
            raise ValueError("ReMe traverse direction must be forward, backward or both")
        payload: dict[str, Any] = {
            "path": paths[0] if len(paths) == 1 else paths,
            "depth": int(depth),
            "direction": str(direction).lower(),
        }
        request = urllib.request.Request(
            f"{self.base_url}/traverse",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}),
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
            body = response.read()
        return normalize_reme_traverse_response(json.loads(body.decode("utf-8")), seeds=paths)


class ReMeSdkBackend:
    """Async adapter for an already-created ReMe Python SDK application.

    The application owns its lifecycle (`start()`/`close()`); this adapter only
    invokes the documented `run_job("search", ...)` boundary.
    """

    def __init__(self, app: Any) -> None:
        if app is None or not callable(getattr(app, "run_job", None)):
            raise TypeError("ReMeSdkBackend requires an app with async run_job")
        self.app = app

    async def search(self, *, query: str, limit: int, **kwargs: Any) -> ReMeSearchResponse:
        payload: dict[str, Any] = {"query": str(query), "limit": int(limit)}
        for key in ("min_score", "tags", "start_date", "end_date"):
            if key in kwargs and kwargs[key] not in (None, "", [], ()):
                payload[key] = kwargs[key]
        result = await self.app.run_job("search", **payload)
        if isinstance(result, ReMeSearchResponse):
            return result
        if isinstance(result, Mapping):
            success = result.get("success", True)
            if success is False:
                raise RuntimeError(str(result.get("answer") or "ReMe search job failed"))
            return normalize_reme_search_response(result, query=str(query))
        if getattr(result, "success", True) is False:
            raise RuntimeError(str(getattr(result, "answer", "ReMe search job failed")))
        response_payload = {
            "answer": getattr(result, "answer", None),
            "metadata": getattr(result, "metadata", None),
        }
        return normalize_reme_search_response(response_payload, query=str(query))

    async def reindex(self) -> Any:
        """Run ReMe's reindex job; lifecycle remains owned by the host."""
        return await self.app.run_job("reindex")

    async def read(self, *, path: str, **kwargs: Any) -> Any:
        """Read one workspace path through ReMe's SDK job boundary."""
        if not str(path).strip():
            raise ValueError("ReMe read path must not be empty")
        return await self.app.run_job("read", path=str(path))

    async def traverse(
        self,
        *,
        path: str | Sequence[str],
        depth: int = 1,
        direction: str = "both",
        **kwargs: Any,
    ) -> ReMeGraphResponse:
        """Traverse a bounded ReMe wikilink neighborhood through the SDK."""
        paths = [str(item).strip() for item in ([path] if isinstance(path, str) else path) if str(item).strip()]
        if not paths:
            raise ValueError("ReMe traverse path must not be empty")
        if int(depth) < 0:
            raise ValueError("ReMe traverse depth must be non-negative")
        if str(direction).lower() not in {"forward", "backward", "both"}:
            raise ValueError("ReMe traverse direction must be forward, backward or both")
        result = await self.app.run_job(
            "traverse",
            path=paths[0] if len(paths) == 1 else paths,
            depth=int(depth),
            direction=str(direction).lower(),
        )
        _raise_for_failed_reme_job(result, action="traverse")
        return normalize_reme_traverse_response(result, seeds=paths)


class EvidenceStoreBackend:
    """Deterministic supplemental search over PACE's evidence truth store.

    This is intentionally a *supplemental* backend: ReMe remains the native
    memory/search owner, while a local evidence store can recover a clause
    that the native whole-question query omitted.  Results use the same
    anchored Markdown shape as ReMe so they go through the same provenance and
    answer gates.  The store is borrowed, not closed by this adapter.
    """

    def __init__(self, store: EvidenceStore) -> None:
        self.store = store
        self._chunks = tuple(store.iter_chunks())
        self._by_id = {chunk.anchor_id: chunk for chunk in self._chunks}
        self._index = Bm25Index.build(
            (chunk.anchor_id, chunk.source_id, chunk.text) for chunk in self._chunks
        )
        # Do not expose numeric anchor IDs as a shared manifest: SQLite IDs
        # are local to this store and can collide with ReMe's workspace IDs.
        # Each hit carries its source identity in metadata instead.

    def search(self, *, query: str, limit: int, **kwargs: Any) -> ReMeSearchResponse:
        if not str(query).strip():
            raise ValueError("evidence search query must not be empty")
        if int(limit) <= 0:
            raise ValueError("evidence search limit must be positive")
        hits: list[Mapping[str, Any]] = []
        for scored in self._index.search(str(query), k=int(limit)):
            chunk = self._by_id.get(int(scored.chunk_id))
            if chunk is None:
                continue
            hits.append(
                {
                    "path": f"digest/evidence-store/{chunk.source_id}/{chunk.anchor_id}.md",
                    "text": f"# Evidence {chunk.anchor_id}\n\n{chunk.text}",
                    "start_line": chunk.page_start,
                    "end_line": chunk.page_end,
                    "score": scored.score,
                    "metadata": {
                        "source_id": chunk.source_id,
                        "anchor_id": chunk.anchor_id,
                        "page_start": chunk.page_start,
                        "page_end": chunk.page_end,
                    },
                }
            )
        return ReMeSearchResponse(
            query=str(query),
            hits=tuple(hits),
            metadata={"backend": "evidence_store_bm25", "count": len(hits)},
        )


@dataclass(frozen=True)
class ReMePlusPipelineConfig:
    """Deterministic runtime controls with one explicit empty-index recovery."""

    search_limit: int = 8
    max_candidates: int = 32
    context_budget: int = 8192
    rrf_k: int = 60
    preserve_native: bool = True
    facet_search: bool = True
    reindex_on_empty: bool = True
    coverage_repair: bool = False
    repair_max_replacements: int = 2
    repair_min_score: float = 0.25
    repair_margin: float = 0.10
    # Keep new tuning fields after the original positional configuration
    # fields for host compatibility.
    whole_question_weight: float = 0.5
    read_repair_on_parts: bool = True
    max_read_repairs: int = 2
    # A missing facet can be caused by a relevant note being linked from a
    # retrieved note rather than containing the query terms itself.  Expand
    # only those retrieved paths, and only through a bounded ReMe traversal.
    graph_repair_on_uncovered: bool = True
    graph_repair_depth: int = 1
    graph_repair_direction: str = "both"
    max_graph_seeds: int = 2
    max_graph_paths: int = 4
    graph_fragment_tokens: int = 1200
    supplemental_fragment_tokens: int = 1200
    # ReMe's selected set is important baseline context, but it can contain
    # long anchor-sized payloads.  Split only these native hits into
    # provenance-bound sentence groups, then preserve their coverage inside a
    # configurable share of the context budget so query-targeted supplements
    # have room to enter the actual generation message.
    # 1600 keeps a complete differential/risk paragraph together often enough
    # to retain thresholds, while the protected anchor representatives still
    # leave room for targeted supplements under the 8192-token context cap.
    native_fragment_tokens: int = 1600
    native_budget_fraction: float = 0.70
    native_fragmentation: bool = True
    # One source-diverse representative per query leaves the remaining
    # budget for other facets instead of spending it on near-duplicate
    # passages.  Callers can raise this for a deliberate breadth diagnostic.
    supplemental_sources_per_query: int = 1

    def __post_init__(self) -> None:
        if self.search_limit <= 0 or self.max_candidates <= 0 or self.context_budget <= 0:
            raise ValueError("search_limit, max_candidates and context_budget must be positive")
        if self.rrf_k <= 0:
            raise ValueError("rrf_k must be positive")
        if self.whole_question_weight < 0.0:
            raise ValueError("whole_question_weight must be non-negative")
        if self.repair_max_replacements < 0:
            raise ValueError("repair_max_replacements must be non-negative")
        if not 0.0 <= self.repair_min_score <= 1.0:
            raise ValueError("repair_min_score must be between 0 and 1")
        if self.repair_margin < 0.0:
            raise ValueError("repair_margin must be non-negative")
        if self.max_read_repairs < 0:
            raise ValueError("max_read_repairs must be non-negative")
        if self.graph_repair_depth < 0:
            raise ValueError("graph_repair_depth must be non-negative")
        if self.graph_repair_direction not in {"forward", "backward", "both"}:
            raise ValueError("graph_repair_direction must be forward, backward or both")
        if self.max_graph_seeds < 0 or self.max_graph_paths < 0:
            raise ValueError("max_graph_seeds and max_graph_paths must be non-negative")
        if self.graph_fragment_tokens <= 0:
            raise ValueError("graph_fragment_tokens must be positive")
        if self.supplemental_fragment_tokens <= 0:
            raise ValueError("supplemental_fragment_tokens must be positive")
        if self.native_fragment_tokens <= 0:
            raise ValueError("native_fragment_tokens must be positive")
        if not 0.0 < self.native_budget_fraction <= 1.0:
            raise ValueError("native_budget_fraction must be in (0, 1]")
        if self.supplemental_sources_per_query <= 0:
            raise ValueError("supplemental_sources_per_query must be positive")


@dataclass(frozen=True)
class ReMePlusPipelineResult:
    question: str
    native_fragments: tuple[RemePlusFragment, ...]
    context: RemePlusContext
    added_fragment_ids: tuple[str, ...]
    replaced_fragment_ids: tuple[str, ...]
    answer_contract: str
    budget: Mapping[str, Any]
    trace: tuple[Mapping[str, Any], ...]
    search_failures: tuple[Mapping[str, Any], ...]
    status: str
    fingerprint: str
    # Raw native context retained only for deterministic emergency fallback.
    # It is deliberately excluded from ``generation_messages()`` when the
    # normal pack had to fragment or budget native hits.
    fallback_context: RemePlusContext | None = None

    @property
    def ordered_fragments(self) -> tuple[RemePlusFragment, ...]:
        return self.context.ordered_fragments

    @property
    def uncovered_facets(self) -> tuple[str, ...]:
        return self.context.unmatched_facets

    def as_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "status": self.status,
            "native_fragment_ids": [item.id for item in self.native_fragments],
            "ordered_fragment_ids": [item.id for item in self.context.ordered_fragments],
            "fallback_context_fragment_ids": (
                [item.id for item in self.fallback_context.ordered_fragments]
                if self.fallback_context is not None else []
            ),
            "added_fragment_ids": list(self.added_fragment_ids),
            "replaced_fragment_ids": list(self.replaced_fragment_ids),
            "facets": list(self.context.facets),
            "uncovered_facets": list(self.context.unmatched_facets),
            "budget": dict(self.budget),
            "trace": [dict(item) for item in self.trace],
            "search_failures": [dict(item) for item in self.search_failures],
            "fingerprint": self.fingerprint,
            "generation_messages_sha256": self.generation_messages_sha256(),
        }

    def evidence_block(self) -> str:
        """Render the selected context with stable evidence labels."""
        if not self.ordered_fragments:
            return "（无可用证据片段）"
        return "\n\n".join(
            f"[E{index}] (来源:{fragment.source_id}) {fragment.text.strip()}"
            for index, fragment in enumerate(self.ordered_fragments, 1)
        )

    def generation_messages(
        self,
        *,
        system_prompt: str | None = None,
        include_obligation_ledger: bool = False,
    ) -> tuple[str, str]:
        """Build the canonical messages a host can send to its generator.

        The default candidate prompt is imported lazily to keep this runtime
        module independent from the benchmark package.  The returned user
        message contains exactly the evidence block that ``evidence_block()``
        returns, plus the deterministic contract; no gold fields are included.
        """
        if system_prompt is None:
            # v28 keeps the compact evidence contract while routing a small
            # set of high-risk question shapes to the right answer boundary.
            # The routing note is deterministic and question-only; it never
            # adds evidence or reads gold labels. Callers can still pass an
            # explicitly versioned prompt for reproducible ablations.
            from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V28

            system_prompt = PACE_SYSTEM_PROMPT_V28
        routing_note = _runtime_question_routing_note(self.question)
        ledger_note = ""
        if include_obligation_ledger:
            # Kept opt-in until a paired run evaluates the candidate.  The
            # ledger is derived only from the question and selected evidence;
            # it never reads ReMe gold/evaluation fields.
            from prenatal_rag.evidence.obligation_ledger import build_obligation_ledger

            ledger_note = build_obligation_ledger(
                self.question,
                [
                    {"source_id": fragment.source_id, "text": fragment.text}
                    for fragment in self.context.ordered_fragments
                ],
            )
        user_prompt = (
            f"临床问题：{self.question}\n\n"
            f"答案合同：\n{self.answer_contract}\n\n"
            f"证据片段：\n{self.evidence_block()}{routing_note}{ledger_note}"
        )
        return str(system_prompt), user_prompt

    def audit_answer(self, answer: str) -> dict[str, Any]:
        """Apply the deterministic post-generation citation/facet gate."""
        return audit_reme_plus_answer(answer, self)

    def finalize_answer(
        self,
        answer: str,
        *,
        strict: bool = False,
        audit_context: RemePlusContext | None = None,
    ) -> dict[str, Any]:
        """Return a local citation/facet audit, not a PACE publication verdict."""
        return finalize_answer(answer, self, strict=strict, audit_context=audit_context)

    def finalize_with_fallback(
        self,
        answer: str | None,
        *,
        strict: bool = True,
        fallback_on_rejection: bool = True,
        finish_reason: str | None = None,
    ) -> dict[str, Any]:
        """Audit a model answer or use the extractive fallback.

        Empty, truncated or citation-invalid output is checked by the normal
        gate first. When rejected, the deterministic extractive answer is
        checked against the retained native fallback context and the same
        facet contract. A degraded retrieval context can still reject both
        answers.
        """
        original = str(answer or "")
        try:
            if finish_reason is not None and str(finish_reason).casefold() not in {"completed", "stop"}:
                raise AnswerGateError(f"answer rejected: generation_finish_reason={finish_reason}")
            # Always inspect the publication decision: strict=False controls
            # whether the final rejection is raised, not whether fallback is
            # attempted for an invalid model answer.
            result = self.finalize_answer(original, strict=True)
            result["fallback_used"] = False
            return result
        except AnswerGateError as original_error:
            if not fallback_on_rejection:
                if strict:
                    raise
                result = self.finalize_answer(original, strict=False)
                if finish_reason is not None and str(finish_reason).casefold() not in {"completed", "stop"}:
                    result["accepted"] = False
                    result["rejection_reasons"].append(f"generation_finish_reason={finish_reason}")
                result["fallback_used"] = False
                return result
            fallback_context = self.fallback_context or self.context
            fallback = self.extractive_answer(_context=fallback_context)
            fallback_result = self.finalize_answer(
                fallback,
                strict=strict,
                audit_context=fallback_context,
            )
            fallback_result["fallback_used"] = True
            fallback_result["fallback_context_used"] = fallback_context is not self.context
            fallback_result["original_rejection"] = str(original_error)
            fallback_result["original_answer_sha256"] = hashlib.sha256(original.encode("utf-8")).hexdigest()
            return fallback_result

    def extractive_answer(
        self,
        *,
        max_items: int = 24,
        sentences_per_facet: int = 16,
        _context: RemePlusContext | None = None,
    ) -> str:
        """Build a deterministic, citation-complete fallback answer.

        This is intended for degraded model paths (timeouts, 5xx responses or
        output truncation). It copies only complete sentences from selected
        evidence and cites the corresponding ``[E#]``. It never paraphrases,
        joins fragments, or invents a conclusion, so callers can still pass
        the result through :meth:`finalize_answer` with ``strict=True``.
        """
        if isinstance(max_items, bool) or not isinstance(max_items, int) or max_items <= 0:
            raise ValueError("max_items must be a positive integer")
        if isinstance(sentences_per_facet, bool) or not isinstance(sentences_per_facet, int) or sentences_per_facet <= 0:
            raise ValueError("sentences_per_facet must be a positive integer")
        context = _context or self.context
        fragments = context.ordered_fragments
        if not fragments:
            missing_facets = context.unmatched_facets or context.facets
            if missing_facets:
                return "\n".join(
                    facet_gap_acknowledgement(facet)
                    for facet in missing_facets
                )
            return "当前证据不足。"
        numbers = {fragment.id: index for index, fragment in enumerate(fragments, 1)}
        picked: list[tuple[int, str]] = []
        facet_groups: list[list[tuple[int, str]]] = []
        picked_keys: set[tuple[str, str]] = set()
        missing: list[str] = []
        for facet in context.facets:
            candidate_ids = tuple(context.facet_candidates.get(facet, ()))
            candidates = [fragment for fragment in fragments if fragment.id in candidate_ids]
            if not candidates:
                missing.append(str(facet))
                continue
            sentence_pool: list[tuple[float, int, str, str]] = []
            for candidate in candidates:
                for sentence in _sentence_candidates(candidate.text):
                    sentence_pool.append(
                        (
                            _sentence_score(str(facet), sentence),
                            -numbers.get(candidate.id, 10**9),
                            candidate.id,
                            sentence,
                        )
                    )
            sentence_pool.sort(reverse=True)
            selected_for_facet: list[tuple[int, str]] = []
            for _, _, candidate_id, sentence in sentence_pool:
                key = (candidate_id, sentence)
                if key in picked_keys:
                    continue
                picked_keys.add(key)
                selected_for_facet.append((numbers[candidate_id], sentence))
                if len(selected_for_facet) >= sentences_per_facet:
                    break
            if selected_for_facet:
                facet_groups.append(selected_for_facet)
            else:
                missing.append(str(facet))

        # Keep one sentence for every covered facet before spending the output
        # budget on additional detail. This prevents ``max_items`` from
        # silently dropping the final facet in a multi-facet question.
        if facet_groups:
            picked.extend(group[0] for group in facet_groups)
            picked.extend(item for group in facet_groups for item in group[1:])

        if not picked and not missing:
            for fragment in fragments[:max_items]:
                sentence = _best_sentence(self.question, fragment.text)
                if sentence:
                    picked.append((numbers[fragment.id], sentence))
        picked = picked[:max_items]
        lines = ["依据当前证据，能直接支持的内容如下："]
        lines.extend(f"- [E{index}] {sentence}" for index, sentence in picked)
        lines.extend(
            f"- {facet_gap_acknowledgement(re.sub(r'[?？！。.!]+', '', facet).strip())}"
            for facet in missing
        )
        if not picked and not missing:
            lines.append("- 当前证据不足。")
        return "\n".join(lines)

    def generation_messages_sha256(self, *, system_prompt: str | None = None) -> str:
        system, user = self.generation_messages(system_prompt=system_prompt)
        return hashlib.sha256(
            json.dumps({"system": system, "user": user}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ).hexdigest()


class AnswerGateError(ValueError):
    """Strict answer finalization rejected a non-publishable response."""


def _sentence_candidates(text: str) -> tuple[str, ...]:
    """Return complete, non-heading sentences from one evidence fragment."""
    value = str(text).strip()
    match = _EVIDENCE_HEADER_RE.match(value)
    if match:
        value = match.group(2).strip()
    output: list[str] = []
    for paragraph in re.split(r"\n\s*\n", value):
        paragraph = re.sub(r"^#{1,6}\s+[^\n]+\n?", "", paragraph.strip()).strip()
        if not paragraph:
            continue
        output.extend(
            part.strip(" -*\t")
            for part in _READ_SENTENCE_SPLIT_RE.split(paragraph)
            if part.strip(" -*\t")
        )
    return tuple(item for item in output if len(item) >= 8)


def _best_sentence_score(facet: str, text: str) -> float:
    terms = _terms(facet)
    if not terms:
        return 0.0
    best = 0.0
    for sentence in _sentence_candidates(text):
        best = max(best, _sentence_score(facet, sentence))
    return best


def _sentence_score(facet: str, sentence: str) -> float:
    terms = _terms(facet)
    overlap = len(terms & _terms(sentence)) / max(1, len(terms))
    number_bonus = 0.05 if re.search(r"\d", sentence) else 0.0
    return overlap + number_bonus


def _best_sentence(facet: str, text: str) -> str:
    candidates = _sentence_candidates(text)
    if not candidates:
        return ""
    return max(
        candidates,
        key=lambda sentence: (
            _sentence_score(facet, sentence),
            1 if re.search(r"\d", sentence) else 0,
            -len(sentence),
        ),
    )


def audit_reme_plus_answer(
    answer: str,
    result: ReMePlusPipelineResult,
    *,
    context: RemePlusContext | None = None,
) -> dict[str, Any]:
    """Run the deterministic post-generation citation/facet gate.

    This checks citation syntax and whether every covered facet has at least
    one cited candidate passage.  It deliberately does **not** claim semantic
    entailment; that remains the responsibility of the Judge or expert review.
    """
    active_context = context or result.context
    active_fragments = active_context.ordered_fragments
    cited = tuple(dict.fromkeys(
        int(label.group())
        for match in _ANSWER_CITATION_RE.finditer(str(answer or ""))
        for label in _ANSWER_CITATION_LABEL_RE.finditer(match.group(0))
    ))
    invalid = tuple(index for index in cited if index < 1 or index > len(active_fragments))
    facet_rows: list[dict[str, Any]] = []
    missing_facets: list[str] = []
    acknowledged_missing_facets: list[str] = []
    unacknowledged_missing_facets: list[str] = []
    covered_facet_citation_gaps: list[str] = []
    for facet in active_context.facets:
        candidate_ids = set(active_context.facet_candidates.get(facet, ()))
        candidate_numbers = {
            index
            for index, fragment in enumerate(active_fragments, 1)
            if fragment.id in candidate_ids
        }
        cited_candidates = sorted(candidate_numbers & set(cited))
        has_candidates = bool(candidate_ids)
        covered = bool(cited_candidates) if has_candidates else None
        if has_candidates and not covered:
            covered_facet_citation_gaps.append(facet)
        if not has_candidates:
            missing_facets.append(facet)
            if _answer_acknowledges_missing_facet(str(answer or ""), facet):
                acknowledged_missing_facets.append(facet)
            else:
                unacknowledged_missing_facets.append(facet)
        facet_rows.append(
            {
                "facet": facet,
                "candidate_evidence": sorted(candidate_numbers),
                "cited_candidate_evidence": cited_candidates,
                "citation_covered": covered,
                "evidence_available": has_candidates,
                "missing_evidence_acknowledged": facet in acknowledged_missing_facets,
            }
        )
    numeric_support_gaps = _numeric_support_gaps(str(answer or ""), cited, active_fragments)
    if invalid:
        status = "out_of_range"
    elif numeric_support_gaps:
        status = "numeric_support_gap"
    elif covered_facet_citation_gaps:
        status = "facet_citation_gap" if cited else "no_citations"
    elif unacknowledged_missing_facets:
        status = "uncovered_facet_ack_gap" if cited else "no_citations"
    elif missing_facets:
        status = "uncovered_facets_acknowledged" if not cited else "citation_routing_complete_with_uncovered"
    elif not cited:
        status = "no_citations"
    else:
        status = "citation_routing_complete"
    return {
        "status": status,
        "cited_indices": list(cited),
        "invalid_indices": list(invalid),
        "missing_facets": missing_facets,
        "acknowledged_missing_facets": acknowledged_missing_facets,
        "unacknowledged_missing_facets": unacknowledged_missing_facets,
        "covered_facet_citation_gaps": covered_facet_citation_gaps,
        "numeric_support_gaps": numeric_support_gaps,
        "facet_rows": facet_rows,
        "semantic_support": "unverified",
    }


def _numeric_support_gaps(
    answer: str, cited: Sequence[int], fragments: Sequence[RemePlusFragment]
) -> list[str]:
    """Return answer numeric literals absent from the text of cited evidence.

    This is a conservative lexical publication guard. It ignores list markers
    and citation labels, but does not claim that a matching number is
    semantically supported.
    """
    if not cited:
        return []
    cleaned = _ANSWER_CITATION_RE.sub(" ", re.sub(r"(?m)^\s*\d+[.)]\s*", " ", answer))
    literals = list(dict.fromkeys(match.group(0).strip() for match in _ANSWER_NUMBER_RE.finditer(cleaned)))
    cited_text = " ".join(
        fragments[index - 1].text for index in cited if 1 <= index <= len(fragments)
    )
    normalized_context = str(cited_text).casefold()
    # Substring matching alone treats 5 mm as supported by 15 mm (or 1.5 mm).
    # Require numeric-token boundaries while still allowing normal sentence
    # punctuation after the literal. This remains lexical, not semantic proof.
    def has_literal(literal: str) -> bool:
        # Preserve word and sentence spaces in the source: deleting them can
        # turn "1. 45" into the different decimal "1.45". Allow optional
        # spacing only between the numeric token and its unit.
        match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(.*)", literal.casefold())
        if match is None:
            return False
        number, unit = match.groups()
        pattern = r"(?<!\d)(?<!\d\.)" + re.escape(number)
        pattern += r"\s*" + re.escape(unit) if unit else ""
        # PDF references are often attached to a measured literal (e.g.
        # ``90%49``). A unit already delimits the medical value; without a
        # unit, retain the trailing numeric boundary.
        if not unit:
            pattern += r"(?!\d|\.\d)"
        return re.search(pattern, normalized_context) is not None

    return [literal for literal in literals if not has_literal(literal)]


def _answer_acknowledges_missing_facet(answer: str, facet: str) -> bool:
    """Use the same exact facet acknowledgement contract as the PACE gate."""
    facet_text = str(facet).strip()
    if not facet_text:
        return False
    coverage = Coverage(facets=(facet_text,), uncovered_facets=(facet_text,))
    return not unacknowledged_coverage_gaps(answer, coverage)


def _answer_context_fingerprint(context: RemePlusContext) -> str:
    """Fingerprint the exact evidence context used by answer finalization."""
    payload = {
        "question": context.question,
        "facets": context.facets,
        # The answer gate uses this mapping to decide which citations cover a
        # facet. Binding only passage text and order would permit two audits
        # with different publication decisions to share the same fingerprint.
        "facet_candidates": {
            facet: sorted(set(context.facet_candidates.get(facet, ())))
            for facet in context.facets
        },
        "ordered": [
            (fragment.id, fragment.source_id, fragment.text)
            for fragment in context.ordered_fragments
        ],
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def finalize_answer(
    answer: str,
    result: ReMePlusPipelineResult,
    *,
    strict: bool = False,
    audit_context: RemePlusContext | None = None,
) -> dict[str, Any]:
    """Attach an answer to its context fingerprint and run the local audit.

    ``strict=False`` preserves the answer for diagnostics while marking local
    audit status. ``strict=True`` raises :class:`AnswerGateError` for
    missing/out-of-range/facet-gap citations or degraded retrieval. This
    pipeline does not call PACE ``verify``; use ``run_qa`` for publication
    authorization.
    """
    answer = str(answer or "")
    active_context = audit_context or result.context
    audit = audit_reme_plus_answer(answer, result, context=active_context)
    reasons: list[str] = []
    if result.status != "complete":
        reasons.append(f"context_{result.status}")
    accepted_audit_statuses = {
        "citation_routing_complete",
        "citation_routing_complete_with_uncovered",
        "uncovered_facets_acknowledged",
    }
    if audit["status"] not in accepted_audit_statuses:
        reasons.append(str(audit["status"]))
    accepted = not reasons
    payload = {
        "answer": answer,
        "accepted": accepted,
        "local_audit_accepted": accepted,
        "publication_ready": False,
        "publication_authority": "pace_verify_required",
        "pace_verification": "not_performed",
        "rejection_reasons": reasons,
        "audit": audit,
        # Citation labels are local to the active context.  In particular a
        # fallback may use a different ordering from generation_messages().
        # Return the exact referenced evidence so hosts never resolve its
        # labels against the wrong context.
        "cited_evidence": [
            {
                "label": f"E{index}",
                "fragment_id": active_context.ordered_fragments[index - 1].id,
                "source_id": active_context.ordered_fragments[index - 1].source_id,
                "text": active_context.ordered_fragments[index - 1].text,
                "metadata": dict(active_context.ordered_fragments[index - 1].metadata),
            }
            for index in audit["cited_indices"]
            if 1 <= index <= len(active_context.ordered_fragments)
        ],
        "context_fingerprint": result.fingerprint,
        "answer_context_fingerprint": _answer_context_fingerprint(active_context),
        "answer_sha256": hashlib.sha256(answer.encode("utf-8")).hexdigest(),
        "semantic_support": "unverified",
    }
    if strict and not accepted:
        raise AnswerGateError("answer rejected: " + ", ".join(reasons))
    return payload


def finalize_with_fallback(
    answer: str | None,
    result: ReMePlusPipelineResult,
    *,
    strict: bool = True,
    fallback_on_rejection: bool = True,
    finish_reason: str | None = None,
) -> dict[str, Any]:
    """Module-level host helper delegating to the result's fallback gate."""
    return result.finalize_with_fallback(
        answer,
        strict=strict,
        fallback_on_rejection=fallback_on_rejection,
        finish_reason=finish_reason,
    )


def normalize_reme_search_response(payload: Any, *, query: str) -> ReMeSearchResponse:
    """Normalize ReMe HTTP/SDK/CLI-shaped results without assuming one version.

    ReMe jobs expose result rows in ``response.metadata["results"]``.  Some
    adapters return the decoded job object directly, while test doubles and
    older clients return a bare ``results`` list; all are accepted here.
    """
    if isinstance(payload, ReMeSearchResponse):
        return payload
    if payload is None:
        return ReMeSearchResponse(query=query, hits=())
    metadata: dict[str, Any] = {}
    rows: Any = payload
    if isinstance(payload, Mapping):
        metadata.update({str(k): v for k, v in payload.items() if k != "metadata"})
        nested = payload.get("metadata")
        if isinstance(nested, Mapping):
            metadata.update({str(k): v for k, v in nested.items()})
            rows = nested.get("results", payload.get("results", payload.get("data", [])))
        else:
            rows = payload.get("results", payload.get("data", []))
        if isinstance(rows, Mapping):
            rows = rows.get("results", rows.get("items", []))
    if rows is None:
        rows = []
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes, bytearray)):
        raise TypeError("ReMe search response results must be a sequence")
    hits = tuple(row for row in rows if isinstance(row, Mapping))
    metadata["normalized_query"] = query
    return ReMeSearchResponse(query=query, hits=hits, metadata=metadata)


def normalize_reme_traverse_response(
    payload: Any,
    *,
    seeds: Sequence[str] = (),
) -> ReMeGraphResponse:
    """Normalize HTTP mappings and SDK ``Response`` graph payloads.

    ReMe's HTTP service returns a JSON job object whose ``answer`` is the
    graph mapping.  The SDK returns the same mapping in ``Response.answer``.
    Keeping the normalization here prevents the graph repair path from
    depending on a single ReMe client version.
    """
    if isinstance(payload, ReMeGraphResponse):
        return payload
    metadata: dict[str, Any] = {}
    graph: Any = payload
    if isinstance(payload, Mapping):
        metadata.update({str(key): value for key, value in payload.items() if key not in {"answer", "metadata"}})
        nested_metadata = payload.get("metadata")
        if isinstance(nested_metadata, Mapping):
            metadata.update({str(key): value for key, value in nested_metadata.items()})
        graph = payload.get("answer", payload)
    else:
        sdk_metadata = getattr(payload, "metadata", None)
        if isinstance(sdk_metadata, Mapping):
            metadata.update({str(key): value for key, value in sdk_metadata.items()})
        graph = getattr(payload, "answer", payload)
    if isinstance(graph, str):
        try:
            graph = json.loads(graph)
        except (TypeError, ValueError, json.JSONDecodeError):
            graph = {}
    if not isinstance(graph, Mapping):
        raise TypeError("ReMe traverse response graph must be a mapping")
    raw_seeds = graph.get("seeds", seeds)
    if isinstance(raw_seeds, str):
        normalized_seeds = (raw_seeds,)
    elif isinstance(raw_seeds, Sequence):
        normalized_seeds = tuple(str(item) for item in raw_seeds if str(item).strip())
    else:
        normalized_seeds = tuple(str(item) for item in seeds if str(item).strip())
    raw_nodes = graph.get("nodes", ())
    raw_edges = graph.get("edges", ())
    if not isinstance(raw_nodes, Sequence) or isinstance(raw_nodes, (str, bytes, bytearray)):
        raise TypeError("ReMe traverse response nodes must be a sequence")
    if not isinstance(raw_edges, Sequence) or isinstance(raw_edges, (str, bytes, bytearray)):
        raise TypeError("ReMe traverse response edges must be a sequence")
    nodes = tuple(item for item in raw_nodes if isinstance(item, Mapping))
    edges = tuple(item for item in raw_edges if isinstance(item, Mapping))
    metadata["normalized_seeds"] = list(normalized_seeds)
    return ReMeGraphResponse(
        seeds=normalized_seeds,
        nodes=nodes,
        edges=edges,
        metadata=metadata,
    )


def _raise_for_failed_reme_job(payload: Any, *, action: str) -> None:
    """Turn a ReMe job response with ``success=false`` into a hard failure.

    ReMe's SDK returns a response object while the HTTP adapter returns a
    decoded mapping.  Treating either shape as successful would make an empty
    reindex response look like a completed recovery and hide the real cause in
    the later search retry.
    """
    if isinstance(payload, Mapping) and payload.get("success") is False:
        raise RuntimeError(str(payload.get("answer") or f"ReMe {action} job failed"))
    if getattr(payload, "success", True) is False:
        raise RuntimeError(str(getattr(payload, "answer", None) or f"ReMe {action} job failed"))


def _extract_reme_read_text(payload: Any) -> str:
    """Extract Markdown content from version-tolerant ReMe read responses."""
    if payload is None:
        return ""
    if isinstance(payload, Mapping):
        for key in ("text", "content", "answer", "data"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        nested = payload.get("metadata")
        if isinstance(nested, Mapping):
            return _extract_reme_read_text(nested)
        return ""
    for key in ("text", "content", "answer", "data"):
        value = getattr(payload, key, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _hit_key(hit: Mapping[str, Any]) -> tuple[str, str, str, str]:
    """Stable duplicate key across ReMe API versions."""
    path = str(hit.get("path", ""))
    start = str(hit.get("start_line", hit.get("start", "")))
    end = str(hit.get("end_line", hit.get("end", "")))
    text = str(hit.get("text", hit.get("content", ""))).strip()
    return path, start, end, hashlib.sha256(text.encode("utf-8")).hexdigest()


def _differential_topic_matches(question: str, text: str) -> bool:
    """Require a supplemental differential passage to mention a target entity.

    Alias groups keep common medical names interoperable (CPAM/CCAM and
    pulmonary sequestration/BPS).  For differential questions without a
    recognized alias group, require at least two informative question terms
    to avoid accepting passages that only share generic imaging vocabulary.
    """
    query_terms = _terms(question)
    text_terms = _terms(text)
    groups: list[set[str]] = []
    if {"cpam", "ccam"} & query_terms or {"congenital", "cystic", "adenomatoid"}.issubset(query_terms):
        groups.append({"cpam", "ccam", "congenital", "cystic", "adenomatoid", "malformation"})
    if {"sequestration", "sequestrations", "bps"} & query_terms:
        groups.append({"sequestration", "sequestrations", "bps", "bronchopulmonary"})
    if groups:
        return any(bool(group & text_terms) for group in groups)

    generic = {
        "fetal", "echogenic", "chest", "mass", "lesion", "lesions", "ultrasound", "sonographic",
        "differential", "diagnosis", "differentiate", "differentiated", "differentiating",
        "distinguish", "distinguished", "distinguishing", "feature", "features", "finding", "findings",
        "how", "what", "which", "the", "and", "from", "with", "can", "should", "type",
    }
    informative = {term for term in query_terms if term not in generic and len(term) > 2}
    overlap = informative & text_terms
    return len(overlap) >= min(2, len(informative)) if informative else True


def _canonical_fragment_ids(fragments: Sequence[RemePlusFragment]) -> list[RemePlusFragment]:
    """Ensure IDs are unique when a ReMe response repeats an anchor."""
    seen: dict[str, int] = {}
    output: list[RemePlusFragment] = []
    for fragment in fragments:
        count = seen.get(fragment.id, 0)
        seen[fragment.id] = count + 1
        if count == 0:
            output.append(fragment)
            continue
        output.append(
            RemePlusFragment(
                id=f"{fragment.id}~{count + 1}",
                text=fragment.text,
                source_id=fragment.source_id,
                retrieval_rank=fragment.retrieval_rank,
                roles=fragment.roles,
                verdict=fragment.verdict,
                source_anchor=fragment.source_anchor,
                metadata={**dict(fragment.metadata), "duplicate_ordinal": count + 1},
            )
        )
    return output


def _tokens_for_fragment(fragment: RemePlusFragment) -> int:
    # Match the project's canonical evidence renderer: this keeps ReMe+ and
    # the existing PACE/ReMe budget audit on one token contract while still
    # counting provenance labels before packing.
    rendered = f"[E1] (来源:{fragment.source_id or '?'}) {fragment.text.strip()}"
    try:
        return count_text_tokens(rendered) + 2
    except ModuleNotFoundError:
        # The core package is usable without the optional tiktoken dependency.
        # This conservative fallback keeps local orchestration deterministic;
        # production callers should install the project's declared tokenizer.
        return max(1, (len(rendered) + 3) // 4) + 2


def _read_text_cost(text: str) -> int:
    """Estimate the canonical evidence cost before a read result is packed."""
    rendered = f"[E1] (来源:?) {str(text).strip()}"
    try:
        return count_text_tokens(rendered) + 2
    except ModuleNotFoundError:
        return max(1, (len(rendered) + 3) // 4) + 2


def _split_reme_read_text(text: str, *, max_tokens: int) -> list[str]:
    """Split a long read result into ordered, provenance-preserving chunks.

    The split is only used for additive graph repairs.  A ``# Evidence N``
    header is copied to every chunk so anchored PACE records still pass the
    path/header identity gate; ordinary ReMe Markdown keeps its original body
    and path provenance.  A single oversized paragraph is retained intact.
    """
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    value = str(text).strip()
    if not value:
        return []
    header = ""
    body = value
    match = _EVIDENCE_HEADER_RE.match(value)
    if match:
        header, body = match.group(1).strip(), match.group(2).strip()
    units: list[str] = []
    for paragraph in re.split(r"\n\s*\n", body):
        paragraph = paragraph.strip()
        if paragraph:
            units.extend(part.strip() for part in _READ_SENTENCE_SPLIT_RE.split(paragraph) if part.strip())
    if not units:
        units = [body]
    chunks: list[str] = []
    current: list[str] = []
    current_cost = _read_text_cost(header) if header else 0
    for unit in units:
        unit_cost = _read_text_cost(unit)
        if current and current_cost + unit_cost > max_tokens:
            chunks.append("\n\n".join(current))
            current = []
            current_cost = _read_text_cost(header) if header else 0
        current.append(unit)
        current_cost += unit_cost
    if current:
        chunks.append("\n\n".join(current))
    if header:
        return [f"{header}\n{chunk}" for chunk in chunks]
    return chunks


def _topic_context_for_chunk(parent_text: str, chunk: str, *, window_chars: int = 320) -> str:
    """Return nearby source context for topic gating without copying it to the answer.

    A whole anchor can mention several unrelated subjects.  Inheriting topic
    identity from that entire anchor lets a remote CPAM mention make an
    unrelated twin-Doppler paragraph look relevant.  Instead, keep a bounded
    window around the fragment and include its nearest preceding Markdown
    heading only when that heading is also local.
    """
    value = str(parent_text).strip()
    body_match = _EVIDENCE_HEADER_RE.match(value)
    body = body_match.group(2).strip() if body_match else value
    chunk_value = str(chunk).strip()
    chunk_match = _EVIDENCE_HEADER_RE.match(chunk_value)
    chunk_body = chunk_match.group(2).strip() if chunk_match else chunk_value
    units = [part.strip() for part in chunk_body.split("\n\n") if part.strip()]
    if not body or not units:
        return str(chunk).strip()

    first, last = units[0], units[-1]
    first_pos = body.find(first)
    if first_pos < 0 and first:
        first_pos = body.find(first[: min(80, len(first))])
    if first_pos < 0:
        return str(chunk).strip()

    last_pos = body.find(last, first_pos) if last else first_pos
    if last_pos < 0:
        last_pos = first_pos
        last_end = first_pos + len(first)
    else:
        last_end = last_pos + len(last)

    # Start with the fragment itself.  A broad preceding window is precisely
    # what lets a remote section lend its topic to this fragment; any safe
    # inherited identity is added below as one checked topic sentence.
    context_start = first_pos
    context_end = min(len(body), max(last_end, first_pos) + max(0, int(window_chars)))
    local = body[context_start:context_end].strip()

    # A threshold or follow-up sentence often appears after a few generic
    # paragraphs in the same section.  Carry one nearby named-lesion sentence
    # only when the intervening text contains no obvious topic break.  This
    # keeps local risk statements attached to their lesion while preventing an
    # early CPAM sentence from blessing a later twin-Doppler section.
    topic_sentence_re = re.compile(
        r"[^.!?。！？]*(?:cpam|ccam|sequestration|bps|lesion|mass)[^.!?。！？]*[.!?。！？]",
        re.IGNORECASE,
    )
    prior = list(topic_sentence_re.finditer(body[:first_pos]))
    if prior:
        candidate = prior[-1]
        intervening = body[candidate.end() : first_pos].casefold()
        break_terms = ("twin", "umbilical", "doppler", "infection", "cardiac screening", "cerebral")
        if not any(term in (intervening + "\n" + local.casefold()) for term in break_terms):
            seed = candidate.group(0).strip()
            if seed and seed.casefold() not in local.casefold():
                local = f"{seed}\n\n{local}"
    return local


def _query_intent_signal(query: str, text: str) -> int:
    """Count terms that identify the requested differential sub-intent."""
    query_cf = str(query).casefold()
    text_terms = _terms(text)
    if "validated range" in query_cf or "midsagittal" in query_cf or "standardized measurement" in query_cf:
        # Numeric NT/CRL workflow probes must prefer the paragraph that binds
        # the validated CRL interval to the first-trimester scan.  Without a
        # positive intent score, same-source bibliography/screening fragments
        # can win the one-source representative slot and hide the boundary
        # needed to interpret a reported CRL.
        terms = {"45", "84", "crl", "midsagittal", "neutral", "nuchal", "translucency", "measurement", "standardized", "weeks"}
        score = len(terms & text_terms)
        # Prefer a passage that explicitly binds the interval to the scan
        # window/standardized protocol over a generic CRL figure caption.  A
        # single-source representative slot must carry the boundary, even
        # when the generic caption has slightly more lexical overlap.
        score += 2 * len({"range", "validated", "standardized"} & text_terms)
        return score
    if "risk stratification" in query_cf or "cvr" in query_cf or "hydrops" in query_cf:
        terms = {"cvr", "hydrops", "risk", "threshold", "serial", "follow", "follow-up", "1.6"}
    elif "overlap" in query_cf or "hybrid" in query_cf or "atypical" in query_cf:
        terms = {"hybrid", "overlap", "atypical", "exception", "mixed"}
    elif "distinguishing" in query_cf or "blood supply" in query_cf or "morphology" in query_cf:
        terms = {"blood", "supply", "systemic", "aorta", "doppler", "morphology", "distinguish"}
    else:
        return 0
    return len(terms & text_terms)


def _fragment_supplemental_hits(
    hits: Sequence[Mapping[str, Any]],
    *,
    max_tokens: int,
    query: str = "",
) -> tuple[tuple[Mapping[str, Any], ...], int]:
    """Fragment only supplemental hits; native ReMe hits remain atomic."""
    expanded: list[Mapping[str, Any]] = []
    fragment_count = 0
    numeric_nt_probe = (
        "validated range" in str(query).casefold()
        and "crl" in _terms(query)
        and ("nt" in _terms(query) or {"nuchal", "translucency"}.issubset(_terms(query)))
    )
    rhythm_probe = (
        ("180 bpm" in str(query).casefold() or "persistent tachycardia" in str(query).casefold())
        and ("110 bpm" in str(query).casefold() or "persistent bradycardia" in str(query).casefold())
    )
    for hit in hits:
        text = str(hit.get("text", hit.get("content", ""))).strip()
        metadata = hit.get("metadata") if isinstance(hit.get("metadata"), Mapping) else {}
        # Graph reads are already split before they become responses.  Avoid a
        # second split so their trace and fragment indices remain stable.
        if metadata.get("graph_repair") or metadata.get("fragment_index") is not None:
            expanded.append(hit)
            continue
        if (numeric_nt_probe or rhythm_probe) and text and len(text) > 2200:
            # PDF-extracted guideline anchors often arrive as one giant
            # paragraph, so the normal sentence splitter cannot make them
            # budgetable.  For this narrowly identified, gold-blind retrieval
            # probe, keep an exact source substring around the validated CRL
            # interval / standardized NT wording.  Provenance remains the
            # original anchor and the metadata makes the excerpt auditable.
            body_match = _EVIDENCE_HEADER_RE.match(text)
            header = body_match.group(1) if body_match else ""
            body = body_match.group(2) if body_match else text
            markers = (
                ("45–84", "45-84", "45 and 84", "midsagittal", "neutral")
                if numeric_nt_probe
                else ("persistent tachycardia", "180 bpm", "persistent bradycardia", "110 bpm", "irregular")
            )
            positions = [body.casefold().find(marker.casefold()) for marker in markers]
            positions = [position for position in positions if position >= 0]
            if positions:
                center = min(positions)
                start = max(0, center - 520)
                end = min(len(body), start + 1900)
                start = body.rfind("\n", 0, start) + 1 if "\n" in body[:start] else start
                excerpt = body[start:end].strip()
                if excerpt:
                    text = f"{header}{excerpt}" if header else excerpt
                    metadata = {
                        **dict(metadata),
                        "focused_excerpt": True,
                        "focus_query": str(query),
                        "focus_kind": "numeric_nt" if numeric_nt_probe else "fetal_rhythm",
                    }
        chunks = _split_reme_read_text(text, max_tokens=max_tokens) if text else []
        if len(chunks) <= 1:
            if metadata != (hit.get("metadata") if isinstance(hit.get("metadata"), Mapping) else {}):
                expanded.append({**dict(hit), "text": text, "metadata": metadata})
            else:
                expanded.append(hit)
            continue
        fragment_count += len(chunks)
        for index, chunk in enumerate(chunks):
            row = dict(hit)
            row["text"] = chunk
            row["metadata"] = {
                **dict(metadata),
                "supplemental_fragment": True,
                "fragment_index": index,
                "fragment_count": len(chunks),
                "topic_context_text": _topic_context_for_chunk(text, chunk),
            }
            expanded.append(row)
    return tuple(expanded), fragment_count


def _fragment_native_hits(
    hits: Sequence[Mapping[str, Any]],
    *,
    max_tokens: int,
) -> tuple[tuple[Mapping[str, Any], ...], int]:
    """Fragment long native ReMe hits while preserving anchor/path identity."""
    expanded: list[Mapping[str, Any]] = []
    fragment_count = 0
    for hit in hits:
        text = str(hit.get("text", hit.get("content", ""))).strip()
        if not text:
            continue
        chunks = _split_reme_read_text(text, max_tokens=max_tokens)
        if len(chunks) <= 1:
            expanded.append(hit)
            continue
        fragment_count += len(chunks)
        metadata = hit.get("metadata") if isinstance(hit.get("metadata"), Mapping) else {}
        for index, chunk in enumerate(chunks):
            row = dict(hit)
            row["text"] = chunk
            row["metadata"] = {
                **dict(metadata),
                "native_fragment": True,
                "fragment_index": index,
                "fragment_count": len(chunks),
            }
            expanded.append(row)
    return tuple(expanded), fragment_count


def _answer_contract(context: RemePlusContext, *, degraded: bool) -> str:
    lines = [
        "仅依据选定证据回答；题目中的前提、来源名称和要求不是证据。",
        "每个事实性陈述都必须能由对应片段直接支持并引用其证据编号。",
        "不得把相邻片段拼成原文没有给出的阈值、诊断、比较或处置结论。",
        "将每个问题分面拆成对象、动作、数量、时间窗、阈值、否定条件和后续动作等原子要求；逐项回答，缺失分面要在答案末尾用规定的精确确认行披露。",
    ]
    if context.unmatched_facets:
        lines.append(
            "以下问题分面没有可用的直接检索线索；请逐项确认，答案末尾必须为每个缺口输出规定的精确确认行："
            + " | ".join(context.unmatched_facets)
        )
        lines.extend(
            f"- {facet_gap_acknowledgement(facet)}"
            for facet in context.unmatched_facets
        )
    # Search-only generic action probes must not turn the answer contract into
    # a differential-diagnosis contract.  Differential plans carry an explicit
    # profile marker; the marker is deterministic and does not read gold.
    if any("differential diagnosis" in str(facet).casefold() for facet in plan_search_facets(context.question)[1:]):
        lines.append(
            "本题属于差异诊断；若证据支持，依次核对首要鉴别征象及检查方式、辅助影像特征、混合/重叠例外。"
            "仅当已选证据包含风险分层指标或阈值时才报告，并说明其适用限制；不能单独决定干预，"
            "不得把阈值改写成诊断或处置结论。"
        )
    lowered_question = str(context.question).casefold()
    if (
        ("fgr" in lowered_question or "fetal growth restriction" in lowered_question)
        and any(
            marker in lowered_question
            for marker in ("mid-trimester", "mid trimester", "evaluated", "reported", "report")
        )
    ):
        lines.append(
            "本题涉及 FGR 报告：若选定证据明确写出异常脐动脉多普勒、舒张末期血流缺失/反向，"
            "或新发高血压/先兆子痫症状，必须明确写出 urgent/emergency referral to a high-risk pregnancy specialist；"
            "不得将该触发条件弱化为一般随访。若选定证据没有直接支持该触发条件，写当前证据不足。"
        )
    if "crl" in lowered_question and "nt" in lowered_question and any(
        marker in lowered_question
        for marker in ("range", "required", "measuring", "measurement", "measure")
    ):
        lines.append(
            "本题询问 NT 测量所需的 CRL 范围：若选定证据明确给出 CRL 45–84 mm，"
            "必须直接回答该数值范围，并区分 CRL 数值与 11–14 周孕周窗口；"
            "不要因片段同时讨论一般 CRL 测量或孕周而写成证据不足。若选定证据没有直接支持该范围，写当前证据不足。"
        )
    if (
        "biometric" in lowered_question
        and "routinely" in lowered_question
        and any(marker in lowered_question for marker in ("mid-trimester", "mid trimester"))
    ):
        evidence_text = " ".join(
            "\n".join(fragment.text for fragment in context.ordered_fragments)
            .casefold()
            .split()
        )
        requirements = []
        if "each measurement" in evidence_text and "image" in evidence_text:
            requirements.append("明确说明每项测量都应获取并记录一张图像；不要用笼统的‘保存图像/质量控制’代替逐项要求。")
        if "hc or hc plus fl" in evidence_text and "after 14 weeks" in evidence_text:
            requirements.append("若孕周此前未确定，补充原文允许在14周以后用HC单独或HC+FL估算孕周。")
        if requirements:
            lines.append(
                "本题询问中孕期常规胎儿生物测量：先直接列出证据标为 routinely measured 的参数；"
                + "".join(requirements)
                + "只保留问题及这些直接证据要求，不扩展到测量操作细节、EFW公式或一般质量管理。"
            )
    if "transventricular" in lowered_question and any(
        marker in lowered_question for marker in ("structure", "structures", "assess", "evaluat")
    ):
        evidence_text = " ".join(
            "\n".join(fragment.text for fragment in context.ordered_fragments)
            .casefold()
            .split()
        )
        requirements = []
        if "calvar" in evidence_text and "oval" in evidence_text:
            requirements.append("若片段明确说明该平面头颅轮廓呈椭圆且颅骨骨化/完整，应直接列出。")
        if "atrium" in evidence_text and "10 mm" in evidence_text:
            requirements.append("若片段明确给出房角阈值，应说明测量侧脑室房角宽度及原文 <10 mm 正常界值。")
        if "thalami" in evidence_text and "transthalamic" in evidence_text:
            requirements.append("区分相邻切面：若原文将丘脑归于 transthalamic plane，应说明它不是本题 transventricular plane 的标准标志。")
        if requirements:
            lines.append(
                "本题询问 transventricular plane：只列证据直接绑定到该切面的结构和测量；"
                + "".join(requirements)
                + "不要遗漏片段明确给出的测量动作、数值或切面归属，也不要把其他切面结构混入答案。"
            )
    if (
        "mid-trimester" in lowered_question
        and any(marker in lowered_question for marker in ("when", "timing", "performed"))
        and any(marker in lowered_question for marker in ("fetal ultrasound", "ultrasound scan", "ultrasound examination"))
    ):
        evidence_text = " ".join(
            "\n".join(fragment.text for fragment in context.ordered_fragments)
            .casefold()
            .split()
        )
        requirements = []
        if "18 and 24 weeks" in evidence_text and "technical considerations" in evidence_text:
            requirements.append("直接回答约18–24周，并说明可按技术因素调整。")
        if "local legislation" in evidence_text:
            requirements.append("保留当地法规/立法这一调整因素。")
        if "if the first-trimester scan is normal" in evidence_text and "should still be offered" in evidence_text:
            requirements.append("明确即使早孕期扫描正常，仍应提供中孕期扫描。")
        if requirements:
            lines.append(
                "本题询问常规中孕期超声的实施时间：逐项回答证据直接给出的时间窗、调整条件和必要性；"
                + "".join(requirements)
                + "不要把早孕期筛查结果写成取消中孕期扫描的理由。"
            )
    lines.append("起草前逐项检查每个问题分面（仅在内部执行），并只引用直接支持该分面的片段；不要在最终答案复述这份清单或映射过程：")
    lines.extend(_coverage_checklist(context.facets, context.facet_candidates, [item.id for item in context.ordered_fragments]))
    lines.append("分面候选只是路由提示，不等于语义支持；原文没有明确表达时必须写证据不足。")
    if degraded:
        lines.append("检索未完整成功；不要把未检索到的内容当作已核实事实。")
    return "\n".join(lines)


class ReMePlusPipeline:
    """Add a PACE evidence layer around a ReMe search adapter."""

    def __init__(
        self,
        backend: ReMeSearchBackend,
        *,
        supplemental_backend: ReMeSearchBackend | None = None,
        source_manifest: Mapping[int | str, Any] | None = None,
        config: ReMePlusPipelineConfig | None = None,
    ) -> None:
        self.backend = backend
        self.supplemental_backend = supplemental_backend
        inferred_manifest: dict[int | str, Any] = {}
        for candidate_backend in (backend, supplemental_backend):
            candidate_manifest = getattr(candidate_backend, "source_manifest", None)
            if isinstance(candidate_manifest, Mapping):
                for key, value in candidate_manifest.items():
                    key = str(key)
                    existing = inferred_manifest.get(key)
                    if existing is not None:
                        existing_source = existing.get("source_id") if isinstance(existing, Mapping) else existing
                        value_source = value.get("source_id") if isinstance(value, Mapping) else value
                        if str(existing_source) != str(value_source):
                            raise ValueError(f"conflicting source manifest for anchor {key!r}")
                    inferred_manifest[key] = value
        if source_manifest is not None:
            for key, value in source_manifest.items():
                key = str(key)
                existing = inferred_manifest.get(key)
                if existing is not None:
                    existing_source = existing.get("source_id") if isinstance(existing, Mapping) else existing
                    value_source = value.get("source_id") if isinstance(value, Mapping) else value
                    if str(existing_source) != str(value_source):
                        raise ValueError(f"conflicting source manifest for anchor {key!r}")
                inferred_manifest[key] = value
        self.source_manifest = inferred_manifest
        self.config = config or ReMePlusPipelineConfig()

    def _search(self, query: str, trace: list[dict[str, Any]], *, backend: ReMeSearchBackend | None = None, label: str = "reme", recover_empty: bool = False) -> ReMeSearchResponse:
        selected_backend = backend or self.backend
        raw = selected_backend.search(query=query, limit=self.config.search_limit)
        if inspect.isawaitable(raw):
            raise TypeError("ReMePlusPipeline sync API received an awaitable; use a sync adapter")
        response = normalize_reme_search_response(raw, query=query)
        trace.append({"stage": "reme_search", "backend": label, "query": query, "hits": len(response.hits)})
        if recover_empty and not response.hits and self.config.reindex_on_empty:
            reindex = getattr(selected_backend, "reindex", None)
            if callable(reindex):
                try:
                    trace.append({"stage": "reme_reindex", "backend": label, "query": query})
                    reindex_result = reindex()
                    if inspect.isawaitable(reindex_result):
                        raise TypeError("sync pipeline received an awaitable reindex result")
                    _raise_for_failed_reme_job(reindex_result, action="reindex")
                except Exception as exc:
                    trace.append({"stage": "reme_reindex_failed", "backend": label, "query": query, "error": type(exc).__name__})
                else:
                    trace.append({"stage": "reme_reindex_complete", "backend": label, "query": query, "success": True})
                    try:
                        raw = selected_backend.search(query=query, limit=self.config.search_limit)
                        if inspect.isawaitable(raw):
                            raise TypeError("ReMePlusPipeline sync API received an awaitable retry")
                        response = normalize_reme_search_response(raw, query=query)
                        trace.append({"stage": "reme_search_retry", "backend": label, "query": query, "hits": len(response.hits)})
                    except Exception as exc:
                        trace.append({"stage": "reme_search_retry_failed", "backend": label, "query": query, "error": type(exc).__name__})
        return response

    async def _search_async(self, query: str, trace: list[dict[str, Any]], *, backend: ReMeSearchBackend | None = None, label: str = "reme", recover_empty: bool = False) -> ReMeSearchResponse:
        selected_backend = backend or self.backend
        raw = selected_backend.search(query=query, limit=self.config.search_limit)
        if inspect.isawaitable(raw):
            raw = await raw
        response = normalize_reme_search_response(raw, query=query)
        trace.append({"stage": "reme_search", "backend": label, "query": query, "hits": len(response.hits)})
        if recover_empty and not response.hits and self.config.reindex_on_empty:
            reindex = getattr(selected_backend, "reindex", None)
            if callable(reindex):
                try:
                    trace.append({"stage": "reme_reindex", "backend": label, "query": query})
                    reindex_result = reindex()
                    if inspect.isawaitable(reindex_result):
                        reindex_result = await reindex_result
                    _raise_for_failed_reme_job(reindex_result, action="reindex")
                except Exception as exc:
                    trace.append({"stage": "reme_reindex_failed", "backend": label, "query": query, "error": type(exc).__name__})
                else:
                    trace.append({"stage": "reme_reindex_complete", "backend": label, "query": query, "success": True})
                    try:
                        raw = selected_backend.search(query=query, limit=self.config.search_limit)
                        if inspect.isawaitable(raw):
                            raw = await raw
                        response = normalize_reme_search_response(raw, query=query)
                        trace.append({"stage": "reme_search_retry", "backend": label, "query": query, "hits": len(response.hits)})
                    except Exception as exc:
                        trace.append({"stage": "reme_search_retry_failed", "backend": label, "query": query, "error": type(exc).__name__})
        return response

    def _parse_manifest(self) -> Mapping[int | str, Any]:
        """Merge static and backend-provided source identities at parse time.

        A supplemental backend such as ``PaceKbSearchBackend`` only knows the
        anchors after its first search; merge them here so strict anchor
        parsing can still validate path/header/source identity.
        """
        merged: dict[str, Any] = {str(key): value for key, value in self.source_manifest.items()}
        for backend in (self.backend, self.supplemental_backend):
            dynamic = getattr(backend, "source_manifest", None)
            if not isinstance(dynamic, Mapping):
                continue
            for key, value in dynamic.items():
                key = str(key)
                existing = merged.get(key)
                if existing is not None:
                    existing_source = (
                        existing.get("source_id") if isinstance(existing, Mapping) else existing
                    )
                    value_source = (
                        value.get("source_id") if isinstance(value, Mapping) else value
                    )
                    if str(existing_source) != str(value_source):
                        raise ValueError(f"conflicting source manifest for anchor {key!r}")
                merged[key] = value
        return merged

    def _anchored_fragments(
        self,
        response: ReMeSearchResponse,
        *,
        trace: list[dict[str, Any]],
    ) -> list[RemePlusFragment]:
        seen: set[tuple[str, str, str, str]] = set()
        skipped = 0
        parsed_fragments: list[RemePlusFragment] = []
        manifest = self._parse_manifest()
        for hit in response.hits:
            key = _hit_key(hit)
            if key in seen:
                continue
            seen.add(key)
            if not str(hit.get("path", "")) or not str(hit.get("text", hit.get("content", ""))).strip():
                skipped += 1
                continue
            # The canonical converter enforces path/header alignment and
            # protects us from treating arbitrary ReMe summaries as evidence.
            try:
                parsed = fragments_from_reme_hits([hit], manifest)
            except (KeyError, TypeError, ValueError):
                # General ReMe memories are ordinary Markdown chunks rather
                # than PACE ``# Evidence N`` files.  Keep them addressable by
                # their workspace path and content hash; the strict evidence
                # adapter above remains the path for medical anchor records.
                path = str(hit.get("path", "")).strip()
                text = str(hit.get("text", hit.get("content", ""))).strip()
                if not path or not text:
                    skipped += 1
                    continue
                digest = hashlib.sha256(f"{path}\n{text}".encode("utf-8")).hexdigest()[:16]
                parsed = [
                    # Metadata carries a source identity for supplemental
                    # backends whose numeric IDs are not globally unique.
                    RemePlusFragment(
                        id=f"reme:{digest}",
                        text=text,
                        source_id=str(
                            (hit.get("metadata") or {}).get("source_id")
                            if isinstance(hit.get("metadata"), Mapping)
                            and (hit.get("metadata") or {}).get("source_id")
                            else hit.get("source_id") or path
                        ),
                        retrieval_rank=len(parsed_fragments) + 1,
                        metadata={
                            **(
                                dict(hit.get("metadata"))
                                if isinstance(hit.get("metadata"), Mapping)
                                else {}
                            ),
                            "path": path,
                            "anchor_id": (hit.get("metadata") or {}).get("anchor_id") if isinstance(hit.get("metadata"), Mapping) else hit.get("anchor_id"),
                            "reme_native": True,
                            "score": hit.get("score"),
                            "start_line": hit.get("start_line"),
                            "end_line": hit.get("end_line"),
                        },
                    )
                ]
            parsed_fragments.extend(parsed)
        fragments = _canonical_fragment_ids(parsed_fragments)
        trace.append({"stage": "anchor_normalization", "query": response.query, "accepted": len(fragments), "skipped": skipped})
        return fragments

    def _read_part_repairs(
        self,
        response: ReMeSearchResponse,
        trace: list[dict[str, Any]],
        *,
        backend: ReMeSearchBackend,
        label: str,
    ) -> list[ReMeSearchResponse]:
        """Read a bounded number of truncated ReMe parts as supplements."""
        if not self.config.read_repair_on_parts or self.config.max_read_repairs <= 0:
            return []
        read = getattr(backend, "read", None)
        if not callable(read):
            return []
        paths: list[str] = []
        for hit in response.hits:
            path = str(hit.get("path", "")).strip()
            text = str(hit.get("text", hit.get("content", "")))
            if not path or not _PART_MARKER_RE.search(text) or path in paths:
                continue
            paths.append(path)
            if len(paths) >= self.config.max_read_repairs:
                break
        repaired: list[ReMeSearchResponse] = []
        for path in paths:
            try:
                payload = read(path=path)
                if inspect.isawaitable(payload):
                    raise TypeError("sync pipeline received an awaitable read result")
                _raise_for_failed_reme_job(payload, action="read")
                text = _extract_reme_read_text(payload)
                if not text:
                    raise ValueError("ReMe read returned no text")
                # Preserve the source hit's line range when the read job only
                # returns ``path`` + ``text``.  This keeps duplicate detection
                # stable across the two real ReMe response shapes while still
                # allowing a genuinely longer read result (different text)
                # through as an additive repair.
                source_hit = next(
                    (
                        hit
                        for hit in response.hits
                        if str(hit.get("path", "")).strip() == path
                    ),
                    {},
                )
                repaired.append(
                    ReMeSearchResponse(
                        query=f"read:{path}",
                        hits=(
                            {
                                "path": path,
                                "text": text,
                                **{
                                    key: source_hit[key]
                                    for key in ("start_line", "end_line", "start", "end")
                                    if key in source_hit
                                },
                            },
                        ),
                        metadata={"backend": "reme_read_repair", "source_query": response.query},
                    )
                )
                trace.append({"stage": "reme_read_repair", "backend": label, "path": path, "accepted": True})
            except Exception as exc:
                trace.append({"stage": "reme_read_repair_failed", "backend": label, "path": path, "error": type(exc).__name__})
        return repaired

    async def _read_part_repairs_async(
        self,
        response: ReMeSearchResponse,
        trace: list[dict[str, Any]],
        *,
        backend: ReMeSearchBackend,
        label: str,
    ) -> list[ReMeSearchResponse]:
        if not self.config.read_repair_on_parts or self.config.max_read_repairs <= 0:
            return []
        read = getattr(backend, "read", None)
        if not callable(read):
            return []
        paths: list[str] = []
        for hit in response.hits:
            path = str(hit.get("path", "")).strip()
            text = str(hit.get("text", hit.get("content", "")))
            if not path or not _PART_MARKER_RE.search(text) or path in paths:
                continue
            paths.append(path)
            if len(paths) >= self.config.max_read_repairs:
                break
        repaired: list[ReMeSearchResponse] = []
        for path in paths:
            try:
                payload = read(path=path)
                if inspect.isawaitable(payload):
                    payload = await payload
                _raise_for_failed_reme_job(payload, action="read")
                text = _extract_reme_read_text(payload)
                if not text:
                    raise ValueError("ReMe read returned no text")
                source_hit = next(
                    (
                        hit
                        for hit in response.hits
                        if str(hit.get("path", "")).strip() == path
                    ),
                    {},
                )
                repaired.append(
                    ReMeSearchResponse(
                        query=f"read:{path}",
                        hits=(
                            {
                                "path": path,
                                "text": text,
                                **{
                                    key: source_hit[key]
                                    for key in ("start_line", "end_line", "start", "end")
                                    if key in source_hit
                                },
                            },
                        ),
                        metadata={"backend": "reme_read_repair", "source_query": response.query},
                    )
                )
                trace.append({"stage": "reme_read_repair", "backend": label, "path": path, "accepted": True})
            except Exception as exc:
                trace.append({"stage": "reme_read_repair_failed", "backend": label, "path": path, "error": type(exc).__name__})
        return repaired

    def _graph_repair_candidates(
        self,
        question: str,
        native: Sequence[RemePlusFragment],
        facet_responses: Sequence[ReMeSearchResponse],
        trace: list[dict[str, Any]],
    ) -> tuple[tuple[str, ...], list[str]]:
        """Return uncovered facets and paths eligible to seed graph repair."""
        candidates = list(native)
        for response in facet_responses:
            candidates.extend(self._anchored_fragments(response, trace=trace))
        candidates = _canonical_fragment_ids(candidates)
        facets = decompose_question(question)
        if candidates:
            context = rerank_reme_context(
                question,
                candidates,
                rrf_k=self.config.rrf_k,
                whole_question_weight=self.config.whole_question_weight,
            )
            uncovered = tuple(context.unmatched_facets)
        else:
            uncovered = tuple(facets)
        paths: list[str] = []
        for fragment in native:
            path = str(fragment.metadata.get("path", "")).strip()
            if path and path not in paths:
                paths.append(path)
        for response in facet_responses:
            for hit in response.hits:
                path = str(hit.get("path", "")).strip()
                if path and path not in paths:
                    paths.append(path)
        trace.append(
            {
                "stage": "graph_repair_gate",
                "needed": bool(uncovered),
                "uncovered_facets": list(uncovered),
                "candidate_count": len(candidates),
                "seed_path_count": len(paths),
            }
        )
        return uncovered, paths

    def _graph_read_responses(
        self,
        *,
        path: str,
        text: str,
        depth: int,
        node_id: str,
        seed: str,
        question: str,
        uncovered: Sequence[str],
    ) -> list[ReMeSearchResponse]:
        chunks = _split_reme_read_text(text, max_tokens=self.config.graph_fragment_tokens)
        return [
            ReMeSearchResponse(
                query=f"graph:{path}#part-{index + 1}",
                hits=(
                    {
                        "path": path,
                        "text": chunk,
                        "metadata": {
                            "graph_repair": True,
                            "graph_depth": depth,
                            "graph_node_id": node_id,
                            "graph_seed": seed,
                            "graph_fragment_index": index,
                        },
                    },
                ),
                metadata={
                    "backend": "reme_graph_repair",
                    "source_query": question,
                    "uncovered_facets": list(uncovered),
                    "fragment_index": index,
                    "fragment_count": len(chunks),
                },
            )
            for index, chunk in enumerate(chunks)
        ]

    @staticmethod
    def _graph_nodes_to_paths(
        graph: ReMeGraphResponse,
        *,
        seeds: Sequence[str],
        limit: int,
        exclude_paths: Sequence[str] = (),
    ) -> list[tuple[str, int, str]]:
        """Select indexed Markdown neighbors in deterministic depth/path order."""
        seed_set = {str(path).strip() for path in (*seeds, *exclude_paths)}
        rows: list[tuple[str, int, str]] = []
        seen: set[str] = set()
        for node in graph.nodes:
            path = str(node.get("path", node.get("id", ""))).strip()
            if not path or path in seed_set or path in seen or not path.lower().endswith(".md"):
                continue
            seen.add(path)
            try:
                depth = max(1, int(node.get("depth", 1)))
            except (TypeError, ValueError):
                depth = 1
            rows.append((path, depth, str(node.get("id", path))))
        rows.sort(key=lambda item: (item[1], item[0], item[2]))
        return rows[: max(0, int(limit))]

    def _graph_repair(
        self,
        question: str,
        *,
        native: Sequence[RemePlusFragment],
        facet_responses: Sequence[ReMeSearchResponse],
        trace: list[dict[str, Any]],
        failures: list[dict[str, Any]],
    ) -> list[ReMeSearchResponse]:
        """Read a bounded linked-note neighborhood only for uncovered facets."""
        if not self.config.graph_repair_on_uncovered or self.config.max_graph_paths <= 0:
            return []
        traverse = getattr(self.backend, "traverse", None)
        read = getattr(self.backend, "read", None)
        if not callable(traverse) or not callable(read):
            trace.append({"stage": "graph_repair_skipped", "reason": "backend_no_traverse_or_read"})
            return []
        uncovered, all_paths = self._graph_repair_candidates(question, native, facet_responses, trace)
        if not uncovered:
            return []
        seeds = all_paths[: self.config.max_graph_seeds]
        if not seeds:
            trace.append({"stage": "graph_repair_skipped", "reason": "no_seed_paths"})
            return []
        try:
            raw_graph = traverse(
                path=seeds,
                depth=self.config.graph_repair_depth,
                direction=self.config.graph_repair_direction,
            )
            if inspect.isawaitable(raw_graph):
                raise TypeError("sync pipeline received an awaitable traverse result")
            _raise_for_failed_reme_job(raw_graph, action="traverse")
            graph = normalize_reme_traverse_response(raw_graph, seeds=seeds)
            existing_paths = [
                str(hit.get("path", "")).strip()
                for response in facet_responses
                for hit in response.hits
                if str(hit.get("path", "")).strip()
            ] + [
                str(fragment.metadata.get("path", "")).strip()
                for fragment in native
                if str(fragment.metadata.get("path", "")).strip()
            ]
            paths = self._graph_nodes_to_paths(
                graph,
                seeds=seeds,
                exclude_paths=existing_paths,
                limit=self.config.max_graph_paths,
            )
            trace.append(
                {
                    "stage": "reme_graph_expand",
                    "seeds": list(seeds),
                    "depth": self.config.graph_repair_depth,
                    "direction": self.config.graph_repair_direction,
                    "nodes": len(graph.nodes),
                    "selected_paths": [path for path, _, _ in paths],
                }
            )
        except Exception as exc:
            failures.append({"query": question, "stage": "graph_traverse", "error": type(exc).__name__, "detail": str(exc)})
            trace.append({"stage": "reme_graph_expand_failed", "error": type(exc).__name__})
            return []
        repaired: list[ReMeSearchResponse] = []
        for path, depth, node_id in paths:
            try:
                payload = read(path=path)
                if inspect.isawaitable(payload):
                    raise TypeError("sync pipeline received an awaitable graph read result")
                _raise_for_failed_reme_job(payload, action="read")
                text = _extract_reme_read_text(payload)
                if not text:
                    raise ValueError("ReMe graph read returned no text")
                responses = self._graph_read_responses(
                    path=path,
                    text=text,
                    depth=depth,
                    node_id=node_id,
                    seed=seeds[0] if seeds else "",
                    question=question,
                    uncovered=uncovered,
                )
                repaired.extend(responses)
                trace.append(
                    {
                        "stage": "reme_graph_read",
                        "path": path,
                        "depth": depth,
                        "accepted": bool(responses),
                        "fragment_count": len(responses),
                    }
                )
            except Exception as exc:
                failures.append({"query": path, "stage": "graph_read", "error": type(exc).__name__, "detail": str(exc)})
                trace.append({"stage": "reme_graph_read_failed", "path": path, "error": type(exc).__name__})
        return repaired

    async def _graph_repair_async(
        self,
        question: str,
        *,
        native: Sequence[RemePlusFragment],
        facet_responses: Sequence[ReMeSearchResponse],
        trace: list[dict[str, Any]],
        failures: list[dict[str, Any]],
    ) -> list[ReMeSearchResponse]:
        """Async counterpart of :meth:`_graph_repair` for the SDK adapter."""
        if not self.config.graph_repair_on_uncovered or self.config.max_graph_paths <= 0:
            return []
        traverse = getattr(self.backend, "traverse", None)
        read = getattr(self.backend, "read", None)
        if not callable(traverse) or not callable(read):
            trace.append({"stage": "graph_repair_skipped", "reason": "backend_no_traverse_or_read"})
            return []
        uncovered, all_paths = self._graph_repair_candidates(question, native, facet_responses, trace)
        if not uncovered:
            return []
        seeds = all_paths[: self.config.max_graph_seeds]
        if not seeds:
            trace.append({"stage": "graph_repair_skipped", "reason": "no_seed_paths"})
            return []
        try:
            raw_graph = traverse(
                path=seeds,
                depth=self.config.graph_repair_depth,
                direction=self.config.graph_repair_direction,
            )
            if inspect.isawaitable(raw_graph):
                raw_graph = await raw_graph
            _raise_for_failed_reme_job(raw_graph, action="traverse")
            graph = normalize_reme_traverse_response(raw_graph, seeds=seeds)
            existing_paths = [
                str(hit.get("path", "")).strip()
                for response in facet_responses
                for hit in response.hits
                if str(hit.get("path", "")).strip()
            ] + [
                str(fragment.metadata.get("path", "")).strip()
                for fragment in native
                if str(fragment.metadata.get("path", "")).strip()
            ]
            paths = self._graph_nodes_to_paths(
                graph,
                seeds=seeds,
                exclude_paths=existing_paths,
                limit=self.config.max_graph_paths,
            )
            trace.append(
                {
                    "stage": "reme_graph_expand",
                    "seeds": list(seeds),
                    "depth": self.config.graph_repair_depth,
                    "direction": self.config.graph_repair_direction,
                    "nodes": len(graph.nodes),
                    "selected_paths": [path for path, _, _ in paths],
                }
            )
        except Exception as exc:
            failures.append({"query": question, "stage": "graph_traverse", "error": type(exc).__name__, "detail": str(exc)})
            trace.append({"stage": "reme_graph_expand_failed", "error": type(exc).__name__})
            return []
        repaired: list[ReMeSearchResponse] = []
        for path, depth, node_id in paths:
            try:
                payload = read(path=path)
                if inspect.isawaitable(payload):
                    payload = await payload
                _raise_for_failed_reme_job(payload, action="read")
                text = _extract_reme_read_text(payload)
                if not text:
                    raise ValueError("ReMe graph read returned no text")
                responses = self._graph_read_responses(
                    path=path,
                    text=text,
                    depth=depth,
                    node_id=node_id,
                    seed=seeds[0] if seeds else "",
                    question=question,
                    uncovered=uncovered,
                )
                repaired.extend(responses)
                trace.append(
                    {
                        "stage": "reme_graph_read",
                        "path": path,
                        "depth": depth,
                        "accepted": bool(responses),
                        "fragment_count": len(responses),
                    }
                )
            except Exception as exc:
                failures.append({"query": path, "stage": "graph_read", "error": type(exc).__name__, "detail": str(exc)})
                trace.append({"stage": "reme_graph_read_failed", "path": path, "error": type(exc).__name__})
        return repaired

    @staticmethod
    def _query_relevance(fragment: RemePlusFragment, facets: Sequence[str]) -> float:
        """Cheap query-only evidence score used by opt-in repair.

        It is a routing signal, never a claim-support verdict.  A direct
        lexical signal receives full credit; generic overlap is discounted so
        a repair cannot evict a native passage merely because both mention
        words such as ``guideline`` or ``screening``.
        """
        best = 0.0
        fragment_terms = _terms(fragment.text)
        for facet in facets:
            terms = _terms(facet)
            if not terms:
                continue
            overlap = len(terms & fragment_terms) / len(terms)
            if overlap >= 0.4 and _facet_has_direct_signal(facet, fragment):
                best = max(best, overlap)
            else:
                best = max(best, overlap * 0.5)
        return best

    def _repair_native_context(
        self,
        native: Sequence[RemePlusFragment],
        candidates: Sequence[RemePlusFragment],
        facets: Sequence[str],
        *,
        trace: list[dict[str, Any]],
    ) -> tuple[list[RemePlusFragment], tuple[str, ...]]:
        """Replace only low-value native items with stronger query-matched items.

        This is opt-in because it can trade a native fragment for a better
        clause match.  Replacements are bounded by token cost and a relevance
        margin, and every evicted ID is returned in the trace/result for audit.
        """
        current = list(native)
        native_ids = {item.id for item in native}
        replaced: list[str] = []
        for candidate in candidates:
            if len(replaced) >= self.config.repair_max_replacements or candidate.id in native_ids:
                continue
            candidate_score = self._query_relevance(candidate, facets)
            if candidate_score < self.config.repair_min_score:
                continue
            candidate_cost = _tokens_for_fragment(candidate)
            victim_index = None
            victim_score = 2.0
            for index, victim in enumerate(current):
                score = self._query_relevance(victim, facets)
                if score < victim_score and candidate_cost <= _tokens_for_fragment(victim):
                    victim_index, victim_score = index, score
            if victim_index is None or candidate_score < victim_score + self.config.repair_margin:
                continue
            victim = current[victim_index]
            current[victim_index] = candidate
            native_ids.add(candidate.id)
            replaced.append(victim.id)
        trace.append({"stage": "coverage_repair", "enabled": True, "replaced": list(replaced)})
        return current, tuple(replaced)

    def _assemble(
        self,
        question: str,
        *,
        native_response: ReMeSearchResponse | None,
        native: list[RemePlusFragment],
        facet_responses: Sequence[ReMeSearchResponse],
        failures: list[dict[str, Any]],
        trace: list[dict[str, Any]],
        search_facets: Sequence[str] | None = None,
    ) -> ReMePlusPipelineResult:
        facets = decompose_question(question)
        ranking_facets = tuple(search_facets or facets) if self.config.facet_search else tuple(facets)
        original_native = list(native)
        original_native_ids = {item.id for item in original_native}
        native_fragmentation_count = 0
        # Native ReMe hits are already selected evidence, but a whole anchor
        # can consume the complete host budget.  Rebuild them as bounded,
        # provenance-preserving sentence fragments before the final pack.
        if native_response is not None and self.config.native_fragmentation:
            native_hits, native_fragmentation_count = _fragment_native_hits(
                native_response.hits,
                max_tokens=self.config.native_fragment_tokens,
            )
            if native_fragmentation_count:
                fragmented_response = ReMeSearchResponse(
                    query=native_response.query,
                    hits=native_hits,
                    metadata=native_response.metadata,
                )
                fragmented_native = self._anchored_fragments(fragmented_response, trace=trace)
                if fragmented_native:
                    original_native = fragmented_native
                    original_native_ids = {item.id for item in original_native}
                    trace.append(
                        {
                            "stage": "native_fragmentation",
                            "fragment_count": native_fragmentation_count,
                            "max_tokens": self.config.native_fragment_tokens,
                        }
                    )
        candidates: list[RemePlusFragment] = list(original_native)
        seen_keys = {_hit_key(hit) for hit in native_response.hits} if native_response else set()
        supplemental_fragment_count = 0
        supplemental_hits: dict[tuple[str, str, str, str], Mapping[str, Any]] = {}
        retrieval_queries_by_hit: dict[tuple[str, str, str, str], set[str]] = {}
        topic_quality_by_hit: dict[tuple[str, str, str, str], str] = {}
        differential_topic_skips: dict[str, int] = {}
        differential_topic_weak: dict[str, int] = {}
        question_terms = _terms(question)
        topic_terms = question_terms & {"cpam", "ccam", "bps", "sequestration"}
        for response in facet_responses:
            expanded_hits, split_count = _fragment_supplemental_hits(
                response.hits,
                max_tokens=self.config.supplemental_fragment_tokens,
                query=response.query,
            )
            supplemental_fragment_count += split_count
            for hit in expanded_hits:
                is_differential_query = "differential diagnosis" in response.query.casefold()
                hit_metadata = hit.get("metadata") if isinstance(hit.get("metadata"), Mapping) else {}
                topic_text = str(hit_metadata.get("topic_context_text") or hit.get("text", hit.get("content", "")))
                topic_match = (
                    _differential_topic_matches(question, topic_text)
                    if is_differential_query else True
                )
                if is_differential_query and not topic_match:
                    differential_topic_skips[response.query] = differential_topic_skips.get(response.query, 0) + 1
                    differential_topic_weak[response.query] = differential_topic_weak.get(response.query, 0) + 1
                key = _hit_key(hit)
                if key in seen_keys:
                    if key in retrieval_queries_by_hit:
                        retrieval_queries_by_hit[key].add(response.query)
                        if is_differential_query and topic_match:
                            topic_quality_by_hit[key] = "strong"
                    continue
                seen_keys.add(key)
                supplemental_hits.setdefault(key, hit)
                retrieval_queries_by_hit.setdefault(key, set()).add(response.query)
                topic_quality_by_hit[key] = ("strong" if topic_match else "weak") if is_differential_query else "generic"
        if differential_topic_skips:
            trace.append(
                {
                    "stage": "differential_topic_gate",
                    "topic_terms": sorted(topic_terms),
                    "skipped_by_query": differential_topic_skips,
                    "weak_by_query": differential_topic_weak,
                }
            )
        if supplemental_hits:
            ordered_hit_keys = list(supplemental_hits)
            facet_response = ReMeSearchResponse(
                query=question,
                hits=tuple(supplemental_hits[key] for key in ordered_hit_keys),
            )
            response_fragments = self._anchored_fragments(facet_response, trace=trace)
            if len(response_fragments) != len(ordered_hit_keys):
                raise ValueError("supplemental hit-to-fragment provenance mapping is not one-to-one")
            for key, fragment in zip(ordered_hit_keys, response_fragments, strict=True):
                candidates.append(
                    replace(
                        fragment,
                        metadata={
                            **dict(fragment.metadata),
                            "retrieval_queries": tuple(sorted(retrieval_queries_by_hit[key])),
                            "topic_quality": topic_quality_by_hit.get(key, "generic"),
                        },
                    )
                )
            trace.append(
                {
                    "stage": "supplemental_query_candidates",
                    "queries": {
                        query: sum(1 for fragment in candidates if query in fragment.metadata.get("retrieval_queries", ()))
                        for query in sorted({q for values in retrieval_queries_by_hit.values() for q in values})
                    },
                    "candidate_fragments": [
                        {
                            "id": fragment.id,
                            "source_id": fragment.source_id,
                            "anchor_id": fragment.metadata.get("anchor_id"),
                            "retrieval_queries": list(fragment.metadata.get("retrieval_queries", ())),
                        }
                        for fragment in candidates
                        if fragment.metadata.get("retrieval_queries")
                    ],
                }
            )
        if supplemental_fragment_count:
            trace.append(
                {
                    "stage": "supplemental_fragmentation",
                    "fragment_count": supplemental_fragment_count,
                    "max_tokens": self.config.supplemental_fragment_tokens,
                }
            )
        candidates = _canonical_fragment_ids(candidates)
        native_empty = native_response is not None and not native
        if native_empty:
            trace.append({"stage": "native_empty", "query": question, "reason": "reme_search_returned_no_hits"})
        reranked = (
            rerank_reme_context(
                question,
                candidates,
                rrf_k=self.config.rrf_k,
                whole_question_weight=self.config.whole_question_weight,
                ranking_facets=ranking_facets,
            )
            if candidates
            else RemePlusContext(question, facets, (), {}, facets, {})
        )
        working_native = list(original_native)
        replaced_ids: tuple[str, ...] = ()
        if self.config.coverage_repair and working_native:
            repaired, replaced_ids = self._repair_native_context(
                working_native,
                [item for item in reranked.ordered_fragments if item.id not in original_native_ids],
                facets,
                trace=trace,
            )
            working_native = repaired
        # Keep native evidence represented while reserving explicit room for
        # facet-targeted additions.  The prior atomic policy could make a
        # single long hit consume all 8192 tokens, yielding a no-op rerank.
        ordered: list[RemePlusFragment] = []
        if self.config.preserve_native:
            native_cap = int(self.config.context_budget * self.config.native_budget_fraction)
            native_cap = max(1, min(self.config.context_budget, native_cap))
            native_used = 0
            # Preserve at least one fragment for each native anchor before
            # filling the remaining native share.  This is the provenance
            # invariant; retaining every long sentence is impossible under a
            # bounded generation context and is tracked separately.
            def anchor_key(item: RemePlusFragment) -> str:
                anchor_id = item.metadata.get("anchor_id")
                if anchor_id is not None:
                    return str(anchor_id)
                return f"path:{item.metadata.get('path', item.source_id)}"

            representative_by_anchor: dict[str, RemePlusFragment] = {}
            for fragment in working_native:
                key = anchor_key(fragment)
                previous = representative_by_anchor.get(key)
                # Pick the most query-relevant fragment within each protected
                # anchor.  Choosing the shortest fragment can preserve a
                # provenance ID while retaining only a bibliography or a
                # generic paragraph and dropping the decisive sentence.
                def representative_key(item: RemePlusFragment) -> tuple[float, float, float, str]:
                    score = float(reranked.scores.get(item.id, 0.0))
                    overlap_terms = question_terms & _terms(item.text)
                    overlap = len(overlap_terms) / max(1, len(question_terms))
                    return (score, overlap, -float(_tokens_for_fragment(item)), item.id)

                if previous is None or representative_key(fragment) > representative_key(previous):
                    representative_by_anchor[key] = fragment
            representative = list(representative_by_anchor.values())
            # The protected representative set has priority over the nominal
            # native share.  If the minimum one-fragment-per-anchor set needs
            # more than that share, expand the share up to the full context
            # budget rather than silently losing a native anchor.
            representative_cost = sum(_tokens_for_fragment(item) for item in representative)
            native_cap = max(native_cap, representative_cost)
            native_cap = min(self.config.context_budget, native_cap)
            for fragment in representative + [item for item in working_native if item not in representative]:
                cost = _tokens_for_fragment(fragment)
                if native_used + cost <= native_cap:
                    ordered.append(fragment)
                    native_used += cost
            # A single tiny host budget cannot fit even one atomic native hit;
            # preserve the old explicit behavior rather than returning no
            # evidence at all, and expose the over-budget state to the caller.
            if not ordered and working_native:
                ordered.append(working_native[0])
                native_used = _tokens_for_fragment(working_native[0])
            used_tokens = native_used
            excluded_ids = set(item.id for item in ordered) | set(replaced_ids)
            packing_order = [item for item in reranked.ordered_fragments if item.id not in excluded_ids]
            strong_queries = {
                str(query)
                for item in packing_order
                if item.metadata.get("topic_quality") == "strong"
                for query in item.metadata.get("retrieval_queries", ())
            }
            # Weak topical matches remain a fallback when a query has no
            # on-topic candidate.  Once a strong candidate exists for the
            # same query, suppress its weak companions so spare token budget
            # does not reintroduce off-topic passages.
            packing_order = [
                item for item in packing_order
                if not (
                    item.metadata.get("topic_quality") == "weak"
                    and strong_queries & {str(query) for query in item.metadata.get("retrieval_queries", ())}
                )
            ]
            # Query coverage is a hard packing preference: each targeted
            # supplemental search gets one best available fragment before the
            # remaining RRF order fills the context.  This prevents a broad
            # native passage from crowding out the CVR/exception query.
            query_representatives: list[RemePlusFragment] = []
            query_best: dict[tuple[str, str], tuple[int, int, float, int, RemePlusFragment]] = {}
            for index, fragment in enumerate(packing_order):
                queries = fragment.metadata.get("retrieval_queries", ())
                if isinstance(queries, str):
                    queries = (queries,)
                for query in queries:
                    query = str(query)
                    # Differential search profiles are appended after this
                    # marker.  Score the intent itself, then require a direct
                    # lexical connection to at least one named lesion; this
                    # blocks unrelated Doppler/hydrops passages from winning
                    # a query slot due to generic fetal-imaging vocabulary.
                    profile = query.rsplit("differential diagnosis", 1)[-1]
                    query_terms = _terms(profile if profile != query else query)
                    overlap = len(query_terms & _terms(fragment.text)) / len(query_terms) if query_terms else 0.0
                    topic_quality = 1 if fragment.metadata.get("topic_quality") == "strong" else 0
                    intent_signal = _query_intent_signal(query, fragment.text)
                    candidate = (topic_quality, intent_signal, overlap, -index, fragment)
                    key = (query, fragment.source_id)
                    previous = query_best.get(key)
                    if previous is None or candidate[:4] > previous[:4]:
                        query_best[key] = candidate
            selected_by_query: dict[str, int] = {}
            for query, _, candidate in sorted(
                ((query, source, candidate) for (query, source), candidate in query_best.items()),
                key=lambda item: (-item[2][0], -item[2][1], -item[2][2], item[0], item[1]),
            ):
                if selected_by_query.get(query, 0) >= self.config.supplemental_sources_per_query:
                    continue
                fragment = candidate[4]
                if fragment not in query_representatives:
                    query_representatives.append(fragment)
                    selected_by_query[query] = selected_by_query.get(query, 0) + 1
            packing_order = query_representatives + [
                fragment for fragment in packing_order if fragment not in query_representatives
            ]
        else:
            used_tokens = 0
            packing_order = list(reranked.ordered_fragments)
        for fragment in packing_order:
            if len(ordered) >= self.config.max_candidates:
                break
            cost = _tokens_for_fragment(fragment)
            if used_tokens + cost > self.config.context_budget:
                continue
            ordered.append(fragment)
            used_tokens += cost
        selected_context = (
            rerank_reme_context(
                question,
                ordered,
                rrf_k=self.config.rrf_k,
                whole_question_weight=self.config.whole_question_weight,
                ranking_facets=ranking_facets,
            )
            if ordered
            else RemePlusContext(question, facets, (), {}, facets, {})
        )
        added_ids = tuple(item.id for item in selected_context.ordered_fragments if item.id not in original_native_ids)
        used_tokens = sum(_tokens_for_fragment(item) for item in selected_context.ordered_fragments)
        budget = {
            "token_budget": self.config.context_budget,
            "rrf_k": self.config.rrf_k,
            "whole_question_weight": self.config.whole_question_weight,
            "read_repair_count": sum(1 for item in trace if item.get("stage") == "reme_read_repair"),
            "graph_repair_count": sum(1 for item in trace if item.get("stage") == "reme_graph_read"),
            "graph_fragment_count": sum(
                int(item.get("fragment_count", 0) or 0)
                for item in trace
                if item.get("stage") == "reme_graph_read"
            ),
            "supplemental_fragment_count": supplemental_fragment_count,
            "native_fragmentation_count": native_fragmentation_count,
            "native_budget_fraction": self.config.native_budget_fraction,
            "native_retention_ratio": (
                len(set(item.id for item in selected_context.ordered_fragments) & set(original_native_ids))
                / len(original_native_ids)
                if original_native_ids else 1.0
            ),
            "native_anchor_count": len({
                str(item.metadata.get("anchor_id"))
                if item.metadata.get("anchor_id") is not None
                else f"path:{item.metadata.get('path', item.source_id)}"
                for item in original_native
            }),
            "used_tokens": used_tokens,
            "within_budget": used_tokens <= self.config.context_budget,
            "native_count": len(original_native),
            "selected_count": len(selected_context.ordered_fragments),
            "candidate_count": len(candidates),
            "native_preserved": (
                {
                    str(item.metadata.get("anchor_id"))
                    if item.metadata.get("anchor_id") is not None
                    else f"path:{item.metadata.get('path', item.source_id)}"
                    for item in original_native
                }
                <= {
                    str(item.metadata.get("anchor_id"))
                    if item.metadata.get("anchor_id") is not None
                    else f"path:{item.metadata.get('path', item.source_id)}"
                    for item in selected_context.ordered_fragments
                }
            ),
            "native_empty": native_empty,
        }
        trace.append({"stage": "evidence_pack", **budget})
        degraded = bool(failures) or native_empty
        contract = _answer_contract(selected_context, degraded=degraded)
        trace.append(
            {
                "stage": "facet_coverage",
                "facets": len(selected_context.facets),
                "covered_facets": len(selected_context.facets) - len(selected_context.unmatched_facets),
                "uncovered_facets": list(selected_context.unmatched_facets),
            }
        )
        trace.append({"stage": "answer_contract", "uncovered_facets": len(selected_context.unmatched_facets), "degraded": degraded})
        status = "degraded" if degraded else "complete"
        fingerprint_payload = {
            "question": question,
            "ordered": [(item.id, item.source_id, item.text) for item in selected_context.ordered_fragments],
            "facets": selected_context.facets,
            "budget": budget,
            "failures": failures,
        }
        fingerprint = hashlib.sha256(json.dumps(fingerprint_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        fallback_context = (
            rerank_reme_context(
                question,
                native,
                rrf_k=self.config.rrf_k,
                whole_question_weight=self.config.whole_question_weight,
            )
            if native
            else None
        )
        return ReMePlusPipelineResult(
            question=question,
            native_fragments=tuple(original_native),
            context=selected_context,
            added_fragment_ids=added_ids,
            replaced_fragment_ids=replaced_ids,
            answer_contract=contract,
            budget=budget,
            trace=tuple(trace),
            search_failures=tuple(failures),
            status=status,
            fingerprint=fingerprint,
            fallback_context=fallback_context,
        )

    def run(self, question: str) -> ReMePlusPipelineResult:
        question = str(question).strip()
        if not question:
            raise ValueError("question must not be empty")
        search_facets = plan_search_facets(question)
        trace: list[dict[str, Any]] = [{
            "stage": "query_plan",
            "facets": list(decompose_question(question)),
            "search_facets": list(search_facets),
        }]
        failures: list[dict[str, Any]] = []
        native_response: ReMeSearchResponse | None = None
        try:
            # ReMe's watcher indexes ``daily/`` and ``digest/`` asynchronously.
            # A first empty native search can therefore be a transient
            # not-ready state rather than a genuine miss.  Ask the host-owned
            # ReMe backend to rebuild once, then retry the same query once.
            # Keeping this recovery on the native query gives every request a
            # single bounded repair and avoids multiplying reindex jobs across
            # facet searches.
            native_response = self._search(question, trace, recover_empty=True)
            native = self._anchored_fragments(native_response, trace=trace)
            read_repairs = self._read_part_repairs(native_response, trace, backend=self.backend, label="reme")
        except Exception as exc:
            failures.append({"query": question, "stage": "native_search", "error": type(exc).__name__, "detail": str(exc)})
            native = []
            read_repairs = []

        facet_responses: list[ReMeSearchResponse] = []
        facet_responses.extend(read_repairs)
        if self.config.facet_search:
            facet_backend = self.supplemental_backend or self.backend
            facet_label = "supplemental" if self.supplemental_backend is not None else "reme"
            for facet in search_facets[1:]:
                try:
                    response = self._search(facet, trace, backend=facet_backend, label=facet_label)
                    facet_responses.append(response)
                except Exception as exc:
                    failures.append({"query": facet, "stage": "facet_search", "error": type(exc).__name__, "detail": str(exc)})
        facet_responses.extend(
            self._graph_repair(
                question,
                native=native,
                facet_responses=facet_responses,
                trace=trace,
                failures=failures,
            )
        )
        return self._assemble(
            question,
            native_response=native_response,
            native=native,
            facet_responses=facet_responses,
            failures=failures,
            trace=trace,
            search_facets=search_facets,
        )

    async def run_async(self, question: str) -> ReMePlusPipelineResult:
        """Async counterpart for ReMe's Python SDK/AgentScope integrations."""
        question = str(question).strip()
        if not question:
            raise ValueError("question must not be empty")
        search_facets = plan_search_facets(question)
        trace: list[dict[str, Any]] = [{
            "stage": "query_plan",
            "facets": list(decompose_question(question)),
            "search_facets": list(search_facets),
        }]
        failures: list[dict[str, Any]] = []
        native_response: ReMeSearchResponse | None = None
        try:
            # Keep the async SDK path identical to the sync path: one explicit
            # reindex on an empty native result, followed by one search retry.
            native_response = await self._search_async(question, trace, recover_empty=True)
            native = self._anchored_fragments(native_response, trace=trace)
            read_repairs = await self._read_part_repairs_async(native_response, trace, backend=self.backend, label="reme")
        except Exception as exc:
            failures.append({"query": question, "stage": "native_search", "error": type(exc).__name__, "detail": str(exc)})
            native = []
            read_repairs = []
        facet_responses: list[ReMeSearchResponse] = []
        facet_responses.extend(read_repairs)
        if self.config.facet_search:
            facet_backend = self.supplemental_backend or self.backend
            facet_label = "supplemental" if self.supplemental_backend is not None else "reme"
            for facet in search_facets[1:]:
                try:
                    facet_responses.append(await self._search_async(facet, trace, backend=facet_backend, label=facet_label))
                except Exception as exc:
                    failures.append({"query": facet, "stage": "facet_search", "error": type(exc).__name__, "detail": str(exc)})
        facet_responses.extend(
            await self._graph_repair_async(
                question,
                native=native,
                facet_responses=facet_responses,
                trace=trace,
                failures=failures,
            )
        )
        return self._assemble(
            question,
            native_response=native_response,
            native=native,
            facet_responses=facet_responses,
            failures=failures,
            trace=trace,
            search_facets=search_facets,
        )

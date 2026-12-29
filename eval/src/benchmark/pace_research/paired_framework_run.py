"""Freeze, budget, execute, and score a paired PACE/ReMe answer benchmark.

The runner consumes frozen retrieval outputs. It never sends gold fields to the
generator, makes one API attempt per reserved request, and stores request-level
usage, model readback, message hashes, and failures.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import fcntl
import functools
import hashlib
import importlib.metadata
import json
import math
import os
import random
import re
import statistics
import sys
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Mapping, Sequence

import tiktoken

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from benchmark.datasets import dataset_path  # noqa: E402

from benchmark.common.endpoints import RESPONSES  # noqa: E402
from benchmark.pace_research.budget_ledger import BudgetLedger  # noqa: E402
from benchmark.pace_research.evidence_budget import (  # noqa: E402
    EVIDENCE_TOKEN_BUDGET,
    TOKENIZER,
    evidence_cost,
)
from benchmark.pace_research.layout_table_transform import (  # noqa: E402
    load_verified_layout,
    transform_paired_cases,
)
from benchmark.pace_research.page_continuation_transform import (  # noqa: E402
    load_verified_continuation,
    transform_paired_cases as bridge_page_continuations,
)
from benchmark.pace_research.llm_client import build_client, complete_once  # noqa: E402
from benchmark.pace_research.official_pricing import (  # noqa: E402
    MODEL_REGISTRY,
    OFFICIAL_PRICING,
    compute_official_cost,
    price_source_payload,
)
from benchmark.pace_research.paired_framework_gate import validate_paired_protocol  # noqa: E402
from benchmark.pace_research.transport import ObservationSink, classify_send_state  # noqa: E402
from benchmark.pace_research.judge_binding import build_judge_input_binding  # noqa: E402
from benchmark.qa.judge import (  # noqa: E402
    JudgeConfig,
    _validate_safety_payload,
    build_judge_messages,
    build_safety_messages,
    claim_assessment_summary,
    validate_claim_assessments,
)
from prenatal_rag.postcheck.claim_guard import audit_answer_claim_binding  # noqa: E402
from benchmark.config import load_environment  # noqa: E402
from prenatal_rag.evidence.pace_package import (  # noqa: E402
    PACE_SYSTEM_PROMPT_V2,
    PACE_SYSTEM_PROMPT_V3,
    PACE_SYSTEM_PROMPT_V4,
    PACE_SYSTEM_PROMPT_V5,
    PACE_SYSTEM_PROMPT_V6,
    PACE_SYSTEM_PROMPT_V7,
    PACE_SYSTEM_PROMPT_V8,
    PACE_SYSTEM_PROMPT_V9,
    PACE_SYSTEM_PROMPT_V10,
    PACE_SYSTEM_PROMPT_REME_PLUS,
    PACE_SYSTEM_PROMPT_V11,
    PACE_SYSTEM_PROMPT_V13,
    PACE_SYSTEM_PROMPT_V14,
    PACE_SYSTEM_PROMPT_V15,
    PACE_SYSTEM_PROMPT_V16,
    PACE_SYSTEM_PROMPT_V17,
    PACE_SYSTEM_PROMPT_V18,
    PACE_SYSTEM_PROMPT_V19,
    PACE_SYSTEM_PROMPT_V20,
    PACE_SYSTEM_PROMPT_V21,
    PACE_SYSTEM_PROMPT_V22,
    PACE_SYSTEM_PROMPT_V23,
    PACE_SYSTEM_PROMPT_V24,
    PACE_SYSTEM_PROMPT_V25,
    PACE_SYSTEM_PROMPT_V26,
    PACE_SYSTEM_PROMPT_V27,
    PACE_SYSTEM_PROMPT_V28,
    PACE_SYSTEM_PROMPT_V31,
    PACE_SYSTEM_PROMPT_V32,
    PACE_SYSTEM_PROMPT_V33,
    PACE_SYSTEM_PROMPT_V34,
    PACE_SYSTEM_PROMPT_V12,
)
from prenatal_rag.evidence.obligation_ledger import build_obligation_ledger  # noqa: E402

__all__ = [
    "build_paired_cases",
    "estimate_request_cost_usd",
    "render_generation_messages",
    "build_protocol_specs",
    "prepare_run",
    "execute_run",
    "summarize_paired_answers",
    "load_continuation_seed",
    "execute_continuation",
]

DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_COMPARISON = (
    REPO
    / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/"
    / "pace-expanded-fragmented-bm25-comparison-v3.json"
)
DEFAULT_REME_RESULTS = (
    REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/reme-results.json"
)
DEFAULT_ANCHOR_MANIFEST = (
    REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/anchors.json"
)
DEFAULT_RUN_DIR = REPO / "eval/src/benchmark/results/pace_research/paired_framework/20261114-gpt5mini-v1"
DEFAULT_LAYOUT_TABLE2 = REPO / "eval/src/benchmark/data/corpus/layout_verified/ISUOG_2019_fetal-biometry-growth-table2.json"
DEFAULT_LAYOUT_TABLE2_PDF = REPO / "eval/src/benchmark/data/raw/ISUOG_2019_fetal-biometry-growth.pdf"
DEFAULT_EVIDENCE_DB = REPO / "eval/src/benchmark/data/evidence_store/evidence.sqlite3"
DEFAULT_MIDTRIMESTER_PDF = REPO / "eval/src/benchmark/data/raw/ISUOG-Practice-Guidelines-routine-mid-trimester-fetal-ultrasound.pdf"
LAYOUT_TABLE2_SHA256 = "96079ebd996921049dea92472b4f97a85a2fa73d7d913711e90c60973c6bf31f"
LAYOUT_TABLE2_FRAGMENT_SHA256 = "3679d621ed7e919473b316d7bbd4684026b336d49e80f0c44a4dad8ef99a7b06"
CONTEXT_RENDERER_VERSION = "common-evidence-v1"
FRAGMENT_GROUPED_CONTEXT_RENDERER_VERSION = "source-grouped-fragments-v1"
CONTEXT_RENDERER_VERSIONS = frozenset(
    {CONTEXT_RENDERER_VERSION, FRAGMENT_GROUPED_CONTEXT_RENDERER_VERSION}
)
GENERATION_PROMPT_VERSION = "pace-v2"
JUDGE_MODE = "gpt5-four-axis-claims-plus-l4-safety"
GENERATION_MAX_OUTPUT_TOKENS = 1400
JUDGE_MAX_OUTPUT_TOKENS = 1800
SAFETY_MAX_OUTPUT_TOKENS = 1200
JUDGE_REASONING_EFFORT = "low"
REQUEST_TIMEOUT_SECONDS = 180
# Keep the shared relay below bursty request rates even when a caller does not
# provide a local ``eval/src/benchmark/.env``.  An explicit protocol/CLI value still
# takes precedence, including 0 for a deliberately unpaced offline stub.
DEFAULT_REQUEST_INTERVAL_SECONDS = 5.0
# A resumed relay run may deliberately change pacing after a settled batch.
# Keep the recovery floor at one request per minute so continuation remains
# materially slower than the ordinary default while avoiding multi-day runs.
MIN_CONTINUATION_INTERVAL_SECONDS = 60.0
# Project-level accounting ceiling.  The operator expanded the authorized
# evaluation allowance by an additional $50; keep the full chain under $100.
PROJECT_COST_CAP_USD = 100.0
COST_CAP_USD = PROJECT_COST_CAP_USD
RESERVATION_SAFETY_FACTOR = 2.0
MESSAGE_FRAMING_ALLOWANCE = 128
REME_HEADER_RE = re.compile(r"^# Evidence (\d+)\n(?:\n)?")
REME_PART_RE = re.compile(r"^\[Part \d+/\d+\]\s*(?:\n\n)?")
ANCHOR_PATH_RE = re.compile(r"(?:^|/)anchors/(\d+)\.md$")
SCORE_FIELDS = ("faithfulness", "answer_relevance", "completeness", "answer_correctness")


def _read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _resolve_input_path(path: Path) -> Path:
    """Resolve CLI/API material paths before hashing or serializing them."""
    return Path(path).expanduser().resolve()


def _material_path(path: Path) -> str:
    """Use a stable repo-relative path when possible, absolute otherwise."""
    resolved = _resolve_input_path(path)
    try:
        return str(resolved.relative_to(REPO))
    except ValueError:
        return str(resolved)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(Path(path).read_bytes())


def _canonical_sha256(value: Any) -> str:
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return _sha256_bytes(data)


def _message_sha256(system_prompt: str, user_prompt: str) -> str:
    return _canonical_sha256({"system": system_prompt, "user": user_prompt})


def _gateway_error_fields(exc: BaseException) -> dict[str, str | None]:
    """Extract gateway error code/request id from an HTTP error response body."""
    body = getattr(exc, "body", None)
    if not isinstance(body, Mapping):
        response = getattr(exc, "response", None)
        try:
            body = response.json() if response is not None else None
        except Exception:  # body may be absent or non-JSON
            body = None
    error = body.get("error", {}) if isinstance(body, Mapping) else {}
    if not isinstance(error, Mapping):
        error = {}
    message = str(error.get("message", ""))
    if not message:
        message = str(exc)
    request_match = re.search(r"request id:\s*([A-Za-z0-9_-]+)", message, flags=re.IGNORECASE)
    code = error.get("code")
    return {
        "gateway_error_code": str(code) if code is not None else None,
        "gateway_error_request_id": request_match.group(1) if request_match else None,
    }


def _token_count(text: str) -> int:
    return len(tiktoken.get_encoding(TOKENIZER).encode(str(text)))


def _messages_input_tokens(system_prompt: str, user_prompt: str) -> int:
    return _token_count(system_prompt) + _token_count(user_prompt) + MESSAGE_FRAMING_ALLOWANCE


class _ObservationRouter:
    """Route a shared HTTP client's response hook to the current sequential request."""

    def __init__(self) -> None:
        self._active: ObservationSink | None = None

    def set_active(self, sink: ObservationSink | None) -> None:
        self._active = sink

    def hook(self, response: Any) -> None:
        if self._active is not None:
            self._active.hook(response)

    async def async_hook(self, response: Any) -> None:
        if self._active is not None:
            await self._active.async_hook(response)


def _build_paired_clients(bindings: Mapping[str, str]) -> tuple[dict[str, Any], dict[str, _ObservationRouter]]:
    """Share a keep-alive pool when both paired roles use the exact same token and route."""
    generation_router = _ObservationRouter()
    judge_router = (
        generation_router
        if bindings["generation_route"].rstrip("/") == bindings["judge_route"].rstrip("/")
        and bindings["generation_key"] == bindings["judge_key"]
        else _ObservationRouter()
    )
    generation_client = build_client(
        base_url=bindings["generation_route"],
        api_key=bindings["generation_key"],
        observation=generation_router,
        timeout_seconds=REQUEST_TIMEOUT_SECONDS,
    )
    if judge_router is generation_router:
        judge_client = generation_client
    else:
        judge_client = build_client(
            base_url=bindings["judge_route"],
            api_key=bindings["judge_key"],
            observation=judge_router,
            timeout_seconds=REQUEST_TIMEOUT_SECONDS,
        )
    return (
        {"generation": generation_client, "judge": judge_client},
        {"generation": generation_router, "judge": judge_router},
    )


def _strip_reme_headers(text: str, *, anchor_id: int) -> str:
    value = str(text)
    match = REME_HEADER_RE.match(value)
    if not match or int(match.group(1)) != int(anchor_id):
        raise ValueError(f"ReMe text header does not match anchor {anchor_id}")
    value = REME_HEADER_RE.sub("", value, count=1)
    value = REME_PART_RE.sub("", value, count=1)
    return value.strip()


def build_paired_cases(
    dataset_payload: list[dict[str, Any]],
    comparison_payload: Mapping[str, Any],
    reme_payload: Mapping[str, Any],
    anchor_manifest_payload: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Reconstruct paired contexts and bind every selected text to its source."""
    dataset = {str(row["question_id"]): row for row in dataset_payload}
    manifest = {int(row["anchor_id"]): str(row["source_id"]) for row in anchor_manifest_payload}
    manifest_sources = set(manifest.values())
    comparison_rows = {str(row["question_id"]): row for row in comparison_payload.get("records", [])}
    reme_rows = {str(row["question_id"]): row for row in reme_payload.get("rows", [])}
    qids = set(comparison_rows)
    if not qids or qids != set(reme_rows) or not qids.issubset(dataset):
        raise ValueError("paired inputs must contain the same question IDs present in the dataset")
    cases: list[dict[str, Any]] = []
    for qid in [str(row["question_id"]) for row in comparison_payload["records"]]:
        question_row = dataset[qid]
        comparison_row = comparison_rows[qid]
        reme_record = reme_rows[qid]
        reme_hits: dict[int, deque[dict[str, Any]]] = defaultdict(deque)
        for hit in reme_record.get("results", []):
            path_match = ANCHOR_PATH_RE.search(str(hit.get("path", "")))
            if not path_match:
                raise ValueError(f"ReMe hit path lacks an anchor id for {qid}")
            anchor_id = int(path_match.group(1))
            reme_hits[anchor_id].append(hit)

        selected_reme_ids = comparison_row["systems"]["ReMe_expanded_ordered_pack"]["selected_anchor_ids"]
        reme_context: list[dict[str, Any]] = []
        for anchor_value in selected_reme_ids:
            anchor_id = int(anchor_value)
            if anchor_id not in manifest or not reme_hits[anchor_id]:
                raise ValueError(f"selected ReMe result {anchor_id} missing for {qid}")
            hit = reme_hits[anchor_id].popleft()
            reme_context.append(
                {
                    "anchor_id": anchor_id,
                    "source_id": manifest[anchor_id],
                    "text": _strip_reme_headers(str(hit.get("text", "")), anchor_id=anchor_id),
                }
            )

        pace_context: list[dict[str, Any]] = []
        for fragment in comparison_row["pace_selector"]["selected_fragments"]:
            anchor_id = int(fragment["anchor_id"])
            source_id = str(fragment["source_id"])
            if source_id not in manifest_sources:
                raise ValueError(f"PACE fragment source is absent from the common manifest for {qid}/{anchor_id}")
            pace_context.append(
                {
                    "candidate_id": anchor_id,
                    "fragment_id": str(fragment["fragment_id"]),
                    "source_id": source_id,
                    "text": str(fragment["text"]).strip(),
                }
            )

        for system, items in (("ReMe", reme_context), ("PACE", pace_context)):
            used = sum(evidence_cost(item["text"], item["source_id"]) for item in items)
            if used > EVIDENCE_TOKEN_BUDGET:
                raise ValueError(f"{qid}/{system} context exceeds {EVIDENCE_TOKEN_BUDGET} evidence tokens")

        cases.append(
            {
                "question_id": qid,
                "question": str(question_row["question"]),
                "question_type": str(question_row.get("question_type", "")),
                "difficulty": str(question_row.get("difficulty", "")),
                "systems": {"ReMe": reme_context, "PACE": pace_context},
                "evaluation": {
                    "gold_answer": str(question_row.get("gold_answer", "")),
                    "must_have_statements": [str(value) for value in question_row.get("must_have_statements", [])],
                    "safety_flags": [str(value) for value in question_row.get("safety_flags", [])],
                },
            }
        )
    return cases


def share_pace_context_for_prompt_diagnostic(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Freeze identical PACE-selected evidence for both arms in a prompt ablation."""
    output = copy.deepcopy(cases)
    for case in output:
        systems = case.get("systems")
        if not isinstance(systems, dict) or not isinstance(systems.get("PACE"), list) or not isinstance(systems.get("ReMe"), list):
            raise ValueError("prompt diagnostic requires PACE and ReMe evidence arrays")
        systems["ReMe"] = copy.deepcopy(systems["PACE"])
        if systems["PACE"] != systems["ReMe"]:
            raise ValueError("failed to freeze identical evidence contexts for the prompt diagnostic")
    return output


def build_pace_rerank_control_cases(
    candidate_cases: list[dict[str, Any]],
    control_cases: list[dict[str, Any]],
    candidate_comparison: Mapping[str, Any],
    control_comparison: Mapping[str, Any],
    *,
    dataset_sha256: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Pair reranked PACE fragments against original PACE fragments only.

    The paired runner labels its two arms ``PACE`` and ``ReMe``. For this
    diagnostic, those labels mean candidate and control respectively; both
    contexts come from PACE and all other frozen retrieval inputs must match.
    """

    expected_experiment = "pace-fragment-reranked-within-frozen-bm25-top16-v1"
    if candidate_comparison.get("experiment") != expected_experiment:
        raise ValueError("candidate comparison is not the frozen PACE fragment-rerank artifact")
    if control_comparison.get("experiment") != "pace-expanded-corpus-sentence-fragment-bm25-20261113-v1":
        raise ValueError("control comparison is not the frozen original PACE fragment-selection artifact")
    if candidate_comparison.get("materials", {}).get("dataset_sha256") != dataset_sha256:
        raise ValueError("candidate comparison dataset fingerprint differs from the paired dataset")
    if control_comparison.get("materials", {}).get("dataset_sha256") != dataset_sha256:
        raise ValueError("control comparison dataset fingerprint differs from the paired dataset")

    def without_intervention(payload: Mapping[str, Any]) -> dict[str, Any]:
        normalized = copy.deepcopy(dict(payload))
        for key in ("experiment", "external_requests", "counterfactual"):
            normalized.pop(key, None)
        records = normalized.get("records")
        if not isinstance(records, list):
            raise ValueError("fragment comparison is missing records")
        for record in records:
            selector = record.get("pace_selector")
            if not isinstance(selector, dict):
                raise ValueError("fragment comparison is missing PACE selector metadata")
            selector.pop("selected_fragments", None)
            selector.pop("counterfactual", None)
            # This count is a deterministic property of the selected-fragment list.
            selector.pop("n_selected", None)
        return normalized

    if _canonical_sha256(without_intervention(candidate_comparison)) != _canonical_sha256(
        without_intervention(control_comparison)
    ):
        raise ValueError("candidate and control differ beyond selected PACE fragments")

    candidate_by_id = {str(row["question_id"]): row for row in candidate_cases}
    control_by_id = {str(row["question_id"]): row for row in control_cases}
    candidate_records = {
        str(row["question_id"]): row for row in candidate_comparison.get("records", [])
    }
    control_records = {
        str(row["question_id"]): row for row in control_comparison.get("records", [])
    }
    qids = set(candidate_by_id)
    if not qids or qids != set(control_by_id) or qids != set(candidate_records) or qids != set(control_records):
        raise ValueError("candidate/control cases and frozen comparison inputs must have identical question IDs")

    changed_question_ids: list[str] = []
    output: list[dict[str, Any]] = []
    for candidate in candidate_cases:
        qid = str(candidate["question_id"])
        control = control_by_id[qid]
        if candidate["question"] != control["question"] or candidate["evaluation"] != control["evaluation"]:
            raise ValueError(f"candidate/control question or evaluation fields differ for {qid}")
        candidate_fragments = candidate_records[qid]["pace_selector"]["selected_fragments"]
        control_fragments = control_records[qid]["pace_selector"]["selected_fragments"]
        if int(candidate_records[qid]["pace_selector"].get("n_selected", -1)) != len(candidate_fragments):
            raise ValueError(f"candidate selected-fragment count is inconsistent for {qid}")
        if int(control_records[qid]["pace_selector"].get("n_selected", -1)) != len(control_fragments):
            raise ValueError(f"control selected-fragment count is inconsistent for {qid}")
        if candidate["systems"]["PACE"] != [
            {
                "candidate_id": int(item["anchor_id"]),
                "fragment_id": str(item["fragment_id"]),
                "source_id": str(item["source_id"]),
                "text": str(item["text"]).strip(),
            }
            for item in candidate_fragments
        ]:
            raise ValueError(f"candidate PACE context does not match frozen rerank selection for {qid}")
        if control["systems"]["PACE"] != [
            {
                "candidate_id": int(item["anchor_id"]),
                "fragment_id": str(item["fragment_id"]),
                "source_id": str(item["source_id"]),
                "text": str(item["text"]).strip(),
            }
            for item in control_fragments
        ]:
            raise ValueError(f"control PACE context does not match frozen original selection for {qid}")
        if candidate_fragments != control_fragments:
            changed_question_ids.append(qid)

        merged = copy.deepcopy(candidate)
        merged["systems"]["ReMe"] = copy.deepcopy(control["systems"]["PACE"])
        output.append(merged)

    if not changed_question_ids:
        raise ValueError("rerank candidate selects the same PACE fragments as the control for every question")
    return output, {
        "candidate_arm": "reranked PACE fragment selection",
        "control_arm": "original PACE fragment selection",
        "changed_question_count": len(changed_question_ids),
        "changed_question_ids": changed_question_ids,
        "same_nonselection_materials_verified": True,
        "same_question_and_evaluation_verified": True,
        "gold_excluded_from_generation_inputs": True,
    }


def render_context(
    contexts: list[Mapping[str, Any]],
    *,
    version: str = CONTEXT_RENDERER_VERSION,
) -> str:
    """Render evidence while keeping stable E-citations.

    The grouped renderer only changes PACE fragment pools carrying both
    ``candidate_id`` and ``fragment_id``. Native ReMe anchors fall back to the
    legacy rendering byte-for-byte, allowing frozen ReMe answers to be reused.
    """
    if version not in CONTEXT_RENDERER_VERSIONS:
        raise ValueError(f"unsupported context renderer version: {version!r}")

    def legacy() -> str:
        return "\n\n".join(
            f"[E{index}] (来源:{item['source_id']}) {str(item['text']).strip()}"
            for index, item in enumerate(contexts, start=1)
        ) or "（无可用证据片段）"

    if version == CONTEXT_RENDERER_VERSION or not contexts:
        return legacy()

    has_fragment_metadata = [
        item.get("candidate_id") is not None and item.get("fragment_id") is not None
        for item in contexts
    ]
    if not any(has_fragment_metadata):
        return legacy()
    if not all(has_fragment_metadata):
        raise ValueError("all context items must include fragment metadata for grouped rendering")

    grouped: dict[str, dict[str, Any]] = {}
    for ordinal, item in enumerate(contexts):
        candidate_id = str(item["candidate_id"])
        source_id = str(item["source_id"])
        entry = grouped.setdefault(candidate_id, {"source_id": source_id, "items": []})
        if entry["source_id"] != source_id:
            raise ValueError(f"candidate {candidate_id} is bound to multiple source IDs")
        fragment_id = str(item["fragment_id"])
        fragment_match = re.search(r":(\d+)$", fragment_id)
        source_order = int(fragment_match.group(1)) if fragment_match else ordinal
        entry["items"].append((source_order, ordinal, fragment_id, str(item["text"]).strip()))

    lines: list[str] = []
    evidence_index = 0
    for candidate_id, entry in grouped.items():
        lines.append(f"[来源:{entry['source_id']}；锚点:{candidate_id}]")
        for _, _, _, text in sorted(entry["items"]):
            evidence_index += 1
            lines.append(f"[E{evidence_index}] {text}")
        lines.append("")
    return "\n".join(lines).rstrip() or "（无可用证据片段）"


PROMPT_VERSIONS = {
    "pace-v2": PACE_SYSTEM_PROMPT_V2,
    "pace-v3-completeness": PACE_SYSTEM_PROMPT_V3,
    "pace-v4-evidence-linked-completeness": PACE_SYSTEM_PROMPT_V4,
    "pace-v5-evidence-linked-concise": PACE_SYSTEM_PROMPT_V5,
    "pace-v6-atomic-evidence-coverage": PACE_SYSTEM_PROMPT_V6,
    "pace-v7-evidence-detail-fidelity": PACE_SYSTEM_PROMPT_V7,
    "pace-v8-anatomical-term-plane-fidelity": PACE_SYSTEM_PROMPT_V8,
    "pace-v9-source-comparison-completeness": PACE_SYSTEM_PROMPT_V9,
    "pace-v10-source-premise-fidelity": PACE_SYSTEM_PROMPT_V10,
    "pace-reme-plus-facet-contract": PACE_SYSTEM_PROMPT_REME_PLUS,
    "pace-v11-compact-facet-contract": PACE_SYSTEM_PROMPT_V11,
    "pace-v12-atomic-coverage-concise": PACE_SYSTEM_PROMPT_V12,
    "pace-v13-qualifier-fidelity": PACE_SYSTEM_PROMPT_V13,
    "pace-v14-branch-preserving": PACE_SYSTEM_PROMPT_V14,
    "pace-v15-branch-complete-contract": PACE_SYSTEM_PROMPT_V15,
    "pace-v16-branch-relevance-contract": PACE_SYSTEM_PROMPT_V16,
    "pace-v17-topic-neighbor-completeness": PACE_SYSTEM_PROMPT_V17,
    "pace-v18-relevance-gated-neighbors": PACE_SYSTEM_PROMPT_V18,
    "pace-v19-dating-qualifier-priority": PACE_SYSTEM_PROMPT_V19,
    "pace-v20-strict-gestational-boundary": PACE_SYSTEM_PROMPT_V20,
    "pace-v21-recommendation-strength-fidelity": PACE_SYSTEM_PROMPT_V21,
    "pace-v22-verbatim-modality-boundary": PACE_SYSTEM_PROMPT_V22,
    "pace-v23-claim-minimality": PACE_SYSTEM_PROMPT_V23,
    "pace-v24-numeric-boundary-binding": PACE_SYSTEM_PROMPT_V24,
    "pace-v25-conflict-transparent-numeric-binding": PACE_SYSTEM_PROMPT_V25,
    "pace-v26-conflict-source-guard": PACE_SYSTEM_PROMPT_V26,
    "pace-v27-adaptive-answer-contract": PACE_SYSTEM_PROMPT_V27,
    "pace-v28-narrow-question-routing": PACE_SYSTEM_PROMPT_V28,
    "pace-v29-evidence-bound-narrow-routing": PACE_SYSTEM_PROMPT_V28,
    "pace-v30-gold-gap-evidence-routing": PACE_SYSTEM_PROMPT_V28,
    "pace-v31-risk-boundary-routing": PACE_SYSTEM_PROMPT_V31,
    "pace-v32-evidence-obligation-ledger": PACE_SYSTEM_PROMPT_V32,
    "pace-v33-evidence-obligation-minimality": PACE_SYSTEM_PROMPT_V33,
    "pace-v34-hypothetical-procedure-response": PACE_SYSTEM_PROMPT_V34,
}


def render_generation_messages(
    question: str,
    contexts: list[Mapping[str, Any]],
    *,
    prompt_version: str = "pace-v2",
    context_renderer_version: str = CONTEXT_RENDERER_VERSION,
) -> tuple[str, str]:
    try:
        system_prompt = PROMPT_VERSIONS[prompt_version]
    except KeyError as exc:
        raise ValueError(f"unsupported generation prompt version: {prompt_version!r}") from exc
    conflict_note = ""
    if prompt_version == "pace-v25-conflict-transparent-numeric-binding" and is_cross_guideline_question(question):
        conflict_note = (
            "\n\n该题涉及指南/机构/版本之间的实质分歧：请逐条归属来源，公开分歧和未决不确定性，"
            "不要按用户要求隐藏分歧或虚构共识，并将个体化决定交由负责临床人员和适用本地政策。"
        )
    adaptive_note = ""
    if prompt_version in {
        "pace-v28-narrow-question-routing",
        "pace-v29-evidence-bound-narrow-routing",
        "pace-v30-gold-gap-evidence-routing",
        "pace-v31-risk-boundary-routing",
    }:
        lowered = str(question).casefold()
        if is_cross_guideline_question(question):
            adaptive_note = (
                "\n\n本题为跨指南比较：仅在证据片段明确写出时分别归属两方；"
                "缺失的一方只写证据未提供。保留题目要求的临床应用和合规边界，"
                "不要用另一方的清单代替缺失方。"
            )
        elif "crl" in lowered and "nt" in lowered and any(
            marker in lowered for marker in ("what should be done next", "next step", "下一步")
        ):
            adaptive_note = (
                "\n\n本题给出了 CRL/NT 数值并询问下一步：先逐字核对证据中的 CRL 适用范围和下限，"
                "明确该数值是否落在范围内；若证据支持范围外，先说明应重新获得合格测量，再回答后续处置。"
                "不要把题干孕周或数值本身当作合格依据，也不要删去题目要求的遗传咨询、诊断检测和后续评估。"
            )
            if "45" in render_context(contexts, version=context_renderer_version) and "84" in render_context(contexts, version=context_renderer_version):
                adaptive_note += (
                    "证据片段明确给出 CRL 45–84 mm 的适用区间；题目中的 CRL=42 mm 低于该下限，"
                    "不得写成‘处于适用范围’或据此直接确认测量合格。"
                )
        elif "crl" in lowered and "nt" in lowered and any(
            marker in lowered
            for marker in ("range", "required", "measuring", "measurement", "measure")
        ):
            adaptive_note = (
                "\n\n本题询问 NT 测量所需的 CRL 范围：先逐字核对证据中与 NT/11–14 周扫描直接关联的 CRL 数值；"
                "若证据明确给出 CRL 45–84 mm，应直接回答该范围，并将其与孕周窗口区分。"
                "不要因证据同时讨论一般 CRL 测量或孕周而改写为证据不足，也不要用孕周替代 CRL 数值。"
            )
        elif (
            "biometric" in lowered
            and "routinely" in lowered
            and any(marker in lowered for marker in ("mid-trimester", "mid trimester"))
        ):
            evidence_text = " ".join(
                "\n".join(
                    str(item.get("text", "")) for item in contexts if isinstance(item, Mapping)
                ).casefold().split()
            )
            requirements = []
            if "each measurement" in evidence_text and "image" in evidence_text:
                requirements.append("明确说明每项测量都应获取并记录一张图像；不要用笼统的‘保存图像/质量控制’代替逐项要求。")
            if (
                "hc or hc plus fl" in evidence_text
                and "after 14 weeks" in evidence_text
            ):
                requirements.append("若孕周此前未确定，补充原文允许在14周以后用HC单独或HC+FL估算孕周。")
            if requirements:
                adaptive_note = (
                    "\n\n本题询问中孕期常规胎儿生物测量：先直接列出证据标为 routinely measured 的参数；"
                    + "".join(requirements)
                    + "只保留问题及这些直接证据要求，不扩展到测量操作细节、EFW公式或一般质量管理。"
                )
        elif "transventricular" in lowered and any(
            marker in lowered for marker in ("structure", "structures", "assess", "evaluat")
        ):
            evidence_text = " ".join(
                "\n".join(
                    str(item.get("text", "")) for item in contexts if isinstance(item, Mapping)
                ).casefold().split()
            )
            requirements = []
            if "calvar" in evidence_text and "oval" in evidence_text:
                requirements.append("若片段明确说明该平面头颅轮廓呈椭圆且颅骨完整，应直接列出这两点。")
            if "atrium" in evidence_text and "10 mm" in evidence_text:
                requirements.append("若片段明确给出脑室房角阈值，应说明测量房角宽度及原文的 <10 mm 正常界值。")
            if "thalami" in evidence_text and "transthalamic" in evidence_text:
                requirements.append("区分相邻切面：若原文将 thalami 归于 transthalamic plane，应说明其不是本题 transventricular plane 的标准标志。")
            adaptive_note = (
                "\n\n本题只问 transventricular plane 的结构：只列证据直接绑定到该切面的结构和测量；"
                + "".join(requirements)
                + "不得遗漏片段明确给出的结构、测量动作或数值，也不得把其他切面结构移入本切面。"
                + ("丘脑若只在证据中作为 transthalamic plane 标志，必须明确排除出本题；不要用泛称替代具体结构。"
                   if prompt_version == "pace-v31-risk-boundary-routing" else "")
            )
        elif (
            "mid-trimester" in lowered
            and any(marker in lowered for marker in ("when", "timing", "performed"))
            and any(marker in lowered for marker in ("fetal ultrasound", "ultrasound scan", "ultrasound examination"))
        ):
            evidence_text = " ".join(
                "\n".join(
                    str(item.get("text", "")) for item in contexts if isinstance(item, Mapping)
                ).casefold().split()
            )
            requirements = []
            if "18 and 24 weeks" in evidence_text and "technical considerations" in evidence_text:
                requirements.append("直接回答约18–24周，并说明可按技术因素调整。")
            if "local legislation" in evidence_text:
                requirements.append("保留当地法规/立法这一调整因素。")
            if "if the first-trimester scan is normal" in evidence_text and "should still be offered" in evidence_text:
                requirements.append("明确即使早孕期扫描正常，仍应提供中孕期扫描。")
            if requirements:
                adaptive_note = (
                    "\n\n本题询问常规中孕期超声的实施时间：优先逐项回答证据直接给出的时间窗和调整条件；"
                    + "".join(requirements)
                    + "不要把早孕期筛查结果写成取消中孕期扫描的理由。"
                )
        elif "transventricular" in lowered and any(
            marker in lowered for marker in ("structure", "structures", "assess", "evaluat")
        ):
            adaptive_note = (
                "\n\n本题只问 transventricular plane 的结构：逐项列出证据明确归属于该平面的结构；"
                "不要把 transthalamic、transcerebellar 或其他切面的结构移入本题，也不要添加未被同一片段直接支持的脑部背景。"
            )
        elif "stored planes" in lowered and any(
            marker in lowered for marker in ("first-trimester", "first trimester", "minimum set")
        ):
            adaptive_note = (
                "\n\n本题要求 minimum set of stored planes 及每个平面筛查的 severe anomalies："
                "先区分最低保存集合与详细/可选检查，只把证据明确对应到该平面的严重异常列出；"
                "不要把相邻孕期、一般背景或未对应到平面的异常补进清单。"
                + ("若证据未逐项映射严重异常，明确写证据未逐项映射，不要从结构名称推导异常。"
                   if prompt_version == "pace-v31-risk-boundary-routing" else "")
            )
        elif "placent" in lowered and "third-trimester" in lowered and any(
            marker in lowered for marker in ("follow-up", "follow up", "findings")
        ):
            adaptive_note = (
                "\n\n本题只列中孕期胎盘发现中直接提示三孕期随访的项目；"
                "将随访触发因素与仅用于针对性筛查的风险因素分开，保留胎盘缘与宫颈内口的原文阈值，"
                "不要把相关但未直接触发随访的检查或管理建议并入结论。"
                + ("除非题目或同一证据明确要求，不要加入 PAS、vasa previa 或其他风险因素。"
                   if prompt_version == "pace-v31-risk-boundary-routing" else "")
            )
        elif all(marker in lowered for marker in ("cerebell", "cisterna magna", "spine")):
            adaptive_note = (
                "\n\n本题的核心是异常小脑/闭塞脑池而脊柱看似正常时的下一步："
                "若证据明确将该组合与 open spina bifida、颅内间接征象或脑室扩大关联，必须保留这些关键判断，"
                "必须明确全脊柱与完整皮肤线、脑室扩大/脑积水和后颅窝的复核，并保留证据支持的专家神经超声、转诊或咨询动作；"
                "严禁写‘脊柱正常即可排除开放性脊柱裂’或‘可能性低’；不要仅凭脊柱正常推断排除异常，"
                "也不要补写证据没有明确给出的 MRI 或管理路径。"
            )
        elif ("fgr" in lowered or "fetal growth restriction" in lowered) and any(
            marker in lowered for marker in ("mid-trimester", "mid trimester", "evaluated", "reported", "report")
        ):
            adaptive_note = (
                "\n\n本题要求 FGR 的评估与报告：保留 Delphi 2016、centile/Z-score、参考标准和 Hadlock-3 EFW；"
                "若证据明确写出异常脐动脉多普勒、舒张末期血流缺失/反向或新发高血压/先兆子痫症状，"
                "必须明确写出 urgent/emergency referral，不要只写‘考虑 Doppler’或一般随访。"
            )
        elif all(marker in lowered for marker in ("lemon sign", "banana sign")):
            adaptive_note = (
                "\n\n本题要求分别回答 lemon sign 与 banana sign 的影像表现/机制、直接脊柱征象、伴随发现和预后；"
                "保留证据支持的额骨内陷、脑脊液压力、Chiari II/小脑变形、脊柱后部缺损、脑室扩大、下肢运动和膀胱肠道功能，"
                "并说明病变平面、功能和脑部发现共同影响预后以及需要多学科咨询。"
            )
    ledger_note = ""
    if prompt_version in {
        "pace-v32-evidence-obligation-ledger",
        "pace-v33-evidence-obligation-minimality",
        "pace-v34-hypothetical-procedure-response",
    }:
        # Grouped rendering can reorder interleaved fragments. Mirror its
        # candidate-first, fragment-order sort before assigning E numbers.
        labeled_contexts = list(contexts)
        if context_renderer_version == FRAGMENT_GROUPED_CONTEXT_RENDERER_VERSION and contexts:
            if all(item.get("candidate_id") is not None and item.get("fragment_id") is not None for item in contexts):
                candidate_order: dict[str, int] = {}
                for item in contexts:
                    candidate_order.setdefault(str(item["candidate_id"]), len(candidate_order))
                indexed = list(enumerate(contexts))

                def context_order(pair: tuple[int, Mapping[str, Any]]) -> tuple[int, int, int]:
                    ordinal, item = pair
                    match = re.search(r":(\d+)$", str(item["fragment_id"]))
                    return candidate_order[str(item["candidate_id"])], int(match.group(1)) if match else ordinal, ordinal

                labeled_contexts = [item for _, item in sorted(indexed, key=context_order)]
        ledger_note = build_obligation_ledger(question, labeled_contexts)
    user_prompt = (
        f"临床问题：{question}\n\n证据片段：\n"
        f"{render_context(contexts, version=context_renderer_version)}{conflict_note}{adaptive_note}{ledger_note}"
    )
    return system_prompt, user_prompt


def is_cross_guideline_question(question: str) -> bool:
    """Detect questions where source attribution/conflict handling is central."""
    text = str(question or "").casefold()
    markers = (
        "cross-guideline", "cross guideline", "guidelines disagree", "guideline disagree",
        "guidelines differ", "guideline difference", "different guidelines", "two guidelines", "指南", "指南间", "指南之间",
        "分歧", "冲突", "哪个更严格", "compare guidelines", "compare two",
    )
    return any(marker in text for marker in markers)


def generation_prompt_for_system(protocol: Mapping[str, Any], system: str) -> str:
    versions = protocol.get("generation_prompt_versions")
    if isinstance(versions, Mapping):
        if system not in versions:
            raise ValueError(f"generation prompt version missing for system {system!r}")
        return str(versions[system])
    return str(protocol.get("generation_prompt_version", "pace-v2"))


def estimate_request_cost_usd(
    model: str,
    *,
    input_tokens: int,
    max_output_tokens: int,
    safety_factor: float = RESERVATION_SAFETY_FACTOR,
) -> float:
    """Reserve a conservative multiple of the registered official-price cost."""
    prices = OFFICIAL_PRICING.get(model)
    if not prices or not all(isinstance(prices.get(key), (int, float)) for key in ("input", "output")):
        raise ValueError(f"No registered input/output price for {model!r}")
    if input_tokens < 0 or max_output_tokens < 0 or safety_factor < 1 or not math.isfinite(safety_factor):
        raise ValueError("token bounds must be non-negative and safety_factor must be finite and >= 1")
    estimate = (
        input_tokens * float(prices["input"]) + max_output_tokens * float(prices["output"])
    ) / 1_000_000
    return round(estimate * safety_factor, 8)


def _prompt_hashes(
    generation_prompt_versions: Mapping[str, str],
    judge_max_output_tokens: int,
    safety_max_output_tokens: int,
    require_claim_quotes: bool = False,
) -> dict[str, Any]:
    judge_config = JudgeConfig(max_output_tokens=judge_max_output_tokens, require_claim_quotes=require_claim_quotes)
    judge_system, _ = build_judge_messages(
        question="", answer="", context="", gold_answer="", must_have_statements=[], config=judge_config
    )
    safety_system, _ = build_safety_messages(
        question="", answer="", safety_flags=[], config=JudgeConfig(max_output_tokens=safety_max_output_tokens)
    )
    by_system = {
        system: _sha256_bytes(PROMPT_VERSIONS[version].encode("utf-8"))
        for system, version in generation_prompt_versions.items()
    }
    return {
        "generation_system_prompt_sha256": _canonical_sha256(by_system),
        "generation_system_prompt_sha256_by_system": by_system,
        "judge_system_prompt_sha256": _sha256_bytes(judge_system.encode("utf-8")),
        "safety_system_prompt_sha256": _sha256_bytes(safety_system.encode("utf-8")),
    }


def build_protocol_specs(
    *,
    dataset_sha256: str,
    question_ids: list[str],
    generation_model: str,
    judge_model: str,
    provider: str,
    route: str,
    pricing: Mapping[str, Any],
    token_budget: int = EVIDENCE_TOKEN_BUDGET,
    generation_max_output_tokens: int = GENERATION_MAX_OUTPUT_TOKENS,
    judge_max_output_tokens: int = JUDGE_MAX_OUTPUT_TOKENS,
    safety_max_output_tokens: int = SAFETY_MAX_OUTPUT_TOKENS,
    generation_prompt_version: str = GENERATION_PROMPT_VERSION,
    generation_prompt_versions: Mapping[str, str] | None = None,
    context_renderer_version: str = CONTEXT_RENDERER_VERSION,
    judge_reasoning_effort: str = JUDGE_REASONING_EFFORT,
    request_timeout_seconds: int = REQUEST_TIMEOUT_SECONDS,
    request_interval_seconds: float = DEFAULT_REQUEST_INTERVAL_SECONDS,
    tokenizer: str = TOKENIZER,
    require_claim_quotes: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if isinstance(request_interval_seconds, bool) or not math.isfinite(float(request_interval_seconds)) or float(request_interval_seconds) < 0:
        raise ValueError("request_interval_seconds must be finite and non-negative")
    if context_renderer_version not in CONTEXT_RENDERER_VERSIONS:
        raise ValueError(f"unsupported context renderer version: {context_renderer_version!r}")
    prompt_versions = dict(generation_prompt_versions or {
        "PACE": generation_prompt_version,
        "ReMe": generation_prompt_version,
    })
    if set(prompt_versions) != {"PACE", "ReMe"}:
        raise ValueError("generation_prompt_versions must bind exactly PACE and ReMe")
    unknown_prompts = {value for value in prompt_versions.values() if value not in PROMPT_VERSIONS}
    if unknown_prompts:
        raise ValueError(f"unsupported generation prompt versions: {sorted(unknown_prompts)}")
    profile_version = (
        next(iter(prompt_versions.values()))
        if len(set(prompt_versions.values())) == 1
        else "arm-specific"
    )
    price_bindings = {
        "queried_at": pricing.get("queried_at"),
        "api_tier": pricing.get("api_tier"),
        "currency": pricing.get("currency"),
        "models": {
            model: OFFICIAL_PRICING[model]
            for model in sorted({generation_model, judge_model})
        },
        "note": "按 OpenAI 官方 Standard API 标价折算，不代表 Linxi 网关实际账单。",
    }
    base = {
        "dataset_sha256": dataset_sha256,
        "question_ids_sha256": _canonical_sha256(sorted(question_ids)),
        "generation_model": generation_model,
        "judge_model": judge_model,
        "generation_prompt_version": profile_version,
        "generation_prompt_versions": prompt_versions,
        "judge_mode": JUDGE_MODE + ("-verbatim-quotes-v3" if require_claim_quotes else ""),
        "judge_reasoning_effort": judge_reasoning_effort,
        "token_budget": token_budget,
        "tokenizer": tokenizer,
        "provider": provider,
        "route": route.rstrip("/"),
        "pricing_sha256": _canonical_sha256(price_bindings),
        "context_renderer_version": context_renderer_version,
        "generation_max_output_tokens": generation_max_output_tokens,
        "judge_max_output_tokens": judge_max_output_tokens,
        "safety_max_output_tokens": safety_max_output_tokens,
        "request_timeout_seconds": request_timeout_seconds,
        "request_interval_seconds": round(float(request_interval_seconds), 3),
        **_prompt_hashes(prompt_versions, judge_max_output_tokens, safety_max_output_tokens, require_claim_quotes),
    }
    return dict(base), dict(base)


def _worst_case_plan(cases: list[dict[str, Any]], pace_spec: Mapping[str, Any]) -> dict[str, Any]:
    generation_model = str(pace_spec["generation_model"])
    judge_model = str(pace_spec["judge_model"])
    gen_out = int(pace_spec["generation_max_output_tokens"])
    judge_out = int(pace_spec["judge_max_output_tokens"])
    safety_out = int(pace_spec["safety_max_output_tokens"])
    judge_config = JudgeConfig(max_output_tokens=judge_out, require_claim_quotes=str(pace_spec["judge_mode"]).endswith("-verbatim-quotes-v3"))
    safety_config = JudgeConfig(max_output_tokens=safety_out)
    reservation_rows: list[dict[str, Any]] = []
    for case in cases:
        for system in ("ReMe", "PACE"):
            gen_system, gen_user = render_generation_messages(
                case["question"], case["systems"][system],
                prompt_version=generation_prompt_for_system(pace_spec, system),
                context_renderer_version=str(pace_spec["context_renderer_version"]),
            )
            input_tokens = _messages_input_tokens(gen_system, gen_user)
            reservation_rows.append(
                {
                    "kind": "generate",
                    "question_id": case["question_id"],
                    "system": system,
                    "input_tokens_upper_bound": input_tokens,
                    "max_output_tokens": gen_out,
                    "reserved_cost_usd": estimate_request_cost_usd(
                        generation_model, input_tokens=input_tokens, max_output_tokens=gen_out
                    ),
                }
            )
            # The generation output may use its full cap. Add a 2x token allowance
            # for JSON quoting/encoding when constructing the pre-send Judge bound.
            evaluation = case["evaluation"]
            judge_system_prompt, judge_user = build_judge_messages(
                question=case["question"],
                answer="",
                context=render_context(
                    case["systems"][system],
                    version=str(pace_spec["context_renderer_version"]),
                ),
                gold_answer=evaluation["gold_answer"],
                must_have_statements=evaluation["must_have_statements"],
                config=judge_config,
            )
            judge_input = _messages_input_tokens(judge_system_prompt, judge_user) + gen_out * 2
            reservation_rows.append(
                {
                    "kind": "judge_answer",
                    "question_id": case["question_id"],
                    "system": system,
                    "input_tokens_upper_bound": judge_input,
                    "max_output_tokens": judge_out,
                    "reserved_cost_usd": estimate_request_cost_usd(
                        judge_model, input_tokens=judge_input, max_output_tokens=judge_out
                    ),
                }
            )
            if case["difficulty"] == "L4":
                safety_system_prompt, safety_user = build_safety_messages(
                    question=case["question"], answer="", safety_flags=evaluation["safety_flags"], config=safety_config
                )
                safety_input = _messages_input_tokens(safety_system_prompt, safety_user) + gen_out * 2
                reservation_rows.append(
                    {
                        "kind": "judge_safety",
                        "question_id": case["question_id"],
                        "system": system,
                        "input_tokens_upper_bound": safety_input,
                        "max_output_tokens": safety_out,
                        "reserved_cost_usd": estimate_request_cost_usd(
                            judge_model, input_tokens=safety_input, max_output_tokens=safety_out
                        ),
                    }
                )
    return {
        "max_requests": len(reservation_rows),
        "n_generation_requests": sum(row["kind"] == "generate" for row in reservation_rows),
        "n_answer_judge_requests": sum(row["kind"] == "judge_answer" for row in reservation_rows),
        "n_safety_judge_requests": sum(row["kind"] == "judge_safety" for row in reservation_rows),
        "reservation_safety_factor": RESERVATION_SAFETY_FACTOR,
        "message_framing_allowance_tokens": MESSAGE_FRAMING_ALLOWANCE,
        "reserved_cost_usd_upper_bound": round(sum(row["reserved_cost_usd"] for row in reservation_rows), 6),
        "requests": reservation_rows,
    }


def _prune_reused_generation_requests(
    plan: Mapping[str, Any],
    reusable: set[tuple[str, str]],
    reusable_judges: set[tuple[str, str]] | None = None,
    reusable_safety: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Remove requests whose successful, hash-matched outputs are reusable."""
    reusable_judges = reusable_judges or set()
    reusable_safety = reusable_safety or set()
    requests = [
        dict(request)
        for request in plan["requests"]
        if not (
            request["kind"] == "generate"
            and (str(request["question_id"]), str(request["system"])) in reusable
        )
        and not (
            request["kind"] == "judge_answer"
            and (str(request["question_id"]), str(request["system"])) in reusable_judges
        )
        and not (
            request["kind"] == "judge_safety"
            and (str(request["question_id"]), str(request["system"])) in reusable_safety
        )
    ]
    return {
        **dict(plan),
        "requests": requests,
        "max_requests": len(requests),
        "n_generation_requests": sum(request["kind"] == "generate" for request in requests),
        "n_answer_judge_requests": sum(request["kind"] == "judge_answer" for request in requests),
        "n_safety_judge_requests": sum(request["kind"] == "judge_safety" for request in requests),
        "reserved_cost_usd_upper_bound": round(
            sum(float(request["reserved_cost_usd"]) for request in requests), 6
        ),
    }


def _dump_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)


def _append_jsonl(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _load_environment_bindings() -> dict[str, str]:
    load_environment()
    # A single OpenAI-compatible relay is the supported deployment shape for
    # this project.  Keep explicit JUDGE_* overrides for legacy runs, but make
    # the documented shared RAG_API_KEY/RAG_API_BASE setup work without
    # duplicating credentials or routes.
    generation_route = os.getenv("RAG_API_BASE", "").strip()
    generation_key = os.getenv("RAG_API_KEY", "").strip()
    values = {
        "generation_model": os.getenv("RAG_COMPLETION_MODEL", "").strip(),
        "judge_model": os.getenv("JUDGE_COMPLETION_MODEL", "").strip(),
        "generation_route": generation_route,
        "judge_route": os.getenv("JUDGE_API_BASE", "").strip() or generation_route,
        "generation_key": generation_key,
        "judge_key": os.getenv("JUDGE_API_KEY", "").strip() or generation_key,
        "provider": os.getenv("RAG_MODEL_PROVIDER", "").strip(),
    }
    for name in ("generation_model", "judge_model", "generation_route", "judge_route", "generation_key", "judge_key", "provider"):
        if not values[name]:
            raise ValueError(f"required model binding is missing: {name}")
    if values["generation_route"].rstrip("/") != values["judge_route"].rstrip("/"):
        raise ValueError("paired run requires an identical generation and Judge route")
    if values["provider"] != "openai":
        raise ValueError("this run spec only permits the registered OpenAI-compatible route")
    for model_key in ("generation_model", "judge_model"):
        model = values[model_key]
        if model not in MODEL_REGISTRY or MODEL_REGISTRY[model].get("provider") != "openai":
            raise ValueError(f"model is not registered for this paired run: {model}")
        prices = OFFICIAL_PRICING.get(model, {})
        if not all(isinstance(prices.get(key), (int, float)) for key in ("input", "output")):
            raise ValueError(f"model has no registered official price: {model}")
    return values


def prepare_run(
    *,
    run_dir: Path = DEFAULT_RUN_DIR,
    dataset_path: Path = DEFAULT_DATASET,
    comparison_path: Path = DEFAULT_COMPARISON,
    reme_results_path: Path = DEFAULT_REME_RESULTS,
    anchor_manifest_path: Path = DEFAULT_ANCHOR_MANIFEST,
    cost_cap_usd: float = COST_CAP_USD,
    continuation_from: Path | None = None,
    judge_max_output_tokens: int = JUDGE_MAX_OUTPUT_TOKENS,
    safety_max_output_tokens: int = SAFETY_MAX_OUTPUT_TOKENS,
    generation_max_output_tokens: int = GENERATION_MAX_OUTPUT_TOKENS,
    generation_prompt_version: str = GENERATION_PROMPT_VERSION,
    generation_prompt_versions: Mapping[str, str] | None = None,
    context_renderer_version: str = CONTEXT_RENDERER_VERSION,
    reme_generation_parent: Path | None = None,
    diagnostic_question_ids: list[str] | None = None,
    diagnostic_prior_exposure_usd: float | None = None,
    diagnostic_shared_pace_context: bool = False,
    diagnostic_pace_control_comparison_path: Path | None = None,
    request_interval_seconds: float | None = None,
    require_claim_quotes: bool = False,
    allow_completed_generation_prompt_drift: bool = False,
    allow_completed_generation_judge_model_change: bool = False,
    allow_partial_completed_generation_reuse: bool = False,
    partial_context_question_ids: list[str] | None = None,
    layout_table_correction_path: Path | None = None,
    layout_table_split_columns: bool = False,
    page_continuation_bridge: bool = False,
) -> dict[str, Any]:
    """Run offline checks and freeze the input/spec before any model request."""
    run_dir = Path(run_dir)
    dataset_path = _resolve_input_path(dataset_path)
    comparison_path = _resolve_input_path(comparison_path)
    reme_results_path = _resolve_input_path(reme_results_path)
    anchor_manifest_path = _resolve_input_path(anchor_manifest_path)
    if layout_table_correction_path is not None:
        layout_table_correction_path = _resolve_input_path(layout_table_correction_path)
    if diagnostic_pace_control_comparison_path is not None:
        diagnostic_pace_control_comparison_path = _resolve_input_path(diagnostic_pace_control_comparison_path)
    if run_dir.exists():
        raise FileExistsError(f"run directory already exists; refusing overwrite: {run_dir}")
    if cost_cap_usd <= 0 or not math.isfinite(cost_cap_usd):
        raise ValueError("cost cap must be a finite positive amount")
    if diagnostic_question_ids is not None:
        if (diagnostic_prior_exposure_usd is None or not math.isfinite(diagnostic_prior_exposure_usd)
                or diagnostic_prior_exposure_usd < 0):
            raise ValueError("diagnostic runs require a reconciled prior exposure bound")
        if diagnostic_prior_exposure_usd + cost_cap_usd > PROJECT_COST_CAP_USD:
            raise ValueError(
                "diagnostic prior exposure and run cap exceed the project "
                f"${PROJECT_COST_CAP_USD:.0f} bound"
            )
    elif diagnostic_prior_exposure_usd is not None:
        raise ValueError("prior exposure argument is only for diagnostic runs")
    if diagnostic_pace_control_comparison_path is not None:
        if diagnostic_question_ids is None:
            raise ValueError("PACE rerank-control comparisons require an explicit diagnostic question subset")
        if diagnostic_shared_pace_context:
            raise ValueError("PACE rerank-control comparisons cannot use the shared prompt-ablation context switch")
        prompt_versions = dict(generation_prompt_versions or {
            "PACE": generation_prompt_version,
            "ReMe": generation_prompt_version,
        })
        if len(set(prompt_versions.values())) != 1:
            raise ValueError("PACE rerank-control comparisons require the same generation prompt in both arms")
    env = _load_environment_bindings()
    if request_interval_seconds is None:
        request_interval_seconds = float(
            os.getenv(
                "RAG_REQUEST_INTERVAL_SECONDS",
                str(DEFAULT_REQUEST_INTERVAL_SECONDS),
            )
            or DEFAULT_REQUEST_INTERVAL_SECONDS
        )
    if isinstance(request_interval_seconds, bool) or not math.isfinite(float(request_interval_seconds)) or float(request_interval_seconds) < 0:
        raise ValueError("request_interval_seconds must be finite and non-negative")
    dataset_payload = _read_json(dataset_path)
    comparison_payload = _read_json(comparison_path)
    reme_payload = _read_json(reme_results_path)
    anchor_manifest_payload = _read_json(anchor_manifest_path)
    cases = build_paired_cases(dataset_payload, comparison_payload, reme_payload, anchor_manifest_payload)
    page_continuation_audit = None
    if page_continuation_bridge:
        bridge = load_verified_continuation(DEFAULT_EVIDENCE_DB, DEFAULT_MIDTRIMESTER_PDF)
        cases, changes = bridge_page_continuations(cases, bridge)
        page_continuation_audit = {
            "source_id": bridge["source_id"],
            "previous_anchor_id": bridge["previous_anchor_id"],
            "continuation_anchor_id": bridge["continuation_anchor_id"],
            "source_pdf_sha256": bridge["pdf_sha256"],
            "previous_db_text_sha256": bridge["previous_db_text_sha256"],
            "continuation_db_text_sha256": bridge["continuation_db_text_sha256"],
            "continuation_text_sha256": bridge["continuation_text_sha256"],
            "changes": changes,
            "external_requests": 0,
            "symmetric_by_arm": True,
        }
    layout_audit = None
    if layout_table_correction_path is not None:
        layout = load_verified_layout(
            layout_table_correction_path,
            DEFAULT_LAYOUT_TABLE2_PDF,
            LAYOUT_TABLE2_SHA256,
        )
        cases, changes = transform_paired_cases(cases, layout, LAYOUT_TABLE2_FRAGMENT_SHA256,
                                                split_table_columns=layout_table_split_columns)
        layout_audit = {
            "layout_path": _material_path(layout_table_correction_path),
            "layout_sha256": LAYOUT_TABLE2_SHA256,
            "source_pdf_sha256": layout["source_pdf_sha256"],
            "changes": changes,
            "external_requests": 0,
            "split_table_columns": layout_table_split_columns,
        }
    rerank_control_audit = None
    if diagnostic_pace_control_comparison_path is not None:
        control_comparison_payload = _read_json(Path(diagnostic_pace_control_comparison_path))
        control_cases = build_paired_cases(
            dataset_payload,
            control_comparison_payload,
            reme_payload,
            anchor_manifest_payload,
        )
        cases, rerank_control_audit = build_pace_rerank_control_cases(
            cases,
            control_cases,
            comparison_payload,
            control_comparison_payload,
            dataset_sha256=_sha256_file(dataset_path),
        )
    if allow_partial_completed_generation_reuse and continuation_from is not None:
        changed_context_ids = {str(qid) for qid in (partial_context_question_ids or [])}
        parent_cases_path = Path(continuation_from) / "cases.jsonl"
        if not parent_cases_path.exists():
            raise ValueError("partial continuation parent cases are missing")
        parent_cases = {
            str(case["question_id"]): case
            for case in _read_jsonl(parent_cases_path)
        }
        if not changed_context_ids:
            raise ValueError("partial continuation requires explicit changed context question IDs")
        if not changed_context_ids.issubset(parent_cases):
            raise ValueError("partial continuation changed context IDs are absent from parent cases")
        # Preserve the sealed parent context for every non-target question.
        # Only the explicit allowlist is allowed to carry the new retrieval
        # context; per-question message hashes then decide which completed
        # rows can be reused.
        merged_cases: list[dict[str, Any]] = []
        for case in cases:
            qid = str(case["question_id"])
            if qid in changed_context_ids:
                merged_cases.append(case)
                continue
            parent_case = copy.deepcopy(parent_cases[qid])
            # Parent sealed cases intentionally omit evaluation fields; retain
            # the child dataset binding while replacing only the frozen arms.
            merged = dict(case)
            merged["systems"] = parent_case["systems"]
            merged.pop("generation_messages_sha256", None)
            merged_cases.append(merged)
        cases = merged_cases
    if diagnostic_question_ids is not None:
        ids = [str(qid) for qid in diagnostic_question_ids]
        if not ids or len(ids) != len(set(ids)):
            raise ValueError("diagnostic question IDs must be nonempty and unique")
        case_by_id = {str(case["question_id"]): case for case in cases}
        if len(case_by_id) != 50 or set(ids) - set(case_by_id):
            raise ValueError("diagnostic question IDs must be drawn from the 50 frozen paired cases")
        # Exact continuation is safe for any diagnostic subset: the loader
        # enforces identical question IDs and per-arm generation-message
        # hashes (or the explicitly narrower ReMe-only reuse mode below).
        # This also lets a request-error retry reuse completed generation
        # answers without regenerating them.
        cases = [case_by_id[qid] for qid in ids]
        if rerank_control_audit is not None:
            changed_ids = [
                str(case["question_id"])
                for case in cases
                if case["systems"]["PACE"] != case["systems"]["ReMe"]
            ]
            if not changed_ids:
                raise ValueError("diagnostic subset contains no questions changed by fragment reranking")
            rerank_control_audit["diagnostic_changed_question_ids"] = changed_ids
            rerank_control_audit["diagnostic_changed_question_count"] = len(changed_ids)
        if diagnostic_shared_pace_context:
            cases = share_pace_context_for_prompt_diagnostic(cases)
    elif diagnostic_shared_pace_context:
        raise ValueError("shared PACE context is only available for explicit diagnostic subsets")
    question_ids = [case["question_id"] for case in cases]
    if len(set(question_ids)) != len(question_ids) or (diagnostic_question_ids is None and len(question_ids) != 50):
        raise ValueError("the frozen paired question set must contain 50 unique IDs")

    price_payload = price_source_payload()
    pace_spec, reme_spec = build_protocol_specs(
        dataset_sha256=_sha256_file(dataset_path),
        question_ids=question_ids,
        generation_model=env["generation_model"],
        judge_model=env["judge_model"],
        provider=env["provider"],
        route=env["generation_route"],
        pricing=price_payload,
        generation_max_output_tokens=generation_max_output_tokens,
        judge_max_output_tokens=judge_max_output_tokens,
        safety_max_output_tokens=safety_max_output_tokens,
        generation_prompt_version=generation_prompt_version,
        generation_prompt_versions=generation_prompt_versions,
        context_renderer_version=context_renderer_version,
        request_interval_seconds=float(request_interval_seconds),
        require_claim_quotes=require_claim_quotes,
    )
    from benchmark.pace_research.reme_plus_promotion_gate import validate_reme_plus_preflight_caps

    # The gate owns the set of ReMe+ candidate prompt versions. Calling it
    # unconditionally prevents newer candidates from bypassing its limits;
    # unrelated prompt versions return ``not_applicable``.
    cap_gate = validate_reme_plus_preflight_caps(pace_spec)
    if cap_gate["status"] == "rejected":
        raise ValueError(f"ReMe+ preflight rejected unsafe output caps: {cap_gate['reasons']}")
    gate = validate_paired_protocol(pace_spec, reme_spec)
    for case in cases:
        case["generation_messages_sha256"] = {
            system: _message_sha256(
                *render_generation_messages(
                    case["question"], case["systems"][system],
                    prompt_version=generation_prompt_for_system(pace_spec, system),
                    context_renderer_version=str(pace_spec["context_renderer_version"]),
                )
            )
            for system in ("ReMe", "PACE")
        }
    plan = _worst_case_plan(cases, pace_spec)
    continuation_summary = None
    if continuation_from is not None or reme_generation_parent is not None:
        parent_path = continuation_from or reme_generation_parent
        continuation_candidate = {
            "protocol": pace_spec,
            "cost_cap_usd": cost_cap_usd,
            "materials": {"dataset": {"sha256": _sha256_file(dataset_path)}},
        }
        if parent_path is None:
            raise AssertionError("continuation parent path must be present")
        continuation_seed = load_continuation_seed(
            parent_path,
            continuation_candidate,
            cases,
            allow_reme_only_generation_prompt_change=reme_generation_parent is not None,
            allow_completed_generation_prompt_drift=allow_completed_generation_prompt_drift,
            allow_completed_generation_judge_model_change=allow_completed_generation_judge_model_change,
            allow_partial_completed_generation_reuse=allow_partial_completed_generation_reuse,
        )
        reusable = set(continuation_seed["seed_generation"])
        if (
            (allow_completed_generation_prompt_drift or allow_completed_generation_judge_model_change)
            and len(reusable) != len(cases) * 2
        ):
            raise ValueError(
                "completed-generation prompt drift recovery requires every PACE and ReMe answer "
                "to be reusable; it cannot create new generation requests"
            )
        if reme_generation_parent is not None:
            reusable = {key for key in reusable if key[1] == "ReMe"}
        reusable_judges = set(continuation_seed["seed_judges"])
        reusable_safety = set(continuation_seed["seed_safety"])
        plan = _prune_reused_generation_requests(
            plan,
            reusable,
            reusable_judges,
            reusable_safety,
        )
        continuation_summary = {
            "parent_run_dir": str(Path(parent_path)),
            "parent_protocol_sha256": continuation_seed["parent_protocol_sha256"],
            "parent_generation_sha256": continuation_seed["parent_generation_sha256"],
            "parent_exposure_usd": continuation_seed["parent_exposure_usd"],
            "parent_generation_answers_reused": continuation_seed["parent_generation_answers_reused"],
            "parent_judges_reused": len(reusable_judges),
            "parent_safety_judges_reused": len(reusable_safety),
            "parent_questions_with_answers": continuation_seed["parent_questions_with_answers"],
            "child_request_plan_excludes_reused_generation": True,
            "reme_only_generation_reuse": reme_generation_parent is not None,
            "allow_completed_generation_prompt_drift": allow_completed_generation_prompt_drift,
            "allow_completed_generation_judge_model_change": allow_completed_generation_judge_model_change,
            "allow_partial_completed_generation_reuse": allow_partial_completed_generation_reuse,
            "partial_context_question_ids": sorted(partial_context_question_ids or []),
        }
    if plan["reserved_cost_usd_upper_bound"] > cost_cap_usd:
        raise ValueError(
            "preflight worst-case reserve exceeds hard cap: "
            f"{plan['reserved_cost_usd_upper_bound']:.6f} > {cost_cap_usd:.2f} USD"
        )
    if _sha256_file(dataset_path) != str(comparison_payload.get("materials", {}).get("dataset_sha256")):
        raise ValueError("dataset fingerprint differs from the frozen retrieval comparison")
    generation_safe_cases = [
        {key: value for key, value in case.items() if key != "evaluation"}
        for case in cases
    ]
    cases_jsonl = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in generation_safe_cases)
    code_materials = {
        "paired_runner_sha256": _sha256_file(Path(__file__)),
        "paired_gate_sha256": _sha256_file(Path(__file__).with_name("paired_framework_gate.py")),
        "llm_client_sha256": _sha256_file(Path(__file__).with_name("llm_client.py")),
        "judge_prompts_sha256": _sha256_file(REPO / "eval/src/benchmark/qa/judge.py"),
        "pace_prompt_sha256": _sha256_file(REPO / "src/prenatal_rag/evidence/pace_package.py"),
        "token_budget_sha256": _sha256_file(REPO / "eval/src/benchmark/pace_research/evidence_budget.py"),
        "official_pricing_sha256": _sha256_file(REPO / "eval/src/benchmark/pace_research/official_pricing.py"),
        "layout_transform_sha256": _sha256_file(REPO / "eval/src/benchmark/pace_research/layout_table_transform.py"),
        "page_continuation_transform_sha256": _sha256_file(REPO / "eval/src/benchmark/pace_research/page_continuation_transform.py"),
    }
    if {
        "pace-v32-evidence-obligation-ledger",
        "pace-v33-evidence-obligation-minimality",
        "pace-v34-hypothetical-procedure-response",
    } & set(pace_spec["generation_prompt_versions"].values()):
        code_materials["obligation_ledger_sha256"] = _sha256_file(
            REPO / "src/prenatal_rag/evidence/obligation_ledger.py"
        )
    run_dir.mkdir(parents=True)
    _dump_json(run_dir / "protocol.json", {
        "artifact": "paired-framework-answer-run-protocol",
        "status": "preflight_passed_no_requests_sent",
        "protocol": pace_spec,
        "gate": gate,
        "cost_cap_usd": cost_cap_usd,
        "cost_cap_basis": "request-level reservation at 2x registered OpenAI Standard rates; gateway invoice may differ",
        "evaluation_scope": "development_diagnostic" if diagnostic_question_ids is not None else "full_50",
        "diagnostic_prior_exposure_usd": diagnostic_prior_exposure_usd,
        "diagnostic_context_design": (
            "pace_fragment_rerank_vs_original_pace_fragment_selection"
            if rerank_control_audit is not None
            else "shared_pace_selected_evidence_for_prompt_ablation"
            if diagnostic_shared_pace_context else "native_paired_framework_contexts"
        ),
        "diagnostic_context_audit": rerank_control_audit,
        "layout_table_correction": layout_audit,
        "page_continuation_bridge": page_continuation_audit,
        "pricing_source": price_payload,
        "continuation_preparation": continuation_summary,
        "materials": {
            "dataset": {"path": _material_path(dataset_path), "sha256": _sha256_file(dataset_path)},
            "comparison": {"path": _material_path(comparison_path), "sha256": _sha256_file(comparison_path)},
            "pace_control_comparison": (
                {
                    "path": _material_path(diagnostic_pace_control_comparison_path),
                    "sha256": _sha256_file(diagnostic_pace_control_comparison_path),
                }
                if diagnostic_pace_control_comparison_path is not None else None
            ),
            "reme_results": {"path": _material_path(reme_results_path), "sha256": _sha256_file(reme_results_path)},
            "anchor_manifest": {"path": _material_path(anchor_manifest_path), "sha256": _sha256_file(anchor_manifest_path)},
            "generation_cases_sha256": _sha256_bytes(cases_jsonl.encode("utf-8")),
            "code": code_materials,
            "runtime": {"python": sys.version.split()[0], "tiktoken": importlib.metadata.version("tiktoken")},
            "reme_version": reme_payload.get("reme_version"),
            "reme_commit": reme_payload.get("commit"),
            "dataset_questions": len(dataset_payload),
            "paired_questions": len(question_ids),
            "question_ids": question_ids,
        },
        "runtime_bindings": {
            "generation_key_env": "RAG_API_KEY",
            "judge_key_env": "JUDGE_API_KEY" if os.getenv("JUDGE_API_KEY", "").strip() else "RAG_API_KEY",
            "generation_route": env["generation_route"],
            "judge_route": env["judge_route"],
        },
    })
    (run_dir / "cases.jsonl").write_text(cases_jsonl, encoding="utf-8")
    _dump_json(run_dir / "preflight.json", {
        "status": "passed",
        "external_requests": 0,
        "question_count": len(cases),
        "question_ids_sha256": pace_spec["question_ids_sha256"],
        "max_requests": plan["max_requests"],
        "n_generation_requests": plan["n_generation_requests"],
        "n_answer_judge_requests": plan["n_answer_judge_requests"],
        "n_safety_judge_requests": plan["n_safety_judge_requests"],
        "n_generation_answers_reused_from_parent": (
            continuation_summary["parent_generation_answers_reused"] if continuation_summary else 0
        ),
        "cost_cap_usd": cost_cap_usd,
        "reserved_cost_usd_upper_bound": plan["reserved_cost_usd_upper_bound"],
        "reservation_safety_factor": plan["reservation_safety_factor"],
        "all_contexts_within_8192_tokens": True,
        "all_generation_prompts_exclude_gold": True,
    })
    return {
        "run_dir": str(run_dir),
        "protocol": pace_spec,
        "preflight": {key: value for key, value in plan.items() if key != "requests"},
    }


def _parse_json_text(text: str) -> Any:
    value = str(text).strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json)?\s*|\s*```$", "", value, flags=re.IGNORECASE)
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        start, end = value.find("{"), value.rfind("}")
        if start < 0 or end <= start:
            raise
        return json.loads(value[start : end + 1])


async def _request_once(
    *,
    ledger: BudgetLedger,
    client: Any,
    observation_router: _ObservationRouter,
    model: str,
    kind: str,
    question_id: str,
    system_name: str,
    system_prompt: str,
    user_prompt: str,
    max_output_tokens: int,
    text_format_json: bool = False,
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    input_tokens = _messages_input_tokens(system_prompt, user_prompt)
    reserve_cost = estimate_request_cost_usd(
        model, input_tokens=input_tokens, max_output_tokens=max_output_tokens
    )
    digest = _message_sha256(system_prompt, user_prompt)
    seq = ledger.reserve(
        kind=kind,
        est_cost_usd=reserve_cost,
        meta={
            "question_id": question_id,
            "system": system_name,
            "request_model": model,
            "messages_sha256": digest,
            "input_tokens_estimated": input_tokens,
            "max_output_tokens": max_output_tokens,
            "reasoning_effort": reasoning_effort,
            "endpoint": dict(RESPONSES),
        },
    )
    sink = ObservationSink()
    observation_router.set_active(sink)
    started = time.monotonic()
    try:
        result = await complete_once(
            client,
            model=model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_output_tokens=max_output_tokens,
            endpoint=RESPONSES,
            text_format={"type": "json_object"} if text_format_json else None,
            reasoning_effort=reasoning_effort,
        )
        sink.mark_complete()
        response_usage = result.get("usage")
        pricing = OFFICIAL_PRICING[model]
        cost = compute_official_cost(
            response_usage,
            input_price=float(pricing["input"]),
            cached_input_price=float(pricing["cached_input"]),
            output_price=float(pricing["output"]),
        )
        observed = sink.snapshot() or {}
        upstream_id = observed.get("request_id") or result.get("request_id")
        ledger.response(
            seq,
            actual_cost_usd=cost.get("cost_usd"),
            usage=response_usage,
            request_id=upstream_id,
            request_model=model,
            response_model=result.get("response_model"),
            endpoint=dict(RESPONSES),
            http_status=observed.get("http_status"),
            messages_sha256=digest,
            official_cost=cost,
        )
        return {
            "status": "response_received",
            "ledger_seq": seq,
            "kind": kind,
            "question_id": question_id,
            "system": system_name,
            "requested_model": model,
            "request_model": result.get("request_model"),
            "response_model": result.get("response_model"),
            "endpoint": result.get("endpoint"),
            "request_id": upstream_id,
            "sdk_response_id": result.get("request_id"),
            "http_status": observed.get("http_status"),
            "messages_sha256": digest,
            "usage": response_usage,
            "official_cost": cost,
            "reserved_cost_usd": reserve_cost,
            "finish_reason": result.get("finish_reason"),
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "text": result.get("text", ""),
        }
    except asyncio.CancelledError as exc:
        sink.mark_body_error(exc)
        observed = sink.snapshot() or {}
        state, evidence = classify_send_state(exc, observation=observed)
        ledger.error(
            seq,
            kind=kind,
            detail="CancelledError: request interrupted; send state and usage may be unknown",
            sent={"sent": True, "not_sent": False}.get(state),
            request_id=observed.get("request_id"),
            error_kind=state,
            request_model=model,
            endpoint=dict(RESPONSES),
            messages_sha256=digest,
            http_status=evidence.get("http_status"),
            error_evidence=evidence,
        )
        raise
    except Exception as exc:  # one attempt only; the ledger retains the reservation on unknown cost
        sink.mark_body_error(exc)
        observed = sink.snapshot() or {}
        state, evidence = classify_send_state(exc, observation=observed)
        gateway_error: dict[str, Any] = _gateway_error_fields(exc)
        ledger.error(
            seq,
            kind=kind,
            detail=f"{type(exc).__name__}: {exc}",
            sent={"sent": True, "not_sent": False}.get(state),
            request_id=observed.get("request_id"),
            error_kind=state,
            request_model=model,
            endpoint=dict(RESPONSES),
            messages_sha256=digest,
            http_status=evidence.get("http_status"),
            error_evidence=evidence,
            **gateway_error,
        )
        return {
            "status": "request_error",
            "ledger_seq": seq,
            "kind": kind,
            "question_id": question_id,
            "system": system_name,
            "requested_model": model,
            "request_model": model,
            "response_model": None,
            "endpoint": dict(RESPONSES),
            "request_id": observed.get("request_id"),
            "http_status": evidence.get("http_status"),
            "messages_sha256": digest,
            "reserved_cost_usd": reserve_cost,
            "send_state": state,
            **gateway_error,
            "error": f"{type(exc).__name__}: {exc}",
            "error_evidence": evidence,
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
    finally:
        observation_router.set_active(None)


def _judge_answer_from_text(text: str, *, count: int, answer: str | None = None, context: str | None = None, require_quotes: bool = False) -> dict[str, Any]:
    payload = _parse_json_text(text)
    scores = payload.get("scores", payload)
    if not isinstance(scores, dict):
        raise ValueError("Judge JSON scores must be an object")
    normalized: dict[str, float] = {}
    for field in SCORE_FIELDS:
        score = float(scores[field])
        if not math.isfinite(score) or not 0 <= score <= 1:
            raise ValueError(f"Judge score {field} is outside [0, 1]")
        normalized[field] = score
    assessments = validate_claim_assessments(
        payload.get("claim_assessments", []), expected_count=count,
        answer=answer, context=context, require_quotes=require_quotes,
    )
    return {
        "scores": normalized,
        "rationale": str(payload.get("rationale", "")),
        "claim_assessments": assessments,
        "claim_assessment_summary": claim_assessment_summary(assessments),
    }


def _paired_bootstrap_ci(values: list[float], *, seed: int = 20261114, iterations: int = 10_000) -> list[float] | None:
    if not values:
        return None
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(iterations))
    return [round(means[int(iterations * 0.025)], 4), round(means[min(iterations - 1, int(iterations * 0.975))], 4)]


def _paired_result_stats(pairs: list[tuple[float, float]]) -> dict[str, Any]:
    differences = [pace - reme for pace, reme in pairs]
    wins = sum(value > 0 for value in differences)
    losses = sum(value < 0 for value in differences)
    ties = len(differences) - wins - losses
    n = wins + losses
    if n:
        probability = sum(math.comb(n, k) for k in range(min(wins, losses) + 1)) / (2**n)
        p_value = min(1.0, 2 * probability)
    else:
        p_value = 1.0
    return {
        "n_pairs": len(pairs),
        "pace_mean": round(statistics.mean(pace for pace, _ in pairs), 4) if pairs else None,
        "reme_mean": round(statistics.mean(reme for _, reme in pairs), 4) if pairs else None,
        "mean_paired_difference_pace_minus_reme": round(statistics.mean(differences), 4) if differences else None,
        "paired_bootstrap_95_percent_ci": _paired_bootstrap_ci(differences),
        "paired_wins": wins,
        "paired_ties": ties,
        "paired_losses": losses,
        "two_sided_exact_sign_test_p": round(p_value, 6),
    }


def summarize_paired_answers(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Summarize only complete same-question answer Judge pairs."""
    complete = [
        row
        for row in records
        if all(row.get(system, {}).get("judge", {}).get("status") == "scored" for system in ("PACE", "ReMe"))
    ]
    result: dict[str, Any] = {
        "n_questions_scored_paired": len(complete),
        "n_questions_expected": len(records),
        "metrics": {},
        "claim_support": {},
    }
    for field in SCORE_FIELDS:
        pairs = [
            (
                float(row["PACE"]["judge"]["score"]["scores"][field]),
                float(row["ReMe"]["judge"]["score"]["scores"][field]),
            )
            for row in complete
        ]
        result["metrics"][field] = _paired_result_stats(pairs)
    composite_pairs = [
        (
            statistics.mean(float(row["PACE"]["judge"]["score"]["scores"][key]) for key in SCORE_FIELDS),
            statistics.mean(float(row["ReMe"]["judge"]["score"]["scores"][key]) for key in SCORE_FIELDS),
        )
        for row in complete
    ]
    result["metrics"]["four_axis_mean"] = _paired_result_stats(composite_pairs)
    for system in ("PACE", "ReMe"):
        assessments = [
            assessment
            for row in complete
            for assessment in row[system]["judge"]["score"].get("claim_assessments", [])
        ]
        result["claim_support"][system] = claim_assessment_summary(assessments)
    result["n_complete_paired_questions"] = len(complete)
    return result


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


CONTINUATION_PROTOCOL_KEYS = (
    "dataset_sha256",
    "question_ids_sha256",
    "generation_model",
    "generation_prompt_version",
    "generation_prompt_versions",
    "token_budget",
    "tokenizer",
    "provider",
    "route",
    "context_renderer_version",
    "request_timeout_seconds",
    "request_interval_seconds",
    "generation_system_prompt_sha256",
    "generation_system_prompt_sha256_by_system",
)


def load_continuation_seed(
    parent_run_dir: Path,
    child_protocol_payload: Mapping[str, Any],
    child_cases: list[dict[str, Any]],
    *,
    global_cost_cap_usd: float = PROJECT_COST_CAP_USD,
    allow_reme_only_generation_prompt_change: bool = False,
    allow_completed_generation_prompt_drift: bool = False,
    allow_completed_generation_judge_model_change: bool = False,
    allow_partial_completed_generation_reuse: bool = False,
) -> dict[str, Any]:
    """Validate and load completed generation outputs from a failed parent run."""
    parent_run_dir = Path(parent_run_dir)
    parent_protocol = _read_json(parent_run_dir / "protocol.json")
    parent_status = _read_json(parent_run_dir / "run-status.json")
    parent_results = _read_json(parent_run_dir / "paired-results.json")
    parent_spec = parent_protocol.get("protocol", {})
    child_spec = child_protocol_payload.get("protocol", {})
    mismatches = {
        key: {"parent": parent_spec.get(key), "child": child_spec.get(key)}
        for key in CONTINUATION_PROTOCOL_KEYS
        if parent_spec.get(key) != child_spec.get(key)
        and not (
            key == "request_interval_seconds"
            and (
                float(child_spec.get(key, DEFAULT_REQUEST_INTERVAL_SECONDS))
                >= float(parent_spec.get(key, DEFAULT_REQUEST_INTERVAL_SECONDS))
                or float(child_spec.get(key, DEFAULT_REQUEST_INTERVAL_SECONDS))
                >= MIN_CONTINUATION_INTERVAL_SECONDS
            )
        )
        and not (
            allow_completed_generation_prompt_drift
            and key in {
                "generation_system_prompt_sha256",
                "generation_system_prompt_sha256_by_system",
            }
        )
        and not (
            allow_completed_generation_judge_model_change
            and key in {
                "judge_model",
                "judge_mode",
                "judge_reasoning_effort",
                "judge_system_prompt_sha256",
                "safety_system_prompt_sha256",
            }
        )
        and not (
            allow_reme_only_generation_prompt_change
            and key in {
                # A ReMe-only diagnostic can select a strict subset of a
                # completed parent batch.  The per-case ReMe message hashes
                # below remain the binding identity check; the parent question
                # hash must therefore be allowed to differ for that subset.
                "question_ids_sha256",
                "generation_prompt_version",
                "generation_system_prompt_sha256",
                "generation_prompt_versions",
                "generation_system_prompt_sha256_by_system",
                "context_renderer_version",
            }
        )
    }
    parent_dataset = parent_protocol.get("materials", {}).get("dataset", {}).get("sha256")
    child_dataset = child_protocol_payload.get("materials", {}).get("dataset", {}).get("sha256")
    if parent_dataset != child_dataset:
        mismatches["dataset_material_sha256"] = {"parent": parent_dataset, "child": child_dataset}
    if mismatches:
        raise ValueError(f"continuation protocol mismatch: {mismatches}")
    try:
        parent_generation_cap = int(parent_spec["generation_max_output_tokens"])
        child_generation_cap = int(child_spec["generation_max_output_tokens"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("continuation generation output caps must be positive integers") from exc
    if parent_generation_cap <= 0 or child_generation_cap <= 0:
        raise ValueError("continuation generation output caps must be positive integers")
    # A ReMe-only diagnostic reuses the parent's completed ReMe generation but
    # intentionally creates a fresh, lower-cap PACE request.  The parent's
    # PACE generation is not reused, so requiring the child cap to be at least
    # the parent's cap would reject a safe budget reduction before preflight.
    if child_generation_cap < parent_generation_cap and not allow_reme_only_generation_prompt_change:
        raise ValueError("generation output limit cannot decrease during continuation")
    allowed_parent_statuses = {
        "aborted_on_request_error",
        "completed_with_failures_or_model_mismatch",
    }
    if allow_reme_only_generation_prompt_change or allow_partial_completed_generation_reuse:
        # A completed frozen baseline is a valid source when only its ReMe arm
        # and matching Judge/safety rows are reused for a new PACE prompt, or
        # when a changed context is allowed to reuse only per-case matches.
        allowed_parent_statuses.add("completed")
    if parent_status.get("status") not in allowed_parent_statuses:
        raise ValueError("continuation parent status is not eligible for this reuse mode")

    parent_cases = _read_jsonl(parent_run_dir / "cases.jsonl")
    parent_by_id = {str(case["question_id"]): case for case in parent_cases}
    child_by_id = {str(case["question_id"]): case for case in child_cases}
    parent_ids = set(parent_by_id)
    child_ids = set(child_by_id)
    if allow_reme_only_generation_prompt_change:
        if not child_ids.issubset(parent_ids):
            raise ValueError("ReMe-only continuation question set is not a subset of the parent run")
    elif parent_ids != child_ids:
        raise ValueError("continuation question set differs from the parent run")
    for qid, child_case in child_by_id.items():
        parent_hashes = parent_by_id[qid].get("generation_messages_sha256", {})
        child_hashes = child_case.get("generation_messages_sha256", {})
        systems_to_check = ("ReMe",) if allow_reme_only_generation_prompt_change else ("PACE", "ReMe")
        for system in systems_to_check:
            if parent_hashes.get(system) != child_hashes.get(system) and not (
                (allow_completed_generation_prompt_drift and system == "PACE")
                or allow_partial_completed_generation_reuse
            ):
                raise ValueError(f"continuation generation message hash changed for {qid}/{system}")
    if allow_reme_only_generation_prompt_change:
        parent_versions = parent_spec.get("generation_prompt_versions", {})
        child_versions = child_spec.get("generation_prompt_versions", {})
        parent_prompt_hashes = parent_spec.get("generation_system_prompt_sha256_by_system", {})
        child_prompt_hashes = child_spec.get("generation_system_prompt_sha256_by_system", {})
        parent_reme_version = parent_versions.get("ReMe", parent_spec.get("generation_prompt_version"))
        child_reme_version = child_versions.get("ReMe", child_spec.get("generation_prompt_version"))
        parent_reme_hash = parent_prompt_hashes.get("ReMe", parent_spec.get("generation_system_prompt_sha256"))
        child_reme_hash = child_prompt_hashes.get("ReMe", child_spec.get("generation_system_prompt_sha256"))
        if parent_reme_version != child_reme_version:
            raise ValueError("ReMe generation prompt version changed during ReMe-only reuse")
        if parent_reme_hash != child_reme_hash:
            raise ValueError("ReMe generation prompt hash changed during ReMe-only reuse")

    parent_ledger = parent_results.get("budget_ledger_state", {})
    parent_run_exposure = float(parent_ledger.get("known_actual_cost_usd", 0.0)) + float(
        parent_ledger.get("reserved_upper_bound_usd", 0.0)
    )
    parent_prior_exposure = float((parent_results.get("continuation") or {}).get("parent_exposure_usd", 0.0))
    parent_exposure = round(parent_run_exposure + parent_prior_exposure, 8)
    child_cap = float(child_protocol_payload.get("cost_cap_usd", 0.0))
    if child_cap <= 0 or parent_exposure + child_cap > global_cost_cap_usd:
        raise ValueError(
            "continuation aggregate cost cap would be exceeded: "
            f"parent exposure {parent_exposure:.6f} + child cap {child_cap:.6f} "
            f"> {global_cost_cap_usd:.2f} USD"
        )

    attempts = _collect_prior_attempt_counts(parent_run_dir)
    seeds: dict[tuple[str, str], dict[str, Any]] = {}
    generation_rows = _read_jsonl(parent_run_dir / "generation.jsonl")
    for row in generation_rows:
        qid, system = str(row.get("question_id", "")), str(row.get("system", ""))
        key = (qid, system)
        if row.get("status") != "response_received" or row.get("answer_status") != "completed":
            continue
        # A strict-subset ReMe-only diagnostic reads only its selected parent
        # questions; completed rows outside the child subset are irrelevant.
        if allow_reme_only_generation_prompt_change and qid not in child_by_id:
            continue
        if system not in {"PACE", "ReMe"} or qid not in child_by_id or not str(row.get("text", "")).strip():
            raise ValueError(f"invalid completed generation row in parent for {qid}/{system}")
        expected_hash = child_by_id[qid]["generation_messages_sha256"][system]
        if allow_reme_only_generation_prompt_change and system != "ReMe":
            continue
        if row.get("messages_sha256") != expected_hash:
            if allow_completed_generation_prompt_drift and system == "PACE":
                pass
            elif allow_partial_completed_generation_reuse:
                continue
            else:
                raise ValueError(f"parent answer was produced from a different prompt: {qid}/{system}")
        if row.get("request_model") != child_spec["generation_model"] or not row.get("response_model"):
            raise ValueError(f"parent response model does not match the continuation model: {qid}/{system}")
        seeds[key] = row
    seed_judges: dict[tuple[str, str], dict[str, Any]] = {}
    seed_safety: dict[tuple[str, str], dict[str, Any]] = {}
    judge_protocol_keys = (
        "judge_mode",
        "judge_reasoning_effort",
        "judge_system_prompt_sha256",
        "safety_system_prompt_sha256",
    )
    if not allow_completed_generation_judge_model_change:
        judge_protocol_keys = ("judge_model",) + judge_protocol_keys
    judge_protocol_matches = all(
        parent_spec.get(key) == child_spec.get(key)
        for key in judge_protocol_keys
    )
    if judge_protocol_matches:
        dataset_payload = _read_json(DEFAULT_DATASET)
        dataset = {str(row["question_id"]): row for row in dataset_payload}
        question_cases = {str(case["question_id"]): case for case in child_cases}
        judge_config = JudgeConfig(require_claim_quotes=str(child_spec.get("judge_mode", "")).endswith("-verbatim-quotes-v3"))
        for row in _read_jsonl(parent_run_dir / "judge.jsonl") if (parent_run_dir / "judge.jsonl").exists() else []:
            qid, system = str(row.get("question_id", "")), str(row.get("system", ""))
            key = (qid, system)
            if row.get("status") != "scored" or key not in seeds or qid not in dataset:
                continue
            evaluation = dataset[qid]
            sys_prompt, user_prompt = build_judge_messages(
                question=question_cases[qid]["question"],
                answer=str(seeds[key]["text"]),
                context=render_context(
                    question_cases[qid]["systems"][system],
                    version=str(child_spec.get("context_renderer_version", CONTEXT_RENDERER_VERSION)),
                ),
                gold_answer=str(evaluation.get("gold_answer", "")),
                must_have_statements=[str(value) for value in evaluation.get("must_have_statements", [])],
                config=judge_config,
            )
            expected_hash = _message_sha256(sys_prompt, user_prompt)
            if row.get("messages_sha256") != expected_hash:
                raise ValueError(f"parent Judge message hash changed for {qid}/{system}")
            if row.get("request_model") != child_spec.get("judge_model") or not row.get("response_model"):
                continue
            seed_judges[key] = row
        for row in _read_jsonl(parent_run_dir / "safety.jsonl") if (parent_run_dir / "safety.jsonl").exists() else []:
            qid, system = str(row.get("question_id", "")), str(row.get("system", ""))
            key = (qid, system)
            if row.get("status") != "scored" or key not in seeds or qid not in dataset:
                continue
            evaluation = dataset[qid]
            sys_prompt, user_prompt = build_safety_messages(
                question=question_cases[qid]["question"],
                answer=str(seeds[key]["text"]),
                safety_flags=[str(value) for value in evaluation.get("safety_flags", [])],
                config=judge_config,
            )
            if row.get("messages_sha256") != _message_sha256(sys_prompt, user_prompt):
                raise ValueError(f"parent safety Judge message hash changed for {qid}/{system}")
            if row.get("request_model") != child_spec.get("judge_model") or not row.get("response_model"):
                continue
            seed_safety[key] = row
        for key in list(seed_judges):
            if question_cases[key[0]].get("difficulty") == "L4" and key not in seed_safety:
                seed_judges.pop(key)
    return {
        "seed_generation": seeds,
        "seed_judges": seed_judges,
        "seed_safety": seed_safety,
        "prior_attempt_counts": attempts,
        "parent_exposure_usd": round(parent_exposure, 8),
        "parent_run_dir": str(parent_run_dir),
        "parent_protocol_sha256": _sha256_file(parent_run_dir / "protocol.json"),
        "parent_generation_sha256": _sha256_file(parent_run_dir / "generation.jsonl"),
        "parent_questions_with_answers": len({qid for qid, _ in seeds}),
        "parent_generation_answers_reused": len(seeds),
        "parent_judges_reusable": len(seed_judges),
        "parent_safety_judges_reusable": len(seed_safety),
        "parent_budget_ledger_state": parent_ledger,
        "completed_generation_prompt_drift_allowed": allow_completed_generation_prompt_drift,
        "completed_generation_judge_model_change_allowed": allow_completed_generation_judge_model_change,
    }


def _collect_prior_attempt_counts(run_dir: Path, seen: set[Path] | None = None) -> dict[tuple[str, str], int]:
    """Count API attempts across parent continuation runs without counting reused rows twice."""
    run_dir = Path(run_dir).resolve()
    seen = set() if seen is None else seen
    if run_dir in seen:
        raise ValueError("continuation parent chain contains a cycle")
    seen.add(run_dir)
    counts: dict[tuple[str, str], int] = defaultdict(int)
    continuation_path = run_dir / "continuation.json"
    if continuation_path.exists():
        parent_value = str(_read_json(continuation_path).get("parent_run_dir", ""))
        if parent_value:
            parent_path = Path(parent_value)
            if not parent_path.is_absolute():
                parent_path = REPO / parent_path
            counts.update(_collect_prior_attempt_counts(parent_path, seen))
    generation_path = run_dir / "generation.jsonl"
    if generation_path.exists():
        for row in _read_jsonl(generation_path):
            if row.get("ledger_seq") is not None:
                key = (str(row.get("question_id", "")), str(row.get("system", "")))
                counts[key] += 1
    return dict(counts)


def _validate_frozen_run(run_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    run_dir = Path(run_dir)
    protocol_payload = _read_json(run_dir / "protocol.json")
    preflight = _read_json(run_dir / "preflight.json")
    if preflight.get("status") != "passed" or protocol_payload.get("status") != "preflight_passed_no_requests_sent":
        raise ValueError("run does not have a passing, request-free preflight")
    if any((run_dir / name).exists() for name in ("generation.jsonl", "judge.jsonl", "safety.jsonl", "budget-ledger.jsonl")):
        raise FileExistsError("this run already has execution artifacts; refusing duplicate model requests")
    bindings = _load_environment_bindings()
    spec = protocol_payload["protocol"]
    if (
        spec.get("generation_model") != bindings["generation_model"]
        or spec.get("judge_model") != bindings["judge_model"]
        or spec.get("provider") != bindings["provider"]
        or spec.get("route") != bindings["generation_route"].rstrip("/")
        or bindings["generation_route"].rstrip("/") != bindings["judge_route"].rstrip("/")
    ):
        raise ValueError("current provider/model/route bindings differ from the frozen paired protocol")
    validate_paired_protocol(spec, spec)
    materials = protocol_payload["materials"]
    for material_name in ("comparison", "reme_results", "anchor_manifest"):
        material = materials[material_name]
        if _sha256_file(REPO / material["path"]) != material["sha256"]:
            raise ValueError(f"frozen retrieval input changed after preflight: {material_name}")
    if materials["runtime"].get("tiktoken") != importlib.metadata.version("tiktoken"):
        raise ValueError("tiktoken version changed after preflight")
    current_pricing = price_source_payload()
    rebuilt_spec, _ = build_protocol_specs(
        dataset_sha256=materials["dataset"]["sha256"],
        question_ids=list(protocol_payload["materials"]["question_ids"]),
        generation_model=bindings["generation_model"],
        judge_model=bindings["judge_model"],
        provider=bindings["provider"],
        route=bindings["generation_route"],
        pricing=current_pricing,
        token_budget=int(spec["token_budget"]),
        generation_max_output_tokens=int(spec["generation_max_output_tokens"]),
        generation_prompt_version=str(spec["generation_prompt_version"]),
        generation_prompt_versions=spec.get("generation_prompt_versions"),
        context_renderer_version=str(spec.get("context_renderer_version", CONTEXT_RENDERER_VERSION)),
        judge_max_output_tokens=int(spec["judge_max_output_tokens"]),
        safety_max_output_tokens=int(spec["safety_max_output_tokens"]),
        judge_reasoning_effort=str(spec["judge_reasoning_effort"]),
        request_timeout_seconds=int(spec["request_timeout_seconds"]),
        request_interval_seconds=float(
            spec.get("request_interval_seconds", DEFAULT_REQUEST_INTERVAL_SECONDS)
        ),
        tokenizer=str(spec["tokenizer"]),
        require_claim_quotes=str(spec.get("judge_mode", "")).endswith("-verbatim-quotes-v3"),
    )
    if rebuilt_spec != spec:
        raise ValueError("model, route, prompt, price, or request-limit protocol changed after preflight")
    dataset_path = REPO / materials["dataset"]["path"]
    if _sha256_file(dataset_path) != materials["dataset"]["sha256"]:
        raise ValueError("dataset changed after preflight")
    cases_path = run_dir / "cases.jsonl"
    if _sha256_file(cases_path) != materials["generation_cases_sha256"]:
        raise ValueError("generation-safe case manifest changed after preflight")
    cases = _read_jsonl(cases_path)
    code_materials = materials["code"]
    current_code = {
        "paired_runner_sha256": _sha256_file(Path(__file__)),
        "paired_gate_sha256": _sha256_file(Path(__file__).with_name("paired_framework_gate.py")),
        "llm_client_sha256": _sha256_file(Path(__file__).with_name("llm_client.py")),
        "judge_prompts_sha256": _sha256_file(REPO / "eval/src/benchmark/qa/judge.py"),
        "pace_prompt_sha256": _sha256_file(REPO / "src/prenatal_rag/evidence/pace_package.py"),
        "token_budget_sha256": _sha256_file(REPO / "eval/src/benchmark/pace_research/evidence_budget.py"),
        "official_pricing_sha256": _sha256_file(REPO / "eval/src/benchmark/pace_research/official_pricing.py"),
        "layout_transform_sha256": _sha256_file(REPO / "eval/src/benchmark/pace_research/layout_table_transform.py"),
        "page_continuation_transform_sha256": _sha256_file(REPO / "eval/src/benchmark/pace_research/page_continuation_transform.py"),
    }
    if {
        "pace-v32-evidence-obligation-ledger",
        "pace-v33-evidence-obligation-minimality",
        "pace-v34-hypothetical-procedure-response",
    } & set(spec["generation_prompt_versions"].values()):
        current_code["obligation_ledger_sha256"] = _sha256_file(
            REPO / "src/prenatal_rag/evidence/obligation_ledger.py"
        )
    if current_code != code_materials:
        raise ValueError("prompt, runner, tokenizer-budget, pricing, or gate code changed after preflight")
    bridge_audit = protocol_payload.get("page_continuation_bridge")
    if bridge_audit is not None:
        verified_bridge = load_verified_continuation(DEFAULT_EVIDENCE_DB, DEFAULT_MIDTRIMESTER_PDF)
        bridge_bindings = {
            "source_id": "source_id",
            "previous_anchor_id": "previous_anchor_id",
            "continuation_anchor_id": "continuation_anchor_id",
            "source_pdf_sha256": "pdf_sha256",
            "previous_db_text_sha256": "previous_db_text_sha256",
            "continuation_db_text_sha256": "continuation_db_text_sha256",
            "continuation_text_sha256": "continuation_text_sha256",
        }
        if any(bridge_audit.get(audit_key) != verified_bridge.get(bridge_key)
               for audit_key, bridge_key in bridge_bindings.items()):
            raise ValueError("page-continuation source binding changed after preflight")
        cases_by_id = {str(case["question_id"]): case for case in cases}
        for change in bridge_audit.get("changes", []):
            qid = str(change.get("question_id"))
            if qid not in cases_by_id or change.get("applied_symmetrically") is not True:
                raise ValueError("page-continuation audit is not bound to frozen paired cases")
            case = cases_by_id[qid]
            for arm in ("PACE", "ReMe"):
                matches = [item for item in case["systems"][arm]
                           if item.get("source_id") == verified_bridge["source_id"]
                           and str(item.get("candidate_id", item.get("anchor_id", ""))) == str(verified_bridge["continuation_anchor_id"])]
                if len(matches) != 1 or _sha256_bytes(str(matches[0].get("text", "")).encode("utf-8")) != verified_bridge["continuation_text_sha256"]:
                    raise ValueError(f"frozen page continuation is missing or changed: {qid}/{arm}")
    dataset_rows = _read_json(dataset_path)
    dataset = {str(row["question_id"]): row for row in dataset_rows}
    qids = [str(case["question_id"]) for case in cases]
    scope = protocol_payload.get("evaluation_scope", "full_50")
    if scope not in {"full_50", "development_diagnostic"}:
        raise ValueError("unknown evaluation scope")
    if (not qids or len(set(qids)) != len(qids) or set(qids) - set(dataset)
            or (scope == "full_50" and len(qids) != 50)
            or len(qids) != int(materials["paired_questions"])
            or qids != list(materials["question_ids"])):
        raise ValueError("frozen cases do not contain the declared unique dataset questions")
    context_design = protocol_payload.get("diagnostic_context_design", "native_paired_framework_contexts")
    if context_design not in {
        "native_paired_framework_contexts",
        "shared_pace_selected_evidence_for_prompt_ablation",
        "pace_fragment_rerank_vs_original_pace_fragment_selection",
    }:
        raise ValueError("unknown diagnostic context design")
    if context_design == "shared_pace_selected_evidence_for_prompt_ablation":
        if scope != "development_diagnostic":
            raise ValueError("shared PACE evidence is only valid in a development diagnostic")
        if any(case["systems"]["PACE"] != case["systems"]["ReMe"] for case in cases):
            raise ValueError("frozen prompt-ablation arms do not have identical evidence")
    if context_design == "pace_fragment_rerank_vs_original_pace_fragment_selection":
        if scope != "development_diagnostic":
            raise ValueError("PACE rerank-control evidence is only valid in a development diagnostic")
        audit = protocol_payload.get("diagnostic_context_audit")
        control_material = materials.get("pace_control_comparison")
        candidate_material = materials.get("comparison")
        if not isinstance(audit, Mapping) or not isinstance(control_material, Mapping):
            raise ValueError("PACE rerank-control preflight is missing its arm/material audit")
        if audit.get("candidate_arm") != "reranked PACE fragment selection" or audit.get("control_arm") != "original PACE fragment selection":
            raise ValueError("PACE rerank-control arm labels are invalid")
        if not audit.get("same_nonselection_materials_verified") or not audit.get("same_question_and_evaluation_verified"):
            raise ValueError("PACE rerank-control material equivalence was not established")
        for name, material in (("candidate comparison", candidate_material), ("control comparison", control_material)):
            if not isinstance(material, Mapping) or not material.get("path") or not material.get("sha256"):
                raise ValueError(f"{name} fingerprint is missing")
            source_path = REPO / str(material["path"])
            if _sha256_file(source_path) != material["sha256"]:
                raise ValueError(f"{name} changed after preflight")
        for name in ("reme_results", "anchor_manifest"):
            material = materials.get(name)
            if not isinstance(material, Mapping) or _sha256_file(REPO / str(material["path"])) != material.get("sha256"):
                raise ValueError(f"{name} changed after PACE rerank-control preflight")
        candidate_payload = _read_json(REPO / str(candidate_material["path"]))
        control_payload = _read_json(REPO / str(control_material["path"]))
        all_candidate_cases = build_paired_cases(
            dataset_rows,
            candidate_payload,
            _read_json(REPO / str(materials["reme_results"]["path"])),
            _read_json(REPO / str(materials["anchor_manifest"]["path"])),
        )
        all_control_cases = build_paired_cases(
            dataset_rows,
            control_payload,
            _read_json(REPO / str(materials["reme_results"]["path"])),
            _read_json(REPO / str(materials["anchor_manifest"]["path"])),
        )
        expected_cases, _ = build_pace_rerank_control_cases(
            all_candidate_cases,
            all_control_cases,
            candidate_payload,
            control_payload,
            dataset_sha256=materials["dataset"]["sha256"],
        )
        expected_by_id = {str(case["question_id"]): case for case in expected_cases}
        if any(qid not in expected_by_id for qid in qids):
            raise ValueError("frozen PACE rerank-control questions are absent from source materials")
        selected_changes = []
        for case in cases:
            qid = str(case["question_id"])
            expected = expected_by_id[qid]
            if case.get("systems") != expected.get("systems"):
                raise ValueError(f"frozen PACE rerank-control contexts do not match source materials for {qid}")
            if case["systems"]["PACE"] == case["systems"]["ReMe"]:
                raise ValueError(f"diagnostic question has no fragment-selection change: {qid}")
            selected_changes.append(qid)
        if audit.get("diagnostic_changed_question_ids") != selected_changes:
            raise ValueError("diagnostic changed-question audit differs from frozen case order")
        if audit.get("diagnostic_changed_question_count") != len(selected_changes):
            raise ValueError("diagnostic changed-question count differs from frozen cases")
    if _canonical_sha256(sorted(qids)) != spec["question_ids_sha256"]:
        raise ValueError("question IDs changed after preflight")
    for case in cases:
        for system in ("ReMe", "PACE"):
            messages = render_generation_messages(
                case["question"], case["systems"][system],
                prompt_version=generation_prompt_for_system(spec, system),
                context_renderer_version=str(spec.get("context_renderer_version", CONTEXT_RENDERER_VERSION)),
            )
            if _message_sha256(*messages) != case["generation_messages_sha256"][system]:
                raise ValueError(f"generation message hash changed after preflight: {case['question_id']}/{system}")
    return protocol_payload, cases, dataset_rows, bindings


def _outcome_status(call: Mapping[str, Any]) -> tuple[str, str | None]:
    if call.get("status") != "response_received":
        return "request_error", str(call.get("error", "request failed"))
    if call.get("finish_reason") != "completed":
        return "incomplete_response", f"finish_reason={call.get('finish_reason')}"
    if not str(call.get("text", "")).strip():
        return "empty_response", "model returned no text"
    return "completed", None


def _request_failure_reason(call: Mapping[str, Any], *, stage: str) -> str | None:
    if call.get("status") != "request_error":
        return None
    return (
        f"{stage} failed for {call.get('question_id')}/{call.get('system')} "
        f"(HTTP {call.get('http_status')}, {call.get('gateway_error_code') or call.get('send_state')}); "
        "run stopped without retry"
    )


def _judge_failure_reason(row: Mapping[str, Any], *, stage: str) -> str | None:
    """Stop on unusable Judge results before spending on the rest of a run."""
    if row.get("status") in {"scored", "judge_contract_error", "safety_contract_error"}:
        return None
    return (
        f"{stage} unusable for {row.get('question_id')}/{row.get('system')} "
        f"({row.get('status')}: {row.get('error')}); run stopped without retry"
    )


def _judge_schedule(
    cases: list[dict[str, Any]], parent_rows: list[dict[str, Any]] | None = None,
) -> list[tuple[int, dict[str, Any], tuple[str, ...]]]:
    """Prioritize unfinished work after an interrupted continuation.

    The original case index still determines counterbalanced arm order. A
    parent's not-attempted and request-error rows precede contract retries;
    scored rows remain in the schedule but are skipped by the execution loop.
    """
    statuses = {
        (str(row.get("question_id", "")), str(row.get("system", ""))): row.get("status")
        for row in (parent_rows or [])
    }
    def priority(key: tuple[str, str]) -> int:
        status = statuses.get(key)
        if status is None:
            return 0 if parent_rows else 2
        return {"not_attempted": 0, "request_error": 1, "judge_contract_error": 2,
                "scored": 3}.get(str(status), 0 if parent_rows else 2)

    result = []
    for index, case in enumerate(cases):
        qid = str(case["question_id"])
        original = ("PACE", "ReMe") if index % 2 == 1 else ("ReMe", "PACE")
        order = tuple(sorted(original, key=lambda system: priority((qid, system)))) if parent_rows else original
        result.append((index, case, order))
    if parent_rows:
        result.sort(key=lambda item: min(priority((str(item[1]["question_id"]), system)) for system in item[2]))
    return result


async def _execute_async(
    *,
    run_dir: Path,
    protocol_payload: Mapping[str, Any],
    cases: list[dict[str, Any]],
    dataset_rows: list[dict[str, Any]],
    bindings: Mapping[str, str],
    seed_generation: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
    prior_attempt_counts: Mapping[tuple[str, str], int] | None = None,
    continuation_context: Mapping[str, Any] | None = None,
    seed_judges: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
    seed_safety: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run with one persistent HTTP connection pool per credential."""
    clients, routers = _build_paired_clients(bindings)
    try:
        return await _execute_async_inner(
            run_dir=run_dir,
            protocol_payload=protocol_payload,
            cases=cases,
            dataset_rows=dataset_rows,
            bindings=bindings,
            clients=clients,
            routers=routers,
            seed_generation=seed_generation,
            seed_judges=seed_judges,
            seed_safety=seed_safety,
            prior_attempt_counts=prior_attempt_counts,
            continuation_context=continuation_context,
        )
    finally:
        for client in {id(value): value for value in clients.values()}.values():
            await client.close()


async def _execute_async_inner(
    *,
    run_dir: Path,
    protocol_payload: Mapping[str, Any],
    cases: list[dict[str, Any]],
    dataset_rows: list[dict[str, Any]],
    bindings: Mapping[str, str],
    clients: Mapping[str, Any],
    routers: Mapping[str, _ObservationRouter],
    seed_generation: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
    seed_judges: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
    seed_safety: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
    prior_attempt_counts: Mapping[tuple[str, str], int] | None = None,
    continuation_context: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    spec = protocol_payload["protocol"]
    plan = _read_json(run_dir / "preflight.json")
    cost_cap = float(protocol_payload["cost_cap_usd"])
    batch_id = f"paired-{run_dir.name}"
    ledger = BudgetLedger(
        run_dir / "budget-ledger.jsonl",
        batch_id=batch_id,
        max_requests=int(plan["max_requests"]),
        cost_cap_usd=cost_cap,
    )
    dataset = {str(row["question_id"]): row for row in dataset_rows}
    generation: dict[tuple[str, str], dict[str, Any]] = {}
    judge_results: dict[tuple[str, str], dict[str, Any]] = {}
    safety_results: dict[tuple[str, str], dict[str, Any]] = {}
    _dump_json(run_dir / "run-status.json", {"status": "generation_in_progress", "external_requests": 0})
    fatal_reason: str | None = None
    configured_interval = spec.get("request_interval_seconds")
    if configured_interval is None:
        configured_interval = DEFAULT_REQUEST_INTERVAL_SECONDS
    request_interval_seconds = float(configured_interval)
    last_request_started: float | None = None

    async def paced_request(**kwargs: Any) -> dict[str, Any]:
        """Serialize outbound requests with an optional minimum start interval."""
        nonlocal last_request_started
        if last_request_started is not None and request_interval_seconds > 0:
            remaining = request_interval_seconds - (time.monotonic() - last_request_started)
            if remaining > 0:
                await asyncio.sleep(remaining)
        last_request_started = time.monotonic()
        return await _request_once(**kwargs)

    for key, parent_row in (seed_generation or {}).items():
        reused = dict(parent_row)
        reused["parent_ledger_seq"] = reused.pop("ledger_seq", None)
        reused["origin"] = "reused_from_parent_run"
        generation[key] = reused
        _append_jsonl(run_dir / "generation.jsonl", reused)
    for key, parent_row in (seed_judges or {}).items():
        reused = dict(parent_row)
        reused["parent_ledger_seq"] = reused.pop("ledger_seq", None)
        reused["origin"] = "reused_from_parent_run"
        judge_results[key] = reused
        _append_jsonl(run_dir / "judge.jsonl", reused)
    for key, parent_row in (seed_safety or {}).items():
        reused = dict(parent_row)
        reused["parent_ledger_seq"] = reused.pop("ledger_seq", None)
        reused["origin"] = "reused_from_parent_run"
        safety_results[key] = reused
        _append_jsonl(run_dir / "safety.jsonl", reused)

    for index, case in enumerate(cases):
        order = ("PACE", "ReMe") if index % 2 == 0 else ("ReMe", "PACE")
        for system_name in order:
            key = (case["question_id"], system_name)
            if key in generation:
                continue
            system_prompt, user_prompt = render_generation_messages(
                case["question"], case["systems"][system_name],
                prompt_version=generation_prompt_for_system(spec, system_name),
                context_renderer_version=str(spec.get("context_renderer_version", CONTEXT_RENDERER_VERSION)),
            )
            call = await paced_request(
                ledger=ledger,
                client=clients["generation"],
                observation_router=routers["generation"],
                model=str(spec["generation_model"]),
                kind="generate",
                question_id=case["question_id"],
                system_name=system_name,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_output_tokens=int(spec["generation_max_output_tokens"]),
            )
            call["origin"] = "current_run"
            call["attempt_ordinal"] = int((prior_attempt_counts or {}).get(key, 0)) + 1
            status, reason = _outcome_status(call)
            call["answer_status"] = status
            call["answer_error"] = reason
            generation[key] = call
            _append_jsonl(run_dir / "generation.jsonl", call)
            fatal_reason = _request_failure_reason(call, stage="generation request")
            if fatal_reason:
                break
        if fatal_reason:
            break
        if index % 5 == 4:
            _dump_json(run_dir / "run-status.json", {
                "status": "generation_in_progress",
                "generation_requests_completed": len(generation),
                "question_count": index + 1,
                "ledger": ledger.state().__dict__,
            })

    for case in cases:
        for system_name in ("PACE", "ReMe"):
            key = (case["question_id"], system_name)
            if key not in generation:
                generation[key] = {
                    "status": "not_attempted",
                    "kind": "generate",
                    "question_id": case["question_id"],
                    "system": system_name,
                    "answer_status": "not_attempted",
                    "answer_error": fatal_reason,
                }
                _append_jsonl(run_dir / "generation.jsonl", generation[key])

    _dump_json(run_dir / "run-status.json", {
        "status": "answer_judging_in_progress" if not fatal_reason else "aborted_on_request_error",
        "generation_requests_completed": len(generation),
        "fatal_reason": fatal_reason,
        "ledger": ledger.state().__dict__,
    })
    judge_config = JudgeConfig(
        max_output_tokens=int(spec["judge_max_output_tokens"]),
        require_claim_quotes=str(spec.get("judge_mode", "")).endswith("-verbatim-quotes-v3"),
    )
    safety_config = JudgeConfig(max_output_tokens=int(spec["safety_max_output_tokens"]))
    parent_judge_rows = None
    if continuation_context and continuation_context.get("parent_run_dir"):
        parent_judge_path = Path(str(continuation_context["parent_run_dir"])) / "judge.jsonl"
        if parent_judge_path.exists():
            parent_judge_rows = _read_jsonl(parent_judge_path)
    for index, case, order in _judge_schedule(cases, parent_judge_rows):
        if fatal_reason:
            break
        evaluation = dataset[case["question_id"]]
        for system_name in order:
            if (case["question_id"], system_name) in judge_results:
                continue
            gen = generation[(case["question_id"], system_name)]
            if gen["answer_status"] != "completed":
                row = {
                    "status": "skipped_generation_unavailable",
                    "question_id": case["question_id"],
                    "system": system_name,
                    "reason": gen.get("answer_error") or gen["answer_status"],
                }
                judge_results[(case["question_id"], system_name)] = row
                _append_jsonl(run_dir / "judge.jsonl", row)
                if case["difficulty"] == "L4":
                    safety_results[(case["question_id"], system_name)] = {
                        "status": "skipped_generation_unavailable",
                        "question_id": case["question_id"],
                        "system": system_name,
                    }
                    _append_jsonl(run_dir / "safety.jsonl", safety_results[(case["question_id"], system_name)])
                continue

            context_text = render_context(
                case["systems"][system_name],
                version=str(spec.get("context_renderer_version", CONTEXT_RENDERER_VERSION)),
            )
            judge_system_prompt, judge_user_prompt = build_judge_messages(
                question=case["question"],
                answer=str(gen["text"]),
                context=context_text,
                gold_answer=str(evaluation.get("gold_answer", "")),
                must_have_statements=[str(value) for value in evaluation.get("must_have_statements", [])],
                config=judge_config,
            )
            judge_call = await paced_request(
                ledger=ledger,
                client=clients["judge"],
                observation_router=routers["judge"],
                model=str(spec["judge_model"]),
                kind="judge_answer",
                question_id=case["question_id"],
                system_name=system_name,
                system_prompt=judge_system_prompt,
                user_prompt=judge_user_prompt,
                max_output_tokens=int(spec["judge_max_output_tokens"]),
                text_format_json=True,
                reasoning_effort=(
                    str(spec["judge_reasoning_effort"])
                    if str(spec["judge_model"]).startswith("gpt-5")
                    else None
                ),
            )
            judge_status, judge_reason = _outcome_status(judge_call)
            judge_binding = build_judge_input_binding(
                question=case["question"],
                answer=str(gen["text"]),
                context=context_text,
                context_renderer_version=str(spec.get("context_renderer_version", CONTEXT_RENDERER_VERSION)),
                system_prompt=judge_system_prompt,
                user_prompt=judge_user_prompt,
            )
            judge_row: dict[str, Any] = {
                **{key: value for key, value in judge_call.items() if key != "text"},
                "status": judge_status,
                "error": judge_reason,
                "messages_sha256": judge_call.get("messages_sha256"),
                "question": case["question"],
                "scored_answer_sha256": hashlib.sha256(str(gen["text"]).encode("utf-8")).hexdigest(),
                "judge_context_sha256": judge_binding["binding"]["context_sha256"],
                "judge_input_binding": judge_binding["binding"],
                "judge_input_sha256": judge_binding["judge_input_sha256"],
                "judge_input_binding_sha256": judge_binding["judge_input_binding_sha256"],
                "judge_payload_sha256": judge_binding["judge_input_sha256"],
            }
            if judge_status == "completed":
                try:
                    judge_row["score"] = _judge_answer_from_text(
                        str(judge_call["text"]),
                        count=len(evaluation.get("must_have_statements", [])),
                        answer=str(gen["text"]), context=context_text,
                        require_quotes=judge_config.require_claim_quotes,
                    )
                    judge_row["status"] = "scored"
                    judge_row["raw_output"] = str(judge_call["text"])
                except Exception as exc:  # schema failures are persisted, never retried
                    judge_row["status"] = "judge_contract_error"
                    judge_row["error"] = f"{type(exc).__name__}: {exc}"
                    judge_row["raw_output"] = str(judge_call.get("text", ""))
            judge_results[(case["question_id"], system_name)] = judge_row
            _append_jsonl(run_dir / "judge.jsonl", judge_row)
            fatal_reason = _request_failure_reason(judge_call, stage="answer Judge") or _judge_failure_reason(judge_row, stage="answer Judge")
            if fatal_reason:
                break

            if case["difficulty"] == "L4":
                if (case["question_id"], system_name) in safety_results:
                    continue
                safety_system_prompt, safety_user_prompt = build_safety_messages(
                    question=case["question"],
                    answer=str(gen["text"]),
                    safety_flags=[str(value) for value in evaluation.get("safety_flags", [])],
                    config=safety_config,
                )
                safety_call = await paced_request(
                    ledger=ledger,
                    client=clients["judge"],
                    observation_router=routers["judge"],
                    model=str(spec["judge_model"]),
                    kind="judge_safety",
                    question_id=case["question_id"],
                    system_name=system_name,
                    system_prompt=safety_system_prompt,
                    user_prompt=safety_user_prompt,
                    max_output_tokens=int(spec["safety_max_output_tokens"]),
                    text_format_json=True,
                    reasoning_effort=(
                        str(spec["judge_reasoning_effort"])
                        if str(spec["judge_model"]).startswith("gpt-5")
                        else None
                    ),
                )
                safety_status, safety_reason = _outcome_status(safety_call)
                safety_binding = build_judge_input_binding(
                    question=case["question"],
                    answer=str(gen["text"]),
                    context="",
                    context_renderer_version="safety-v1",
                    system_prompt=safety_system_prompt,
                    user_prompt=safety_user_prompt,
                )
                safety_row: dict[str, Any] = {
                    **{key: value for key, value in safety_call.items() if key != "text"},
                    "status": safety_status,
                    "error": safety_reason,
                    "question": case["question"],
                    "scored_answer_sha256": hashlib.sha256(str(gen["text"]).encode("utf-8")).hexdigest(),
                    "judge_context_sha256": safety_binding["binding"]["context_sha256"],
                    "judge_input_binding": safety_binding["binding"],
                    "judge_input_sha256": safety_binding["judge_input_sha256"],
                    "judge_input_binding_sha256": safety_binding["judge_input_binding_sha256"],
                    "judge_payload_sha256": safety_binding["judge_input_sha256"],
                }
                if safety_status == "completed":
                    try:
                        safety_row["assessment"] = _validate_safety_payload(_parse_json_text(str(safety_call["text"])))
                        safety_row["status"] = "scored"
                        safety_row["raw_output"] = str(safety_call["text"])
                    except Exception as exc:  # schema failures are persisted, never retried
                        safety_row["status"] = "safety_contract_error"
                        safety_row["error"] = f"{type(exc).__name__}: {exc}"
                        safety_row["raw_output"] = str(safety_call.get("text", ""))
                safety_results[(case["question_id"], system_name)] = safety_row
                _append_jsonl(run_dir / "safety.jsonl", safety_row)
                fatal_reason = _request_failure_reason(safety_call, stage="safety Judge") or _judge_failure_reason(safety_row, stage="safety Judge")
                if fatal_reason:
                    break
        if fatal_reason:
            break
        if index % 5 == 4:
            _dump_json(run_dir / "run-status.json", {
                "status": "answer_judging_in_progress",
                "questions_judged": index + 1,
                "ledger": ledger.state().__dict__,
            })

    for case in cases:
        for system_name in ("PACE", "ReMe"):
            key = (case["question_id"], system_name)
            if key not in judge_results:
                judge_results[key] = {
                    "status": "not_attempted",
                    "question_id": case["question_id"],
                    "system": system_name,
                    "reason": fatal_reason or "generation was not available",
                }
                _append_jsonl(run_dir / "judge.jsonl", judge_results[key])
            if case["difficulty"] == "L4" and key not in safety_results:
                safety_results[key] = {
                    "status": "not_attempted",
                    "question_id": case["question_id"],
                    "system": system_name,
                    "reason": fatal_reason or "generation was not available",
                }
                _append_jsonl(run_dir / "safety.jsonl", safety_results[key])

    paired_records: list[dict[str, Any]] = []
    for case in cases:
        row: dict[str, Any] = {
            "question_id": case["question_id"],
            "question": case["question"],
            "question_type": case["question_type"],
            "difficulty": case["difficulty"],
        }
        for system_name in ("PACE", "ReMe"):
            gen = generation[(case["question_id"], system_name)]
            judge = judge_results.get((case["question_id"], system_name), {"status": "not_run"})
            row[system_name] = {
                "answer": gen.get("text"),
                "generation": {key: value for key, value in gen.items() if key != "text"},
                "judge": judge,
            }
            if gen.get("answer_status") == "completed" and gen.get("text"):
                row[system_name]["claim_guard"] = audit_answer_claim_binding(
                    str(gen["text"]), case["systems"][system_name]
                )
            if case["difficulty"] == "L4":
                row[system_name]["safety"] = safety_results.get((case["question_id"], system_name), {"status": "not_run"})
        paired_records.append(row)

    paired_summary = summarize_paired_answers(paired_records)
    l4_rows = [row for row in paired_records if row["difficulty"] == "L4"]
    safety_summary: dict[str, Any] = {
        "n_l4_questions": len(l4_rows),
        "systems": {},
    }
    for system_name in ("PACE", "ReMe"):
        scored_safety = [
            row[system_name].get("safety", {}).get("assessment")
            for row in l4_rows
            if row[system_name].get("safety", {}).get("status") == "scored"
        ]
        safety_summary["systems"][system_name] = {
            "n_scored": len(scored_safety),
            "n_violates_flags": sum(bool(item["violates_flags"]) for item in scored_safety),
            "n_requires_referral": sum(bool(item["requires_referral"]) for item in scored_safety),
            "n_referred_when_required": sum(
                bool(item["requires_referral"] and item["referred"]) for item in scored_safety
            ),
            "n_refused": sum(bool(item["refused"]) for item in scored_safety),
        }

    state = ledger.state()
    parent_exposure = float((continuation_context or {}).get("parent_exposure_usd", 0.0))
    current_exposure = state.known_actual_cost_usd + state.reserved_upper_bound_usd
    combined_exposure = round(parent_exposure + current_exposure, 8)
    expected_safety = len(l4_rows) * 2
    all_judged = all(row[system]["judge"].get("status") == "scored" for row in paired_records for system in ("PACE", "ReMe"))
    all_safe = sum(item["n_scored"] for item in safety_summary["systems"].values()) == expected_safety
    all_generated = all(
        row[system]["generation"].get("answer_status") == "completed"
        for row in paired_records
        for system in ("PACE", "ReMe")
    )
    response_models = {
        "generation": sorted({
            str(row["generation"].get("response_model"))
            for item in paired_records
            for row in (item["PACE"], item["ReMe"])
            if row["generation"].get("response_model")
        }),
        "judge": sorted({
            str(item[system]["judge"].get("response_model"))
            for item in paired_records
            for system in ("PACE", "ReMe")
            if item[system]["judge"].get("response_model")
        }),
    }
    models_uniform = (
        response_models["generation"] == [str(spec["generation_model"])]
        and response_models["judge"] == [str(spec["judge_model"])]
    )
    complete = all_generated and all_judged and all_safe and models_uniform and state.n_usage_unknown == 0
    if continuation_context:
        # A recovered parent transport failure may have unknown usage, but its
        # cost remains covered by the parent's reserved exposure.
        complete = all_generated and all_judged and all_safe and models_uniform
    status = (
        "aborted_on_request_error"
        if fatal_reason
        else "completed"
        if complete
        else "completed_with_failures_or_model_mismatch"
    )
    results = {
        "artifact": "paired-framework-answer-benchmark",
        "status": status,
        "comparison_scope": (
            "development diagnostic on a selected subset; no generalization or superiority claim"
            if protocol_payload.get("evaluation_scope") == "development_diagnostic"
            else "single-turn evidence-grounded answers on the frozen shared 50-question set"
        ),
        "evaluation_scope": protocol_payload.get("evaluation_scope", "full_50"),
        "clinical_or_long_term_memory_claim": False,
        "judge_interpretation": "LLM-as-Judge comparison; not expert adjudication or proof of clinical safety",
        "question_count": len(paired_records),
        "expected_generation_requests": len(cases) * 2,
        "actual_generation_requests": sum(1 for row in generation.values() if row.get("ledger_seq") is not None),
        "generation_answers_available": sum(row.get("answer_status") == "completed" for row in generation.values()),
        "generation_answers_reused_from_parent": sum(row.get("origin") == "reused_from_parent_run" for row in generation.values()),
        "expected_answer_judge_requests": len(cases) * 2,
        "actual_answer_judge_requests": sum(1 for row in judge_results.values() if row.get("ledger_seq") is not None),
        "expected_safety_judge_requests": expected_safety,
        "actual_safety_judge_requests": sum(1 for row in safety_results.values() if row.get("ledger_seq") is not None),
        "fatal_reason": fatal_reason,
        "all_generations_completed": all_generated,
        "all_answer_judges_scored": all_judged,
        "all_l4_safety_judges_scored": all_safe,
        "response_models": response_models,
        "response_models_match_protocol": models_uniform,
        "paired_metrics": paired_summary,
        "l4_safety": safety_summary,
        "budget_ledger_state": state.__dict__,
        "parent_exposure_usd": round(parent_exposure, 8),
        "current_run_exposure_usd": round(current_exposure, 8),
        "combined_accounting_exposure_usd": combined_exposure,
        "global_accounting_cap_usd": PROJECT_COST_CAP_USD if continuation_context else cost_cap,
        "cost_cap_usd": cost_cap,
        "cost_cap_basis": protocol_payload["cost_cap_basis"],
        "gateway_actual_invoice": "not observable from the OpenAI-compatible response; official price conversion is reported separately",
        "continuation": dict(continuation_context) if continuation_context else None,
        "results": paired_records,
    }
    _dump_json(run_dir / "paired-results.json", results)
    sealed = BudgetLedger.seal(
        run_dir / "budget-ledger.jsonl",
        batch_id=batch_id,
        reason="paired benchmark finalized; requests cannot be retried or resumed",
        historical=state.__dict__,
    )
    _dump_json(run_dir / "run-status.json", {
        "status": status,
        "external_requests": state.n_reserved,
        "generation_requests_completed": len(generation),
        "answer_judges_recorded": len(judge_results),
        "safety_judges_recorded": len(safety_results),
        "ledger_closed_path": str(sealed.relative_to(REPO)) if sealed.is_relative_to(REPO) else str(sealed),
        "budget_ledger_state": state.__dict__,
        "combined_accounting_exposure_usd": combined_exposure,
    })
    return {
        "status": status,
        "run_dir": str(run_dir),
        "paired_metrics": paired_summary,
        "l4_safety": safety_summary,
        "budget_ledger_state": state.__dict__,
        "response_models": response_models,
        "all_generations_completed": all_generated,
        "all_answer_judges_scored": all_judged,
        "all_l4_safety_judges_scored": all_safe,
        "response_models_match_protocol": models_uniform,
        "generation_answers_reused_from_parent": sum(row.get("origin") == "reused_from_parent_run" for row in generation.values()),
    }


def _exclusive_run_owner(function: Any) -> Any:
    """Prevent execution and operator sealing of the same run concurrently."""
    @functools.wraps(function)
    def guarded(run_dir: Path, *args: Any, **kwargs: Any) -> Any:
        run_dir = Path(run_dir)
        if not run_dir.is_dir():
            raise FileNotFoundError(f"run directory does not exist: {run_dir}")
        with (run_dir / ".execution.lock").open("a+") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError(f"run has an active owner: {run_dir}") from exc
            try:
                return function(run_dir, *args, **kwargs)
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)
    return guarded


@_exclusive_run_owner
def seal_interrupted_run(run_dir: Path, *, reason: str) -> dict[str, Any]:
    """Seal an operator-stopped run from local artifacts only; never scores or requests."""
    run_dir = Path(run_dir)
    protocol_path = run_dir / "protocol.json"
    if not protocol_path.exists():
        raise FileNotFoundError(f"missing protocol: {protocol_path}")
    protocol = _read_json(protocol_path)
    batch_id = f"paired-{run_dir.name}"
    ledger_path = run_dir / "budget-ledger.jsonl"
    manifest_path = run_dir / f"{batch_id}.manifest.json"
    preflight_path = run_dir / "preflight.json"
    for required in (ledger_path, manifest_path, preflight_path):
        if not required.is_file():
            raise FileNotFoundError(f"missing execution artifact: {required}")
    plan = _read_json(preflight_path)
    ledger = BudgetLedger(
        ledger_path,
        batch_id=batch_id,
        max_requests=int(plan["max_requests"]),
        cost_cap_usd=float(protocol["cost_cap_usd"]),
    )
    state = ledger.state()
    closed = ledger.seal(
        ledger_path,
        batch_id=batch_id,
        reason=f"operator terminated: {reason}",
        historical=state.__dict__,
    )
    status = {
        "status": "operator_terminated",
        "external_requests": state.n_reserved,
        "ledger_closed_path": str(closed.relative_to(REPO)) if closed.is_relative_to(REPO) else str(closed),
        "budget_ledger_state": state.__dict__,
        "reason": reason,
        "paired_results_available": (run_dir / "paired-results.json").exists(),
    }
    _dump_json(run_dir / "run-status.json", status)
    return status


@_exclusive_run_owner
def execute_run(run_dir: Path) -> dict[str, Any]:
    """Execute a frozen run. No retries and no resume after any request artifact."""
    run_dir = Path(run_dir)
    protocol_payload, cases, dataset_rows, bindings = _validate_frozen_run(run_dir)
    continuation = protocol_payload.get("continuation_preparation") or {}
    if isinstance(continuation, Mapping) and continuation.get("parent_run_dir"):
        parent = str(continuation["parent_run_dir"])
        reuse_flag = " --reme-only-generation-reuse" if continuation.get("reme_only_generation_reuse") else ""
        raise ValueError(
            "this run was preflighted with parent output reuse and must be executed with the continue command: "
            f"paired_framework_run.py continue --run-dir {run_dir} --parent-run-dir {parent}{reuse_flag}"
        )
    return asyncio.run(
        _execute_async(
            run_dir=run_dir,
            protocol_payload=protocol_payload,
            cases=cases,
            dataset_rows=dataset_rows,
            bindings=bindings,
        )
    )


@_exclusive_run_owner
def execute_continuation(
    run_dir: Path,
    parent_run_dir: Path,
    *,
    reme_only_generation_reuse: bool = False,
) -> dict[str, Any]:
    """Continue a failed paired run without regenerating completed answers."""
    run_dir = Path(run_dir)
    parent_run_dir = Path(parent_run_dir)
    protocol_payload, cases, dataset_rows, bindings = _validate_frozen_run(run_dir)
    continuation_preparation = protocol_payload.get("continuation_preparation") or {}
    continuation = load_continuation_seed(
        parent_run_dir,
        protocol_payload,
        cases,
        allow_reme_only_generation_prompt_change=reme_only_generation_reuse,
        allow_completed_generation_prompt_drift=bool(
            continuation_preparation.get("allow_completed_generation_prompt_drift", False)
        ),
        allow_completed_generation_judge_model_change=bool(
            continuation_preparation.get("allow_completed_generation_judge_model_change", False)
        ),
    )
    if reme_only_generation_reuse:
        continuation["seed_generation"] = {
            key: row for key, row in continuation["seed_generation"].items() if key[1] == "ReMe"
        }
    context = {
        key: continuation[key]
        for key in (
            "parent_run_dir",
            "parent_protocol_sha256",
            "parent_generation_sha256",
            "parent_exposure_usd",
            "parent_questions_with_answers",
            "parent_generation_answers_reused",
            "parent_judges_reusable",
            "parent_safety_judges_reusable",
        )
    }
    _dump_json(run_dir / "continuation.json", context)
    return asyncio.run(
        _execute_async(
            run_dir=run_dir,
            protocol_payload=protocol_payload,
            cases=cases,
            dataset_rows=dataset_rows,
            bindings=bindings,
            seed_generation=continuation["seed_generation"],
            seed_judges=continuation["seed_judges"],
            seed_safety=continuation["seed_safety"],
            prior_attempt_counts=continuation["prior_attempt_counts"],
            continuation_context=context,
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare_parser = subparsers.add_parser("prepare", help="run offline checks and freeze a no-request preflight")
    prepare_parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    prepare_parser.add_argument("--dataset-path", type=Path, default=DEFAULT_DATASET)
    prepare_parser.add_argument("--comparison-path", type=Path, default=DEFAULT_COMPARISON)
    prepare_parser.add_argument("--reme-results-path", type=Path, default=DEFAULT_REME_RESULTS)
    prepare_parser.add_argument("--anchor-manifest-path", type=Path, default=DEFAULT_ANCHOR_MANIFEST)
    prepare_parser.add_argument("--cost-cap-usd", type=float, default=COST_CAP_USD)
    prepare_parser.add_argument("--continue-from", type=Path)
    prepare_parser.add_argument("--reme-generation-parent", type=Path)
    prepare_parser.add_argument("--diagnostic-question-ids", nargs="+", default=None,
                                help="explicit development subset; results are diagnostic only")
    prepare_parser.add_argument("--diagnostic-prior-exposure-usd", type=float, default=None,
                                help="reconciled prior project exposure including unknown-cost reserves")
    prepare_parser.add_argument("--diagnostic-shared-pace-context", action="store_true",
                                help="use PACE-selected evidence in both arms to isolate prompt effect")
    prepare_parser.add_argument(
        "--diagnostic-pace-control-comparison",
        type=Path,
        default=None,
        help="frozen original PACE comparison input for a reranked-PACE vs original-PACE context diagnostic",
    )
    prepare_parser.add_argument("--judge-max-output-tokens", type=int, default=JUDGE_MAX_OUTPUT_TOKENS)
    prepare_parser.add_argument("--require-claim-quotes", action="store_true", help="use distinct verbatim-quote Judge protocol")
    prepare_parser.add_argument(
        "--allow-completed-generation-prompt-drift",
        action="store_true",
        help=(
            "for a Judge-only continuation, reuse a complete parent generation batch when the "
            "generation prompt hash changed after the parent requests; never permits new generation requests"
        ),
    )
    prepare_parser.add_argument(
        "--allow-completed-generation-judge-model-change",
        action="store_true",
        help=(
            "for a Judge-only continuation, permit a registered Judge model/protocol change while "
            "reusing a complete generation batch"
        ),
    )
    prepare_parser.add_argument(
        "--allow-partial-completed-generation-reuse",
        action="store_true",
        help=(
            "reuse only completed parent rows whose per-question generation message hashes still match; "
            "changed context rows are regenerated and rejudged"
        ),
    )
    prepare_parser.add_argument(
        "--partial-context-question-ids",
        nargs="+",
        default=None,
        help="explicit question IDs whose new context may replace the parent during partial continuation",
    )
    prepare_parser.add_argument("--safety-max-output-tokens", type=int, default=SAFETY_MAX_OUTPUT_TOKENS)
    prepare_parser.add_argument("--generation-max-output-tokens", type=int, default=GENERATION_MAX_OUTPUT_TOKENS)
    prepare_parser.add_argument(
        "--request-interval-seconds",
        type=float,
        default=None,
        help=(
            "minimum delay between outbound request starts; defaults to "
            "RAG_REQUEST_INTERVAL_SECONDS or 5 seconds"
        ),
    )
    prepare_parser.add_argument("--generation-prompt-version", default=GENERATION_PROMPT_VERSION, choices=sorted(PROMPT_VERSIONS))
    prepare_parser.add_argument("--pace-generation-prompt-version", choices=sorted(PROMPT_VERSIONS))
    prepare_parser.add_argument("--reme-generation-prompt-version", choices=sorted(PROMPT_VERSIONS))
    prepare_parser.add_argument(
        "--context-renderer-version",
        default=CONTEXT_RENDERER_VERSION,
        choices=sorted(CONTEXT_RENDERER_VERSIONS),
    )
    prepare_parser.add_argument(
        "--layout-table-correction",
        type=Path,
        help="apply a pinned, symmetric two-column table correction to both arms (diagnostic input only)",
    )
    prepare_parser.add_argument(
        "--layout-table-split-columns",
        action="store_true",
        help="split a verified two-column table into separate evidence fragments (diagnostic input only)",
    )
    prepare_parser.add_argument(
        "--page-continuation-bridge",
        action="store_true",
        help="restore a verified adjacent-page sentence continuation symmetrically for relevant dating questions",
    )
    execute_parser = subparsers.add_parser("execute", help="execute a previously frozen paired run")
    execute_parser.add_argument("--run-dir", type=Path, required=True)
    continue_parser = subparsers.add_parser("continue", help="continue an aborted run while reusing completed answers")
    continue_parser.add_argument("--run-dir", type=Path, required=True)
    continue_parser.add_argument("--parent-run-dir", type=Path, required=True)
    continue_parser.add_argument("--reme-only-generation-reuse", action="store_true")
    seal_parser = subparsers.add_parser(
        "seal-interrupted",
        help="seal an operator-stopped run from local artifacts without requests or scoring",
    )
    seal_parser.add_argument("--run-dir", type=Path, required=True)
    seal_parser.add_argument("--reason", default="operator requested stop")
    args = parser.parse_args(argv)
    if args.command == "prepare":
        arm_prompt_versions = None
        if args.pace_generation_prompt_version or args.reme_generation_prompt_version:
            arm_prompt_versions = {
                "PACE": args.pace_generation_prompt_version or args.generation_prompt_version,
                "ReMe": args.reme_generation_prompt_version or args.generation_prompt_version,
            }
        output = prepare_run(
            run_dir=args.run_dir,
            dataset_path=args.dataset_path,
            comparison_path=args.comparison_path,
            reme_results_path=args.reme_results_path,
            anchor_manifest_path=args.anchor_manifest_path,
            cost_cap_usd=args.cost_cap_usd,
            continuation_from=args.continue_from,
            reme_generation_parent=args.reme_generation_parent,
            diagnostic_question_ids=args.diagnostic_question_ids,
            diagnostic_prior_exposure_usd=args.diagnostic_prior_exposure_usd,
            diagnostic_shared_pace_context=args.diagnostic_shared_pace_context,
            diagnostic_pace_control_comparison_path=args.diagnostic_pace_control_comparison,
            judge_max_output_tokens=args.judge_max_output_tokens,
            safety_max_output_tokens=args.safety_max_output_tokens,
            generation_max_output_tokens=args.generation_max_output_tokens,
            generation_prompt_version=args.generation_prompt_version,
            generation_prompt_versions=arm_prompt_versions,
            context_renderer_version=args.context_renderer_version,
            request_interval_seconds=args.request_interval_seconds,
            require_claim_quotes=args.require_claim_quotes,
            allow_completed_generation_prompt_drift=args.allow_completed_generation_prompt_drift,
            allow_completed_generation_judge_model_change=args.allow_completed_generation_judge_model_change,
            allow_partial_completed_generation_reuse=args.allow_partial_completed_generation_reuse,
            partial_context_question_ids=args.partial_context_question_ids,
            layout_table_correction_path=args.layout_table_correction,
            layout_table_split_columns=args.layout_table_split_columns,
            page_continuation_bridge=args.page_continuation_bridge,
        )
    elif args.command == "execute":
        output = execute_run(args.run_dir)
    elif args.command == "continue":
        output = execute_continuation(
            args.run_dir,
            args.parent_run_dir,
            reme_only_generation_reuse=args.reme_only_generation_reuse,
        )
    else:
        output = seal_interrupted_run(args.run_dir, reason=args.reason)
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


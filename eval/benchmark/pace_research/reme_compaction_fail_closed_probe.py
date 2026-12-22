"""Offline probe for fail-closed async ReMe compaction errors."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole
from prenatal_rag.service.contracts import Coverage, SearchRequest, SearchResponse, VerifyResponse
from pace_runtime import qa

REPO = Path(__file__).resolve().parents[3]
DEFAULT_OUT = REPO / "docs/archive/2026-12-02/pace-reme-compaction-fail-closed-probe-v1.json"


def _item() -> EvidencePackageItem:
    text = "The threshold is 45-84 mm."
    return EvidencePackageItem(
        index=1,
        anchor_id="101",
        source_id="Guide-A",
        bucket=EvidenceBucket.PRIMARY_SUPPORT.value,
        role_status="reviewed_verified",
        applicability=Applicability.APPLICABLE.value,
        roles=(EvidenceRole.GUIDELINE.value,),
        version_status="current_verified",
        version_basis="compaction-probe",
        comparison_group=None,
        comparison_side=None,
        supersedes=None,
        clause_id=None,
        selection_step=1,
        text=text,
        text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        line=f"[E1] (来源:Guide-A) {text}",
        line_tokens=8,
    )


class _Client:
    def __init__(self) -> None:
        self.search_calls = 0
        self.verify_calls = 0
        self.response = SearchResponse(
            question="What is the threshold?",
            items=(_item(),),
            coverage=Coverage(facets=("threshold",)),
            budget={"k": 1, "token_budget": 256, "required_roles": [EvidenceRole.GUIDELINE.value]},
            trace=({"stage": "facet_evidence_attribution", "facet_evidence_indices": {"threshold": [1]}},),
            fingerprint="compaction-probe",
            evidence_block="[E1] (来源:Guide-A) The threshold is 45-84 mm.",
            schema_version="pace-kb-v2",
        )

    def search(self, _request: SearchRequest) -> SearchResponse:
        self.search_calls += 1
        return self.response

    def verify(self, _request: Any) -> VerifyResponse:
        self.verify_calls += 1
        raise AssertionError("verify must not run after compaction failure")


async def _run_entrypoint(entrypoint: Any, client: _Client, events: list[str]) -> dict[str, Any]:
    async def failing_compact(**_kwargs: Any) -> list[dict[str, Any]]:
        events.append("compaction")
        raise RuntimeError("synthetic compaction failure")

    original_compact = qa.compact_history
    original_step = qa.create_reme_compaction_step
    qa.compact_history = failing_compact
    qa.create_reme_compaction_step = lambda **_kwargs: object()
    try:
        async def generate(_messages: list[dict[str, Any]]) -> str:
            events.append("generation")
            raise AssertionError("generation must not run after compaction failure")

        try:
            await entrypoint(
                client,
                SearchRequest(question="What is the threshold?", k=1, token_budget=256),
                history=(),
                source_refs={},
                recover_source=lambda _ref: "",
                eligible_tool_names=(),
                decision_model=object(),
                token_counter=lambda _messages: 1,
                max_input_tokens=128,
                generate=generate,
                safety_required=False,
            )
        except RuntimeError as exc:
            return {"status": "raised_expected", "error": str(exc)}
        return {"status": "did_not_raise", "error": ""}
    finally:
        qa.compact_history = original_compact
        qa.create_reme_compaction_step = original_step


def run(*, out: Path | None = DEFAULT_OUT) -> dict[str, Any]:
    clients = {"run_qa": _Client(), "run_qa_with_reme": _Client()}
    events: dict[str, list[str]] = {name: [] for name in clients}
    outcomes = {
        "run_qa": asyncio.run(_run_entrypoint(qa.run_qa, clients["run_qa"], events["run_qa"])),
        "run_qa_with_reme": asyncio.run(
            _run_entrypoint(qa.run_qa_with_reme, clients["run_qa_with_reme"], events["run_qa_with_reme"])
        ),
    }
    errors: list[str] = []
    for name, client in clients.items():
        if outcomes[name]["status"] != "raised_expected":
            errors.append(f"{name}_did_not_fail_closed")
        if client.verify_calls:
            errors.append(f"{name}_verify_called")
        if events[name] != ["compaction"]:
            errors.append(f"{name}_unexpected_events:{events[name]}")
    payload = {
        "artifact": "pace-reme-compaction-fail-closed-probe",
        "status": "passed_local_offline" if not errors else "failed_local_offline",
        "external_requests": 0,
        "outcomes": outcomes,
        "events": events,
        "search_calls": {name: client.search_calls for name, client in clients.items()},
        "verify_calls": {name: client.verify_calls for name, client in clients.items()},
        "errors": errors,
        "limitations": [
            "Synthetic compaction failure; verifies async fail-closed flow, not semantic quality.",
            "No model, ReMe SDK or external service was invoked.",
        ],
    }
    if out is not None:
        out = Path(out)
        if out.exists():
            raise FileExistsError(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    result = run(out=args.out)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "passed_local_offline" else 1


if __name__ == "__main__":
    raise SystemExit(main())


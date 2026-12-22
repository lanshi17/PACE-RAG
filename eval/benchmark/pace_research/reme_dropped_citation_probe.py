"""Offline probe that rejects citations to evidence dropped by ReMe."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import SearchRequest, SearchResponse, VerifyRequest, verify
from prenatal_rag.service.contracts import Coverage, VerifyResponse
from pace_runtime import qa

REPO = Path(__file__).resolve().parents[3]
DEFAULT_OUT = REPO / "docs/archive/2026-12-02/pace-reme-dropped-citation-probe-v1.json"


def _item(index: int, anchor_id: int, source_id: str, text: str) -> EvidencePackageItem:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return EvidencePackageItem(
        index=index,
        anchor_id=str(anchor_id),
        source_id=source_id,
        bucket=EvidenceBucket.PRIMARY_SUPPORT.value,
        role_status="reviewed_verified",
        applicability=Applicability.APPLICABLE.value,
        roles=(EvidenceRole.GUIDELINE.value,),
        version_status="current_verified",
        version_basis="dropped-citation-probe",
        comparison_group=None,
        comparison_side=None,
        supersedes=None,
        clause_id=None,
        selection_step=index,
        text=text,
        text_sha256=digest,
        line=f"[E{index}] (来源:{source_id}) {text}",
        line_tokens=4,
    )


class _Client:
    def __init__(self, store: EvidenceStore, response: SearchResponse) -> None:
        self.store = store
        self.response = response
        self.verify_calls = 0

    def search(self, _request: SearchRequest) -> SearchResponse:
        return self.response

    def verify(self, request: VerifyRequest) -> VerifyResponse:
        self.verify_calls += 1
        return verify(request, store=self.store)


class _DropFirstOptimizer:
    def optimize_response(self, response: SearchResponse) -> SearchResponse:
        kept = response.items[1:]
        return replace(
            response,
            items=kept,
            evidence_block="\n\n".join(item.line for item in kept),
            trace=(
                *response.trace,
                {
                    "stage": "context_optimization",
                    "optimizer": "ReMeContextOptimizer",
                    "evidence_label_policy": "preserve_package_indices",
                    "input_indices": [item.index for item in response.items],
                    "selected_indices": [item.index for item in kept],
                    "evidence_block_indices": [item.index for item in kept],
                    "dropped_indices": [response.items[0].index],
                },
            ),
        )


def run(*, out: Path | None = DEFAULT_OUT) -> dict[str, Any]:
    original_optimizer = qa.ReMeContextOptimizer
    qa.ReMeContextOptimizer = _DropFirstOptimizer
    try:
        with TemporaryDirectory(prefix="pace-dropped-citation-") as temp:
            with EvidenceStore(Path(temp) / "store") as store:
                store.ingest_document("Guide-A", "## Page 1\n\nFirst evidence.\n", family_id="Guide-A")
                store.ingest_document("Guide-B", "## Page 1\n\nSecond evidence.\n", family_id="Guide-B")
                chunks = list(store.iter_chunks())
                first, second = chunks
                items = (
                    _item(1, first.anchor_id, first.source_id, first.text),
                    _item(2, second.anchor_id, second.source_id, second.text),
                )
                response = SearchResponse(
                    question="Which evidence applies?",
                    items=items,
                    coverage=Coverage(facets=("evidence",)),
                    budget={"k": 2, "token_budget": 256, "required_roles": [EvidenceRole.GUIDELINE.value]},
                    trace=({"stage": "facet_evidence_attribution", "facet_evidence_indices": {"evidence": [1, 2]}},),
                    fingerprint="dropped-citation-probe",
                    evidence_block="\n\n".join(item.line for item in items),
                    schema_version="pace-kb-v2",
                )
                client = _Client(store, response)
                outcomes: dict[str, Any] = {}
                for name, answer in (
                    ("dropped_e1", "First evidence [E1]."),
                    ("kept_e2", "Second evidence [E2]."),
                ):
                    decision = qa.run_qa_local_experiment(
                        client,
                        SearchRequest(question="Which evidence applies?", k=2, token_budget=256),
                        generate=lambda _system, _user, value=answer: value,
                        safety_required=False,
                    )
                    outcomes[name] = {
                        "answer": answer,
                        "optimized_indices": [item.index for item in decision.search.items],
                        "citation_status": decision.decision.verdict.citations.get("status"),
                        "claim_binding_safe": decision.decision.verdict.claim_binding.get("safe_to_publish"),
                        "published": decision.published,
                        "reason": decision.decision.reason,
                    }
                verify_calls = client.verify_calls
    finally:
        qa.ReMeContextOptimizer = original_optimizer
    errors: list[str] = []
    if outcomes["dropped_e1"]["optimized_indices"] != [2]:
        errors.append("dropped_arm_not_reme_optimized")
    if outcomes["dropped_e1"]["citation_status"] != "out_of_range" or outcomes["dropped_e1"]["published"]:
        errors.append("dropped_citation_was_not_blocked")
    if outcomes["kept_e2"]["citation_status"] != "mapped" or not outcomes["kept_e2"]["published"]:
        errors.append("kept_citation_did_not_map")
    payload = {
        "artifact": "pace-reme-dropped-citation-probe",
        "status": "passed_local_offline" if not errors else "failed_local_offline",
        "external_requests": 0,
        "outcomes": outcomes,
        "verify_calls": verify_calls,
        "errors": errors,
        "limitations": [
            "Synthetic EvidenceStore and optimizer override; verifies citation boundary behavior, not semantic quality.",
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


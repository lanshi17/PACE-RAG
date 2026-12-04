"""Offline application-level probe for the mandatory ReMe QA path."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole
from prenatal_rag.service.contracts import Coverage, SearchRequest, SearchResponse, VerifyResponse
from reme_pace_adapter import qa
from reme_pace_adapter.context import ReMeContextOptimizer

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "docs/2026-12-02/pace-reme-qa-runtime-contract-probe-v1.json"


def _item(index: int, anchor_id: int, text: str) -> EvidencePackageItem:
    import hashlib

    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return EvidencePackageItem(
        index=index,
        anchor_id=str(anchor_id),
        source_id=f"guide-{index}",
        bucket=EvidenceBucket.PRIMARY_SUPPORT.value,
        role_status="reviewed_verified",
        applicability=Applicability.APPLICABLE.value,
        roles=(EvidenceRole.GUIDELINE.value,),
        version_status="current_verified",
        version_basis="runtime-probe",
        comparison_group=None,
        comparison_side=None,
        supersedes=None,
        clause_id=None,
        selection_step=index,
        text=text,
        text_sha256=digest,
        line=f"[E{index}] (来源:guide-{index}) {text}",
        line_tokens=8,
    )


class _Client:
    def __init__(self) -> None:
        self.items = (_item(1, 101, "First evidence."), _item(2, 202, "Second evidence."))
        self.verified_items: tuple[EvidencePackageItem, ...] | None = None

    def search(self, request: SearchRequest) -> SearchResponse:
        return SearchResponse(
            question=request.question,
            items=self.items,
            coverage=Coverage(facets=("evidence",)),
            budget={"k": 2, "token_budget": 256, "required_roles": [EvidenceRole.GUIDELINE.value]},
            trace=({"stage": "facet_evidence_attribution", "facet_evidence_indices": {"evidence": [1, 2]}},),
            fingerprint="runtime-probe",
            evidence_block="\n\n".join(item.line for item in self.items),
            schema_version="pace-kb-v2",
        )

    def verify(self, request: Any) -> VerifyResponse:
        self.verified_items = tuple(request.items)
        return VerifyResponse(
            citations={"status": "mapped"},
            version={"status": "no_superseded_citations"},
            safety={"status": "safety_skipped"},
            publishable=True,
            claim_binding={"safe_to_publish": True},
        )


def run(*, out: Path | None = DEFAULT_OUT) -> dict[str, Any]:
    client = _Client()
    original = qa.ReMeContextOptimizer

    class _ReorderingOptimizer(ReMeContextOptimizer):
        def optimize(self, request: Any) -> Any:
            result = super().optimize(request)
            return replace(result, selected=tuple(reversed(result.selected)))

    qa.ReMeContextOptimizer = _ReorderingOptimizer
    events: list[str] = []
    try:
        def generate(system: str, user: str) -> str:
            events.append("generation")
            if "[E2]" not in user or "[E1]" not in user:
                raise AssertionError("optimized evidence block did not reach generator")
            return "The second evidence is cited first [E2]."

        result = qa.run_qa_local_experiment(
            client,
            SearchRequest(question="Which evidence applies?", k=2, token_budget=256),
            generate=generate,
            safety_required=False,
        )
    finally:
        qa.ReMeContextOptimizer = original
    errors: list[str] = []
    if result.search.items[0].index != 2:
        errors.append("optimized_search_items_not_reordered")
    if client.verified_items is None or tuple(item.index for item in client.verified_items) != (2, 1):
        errors.append("verify_did_not_receive_optimized_items")
    if result.answer != "The second evidence is cited first [E2].":
        errors.append("answer_not_returned")
    if events != ["generation"]:
        errors.append(f"unexpected_events:{events}")
    payload = {
        "artifact": "pace-reme-qa-runtime-contract-probe",
        "status": "passed_local_offline" if not errors else "failed_local_offline",
        "external_requests": 0,
        "route": "run_qa_local_experiment -> PACE search -> ReMeContextOptimizer -> generation -> PACE verify",
        "optimized_item_indices": [item.index for item in result.search.items],
        "verified_item_indices": [item.index for item in client.verified_items or ()],
        "published": result.published,
        "generation_events": events,
        "errors": errors,
        "limitations": [
            "Synthetic client and local optimizer override; verifies object flow, not semantic answer quality.",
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


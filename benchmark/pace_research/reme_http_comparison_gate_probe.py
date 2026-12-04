"""Loopback HTTP probe for fail-closed comparison coverage metadata."""

from __future__ import annotations

import argparse
import hashlib
import json
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import Coverage, SearchRequest, SearchResponse
from prenatal_rag.service.http import PaceKbHttpService, serve
from reme_pace_adapter.client import HttpPaceKbClient
from reme_pace_adapter.context import ReMeContextOptimizer
from reme_pace_adapter.gate import verify_and_decide

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "docs/2026-12-02/pace-reme-http-comparison-gate-probe-v1.json"


def _item(index: int, anchor_id: int, source_id: str, text: str, side: str) -> EvidencePackageItem:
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
        version_basis="comparison-http-probe",
        comparison_group="threshold",
        comparison_side=side,
        supersedes=None,
        clause_id=None,
        selection_step=index,
        text=text,
        text_sha256=digest,
        line=f"[E{index}] (来源:{source_id}; 比较:threshold/{side}) {text}",
        line_tokens=8,
    )


def run(*, out: Path | None = DEFAULT_OUT) -> dict[str, Any]:
    with TemporaryDirectory(prefix="pace-http-comparison-") as temp:
        store = EvidenceStore(Path(temp) / "store")
        store.ingest_document("Guide-Old", "## Page 1\n\nThreshold is 6 mm.\n", family_id="Guide-Old")
        store.ingest_document("Guide-New", "## Page 1\n\nThreshold is 8 mm.\n", family_id="Guide-New")
        chunks = {chunk.source_id: chunk for chunk in store.iter_chunks()}
        items = (
            _item(1, chunks["Guide-Old"].anchor_id, "Guide-Old", chunks["Guide-Old"].text, "old"),
            _item(2, chunks["Guide-New"].anchor_id, "Guide-New", chunks["Guide-New"].text, "new"),
        )
        response = SearchResponse(
            question="Compare old and current thresholds.",
            items=items,
            coverage=Coverage(
                facets=("comparison",),
                incomplete_reasons=("comparison_relations_unverified",),
            ),
            budget={"k": 2, "token_budget": 1024, "required_roles": [EvidenceRole.GUIDELINE.value]},
            trace=({"stage": "facet_evidence_attribution", "facet_evidence_indices": {"comparison": [1, 2]}},),
            fingerprint="comparison-http-probe",
            evidence_block="\n\n".join(item.line for item in items),
            schema_version="pace-kb-v2",
        )
        service = PaceKbHttpService(store=store)
        # Freeze the comparison response at the HTTP boundary; verify still
        # uses the service's real truth-store handle for citation mapping.
        service.handle_search = lambda _payload: response.as_dict()  # type: ignore[method-assign]
        server = serve(service, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        client = HttpPaceKbClient(f"http://127.0.0.1:{server.server_port}")
        try:
            roundtripped = client.search(
                SearchRequest(
                    question=response.question,
                    k=2,
                    token_budget=1024,
                    required_roles=frozenset({EvidenceRole.GUIDELINE}),
                    comparison_intent=True,
                )
            )
            optimized = ReMeContextOptimizer().optimize_response(roundtripped)
            decision = verify_and_decide(
                client,
                answer="The older and current thresholds are different [E1][E2].",
                search_response=optimized,
                safety_required=False,
            )
            errors: list[str] = []
            if "comparison_relations_unverified" not in optimized.coverage.incomplete_reasons:
                errors.append("comparison_reason_lost_after_http_or_reme")
            if decision.published or decision.reason not in {"coverage:comparison_incomplete", "citation:mapping_failed"}:
                errors.append("comparison_gate_did_not_block")
            if decision.verdict.citations.get("status") not in {"mapped", "mapping_failed"}:
                errors.append("comparison_citations_not_checked")
            payload = {
                "artifact": "pace-reme-http-comparison-gate-probe",
                "status": "passed_local_offline" if not errors else "failed_local_offline",
                "external_requests": 0,
                "transport": "loopback-only",
                "roundtripped_indices": [item.index for item in roundtripped.items],
                "optimized_indices": [item.index for item in optimized.items],
                "roundtripped_incomplete_reasons": list(roundtripped.coverage.incomplete_reasons),
                "optimized_incomplete_reasons": list(optimized.coverage.incomplete_reasons),
                "citation_status": decision.verdict.citations.get("status"),
                "published": decision.published,
                "reason": decision.reason,
                "errors": errors,
                "limitations": [
                    "Loopback HTTP with synthetic comparison metadata; no external network or model was used.",
                    "The probe verifies transport and publication gating, not semantic comparison correctness.",
                ],
            }
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
            store.close()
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


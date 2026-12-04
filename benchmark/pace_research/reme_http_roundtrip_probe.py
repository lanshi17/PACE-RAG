"""Offline loopback probe for PACE HTTP -> ReMe -> PACE verify roundtrip."""

from __future__ import annotations

import argparse
import hashlib
import json
import threading
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest
from prenatal_rag.service.http import PaceKbHttpService, serve
from reme_pace_adapter.client import HttpPaceKbClient
from reme_pace_adapter.context import ReMeContextOptimizer
from reme_pace_adapter.gate import verify_and_decide

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "docs/2026-12-02/pace-reme-http-roundtrip-probe-v1.json"


class _ReverseOptimizer(ReMeContextOptimizer):
    def optimize(self, request: Any) -> Any:
        result = super().optimize(request)
        # Keep only the second package item so the sparse PACE index survives
        # transport while the first item becomes an explicitly dropped cite.
        return replace(result, selected=(result.selected[-1],))


def run(*, out: Path | None = DEFAULT_OUT) -> dict[str, Any]:
    with TemporaryDirectory(prefix="pace-http-roundtrip-") as temp:
        store = EvidenceStore(Path(temp) / "store")
        store.ingest_document("Guide-A", "## Page 1\n\nThreshold is 45-84 mm.\n", family_id="Guide-A")
        store.ingest_document("Guide-B", "## Page 1\n\nMeasure in a midsagittal plane.\n", family_id="Guide-B")
        chunks = tuple(store.iter_chunks())
        keys = tuple(f"projection-{chunk.anchor_id:06d}" for chunk in chunks)
        service = PaceKbHttpService(
            store=store,
            bridge=OverlapBridge({key: chunk.anchor_id for key, chunk in zip(keys, chunks, strict=True)}),
            vectors=VectorIndex(keys, [[1.0, 0.0] for _ in chunks]),
            embed_query=lambda _query: [1.0, 0.0],
            source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
        )
        server = serve(service, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        client = HttpPaceKbClient(f"http://127.0.0.1:{server.server_port}")
        try:
            request = SearchRequest(
                question="What threshold and measurement plane are used?",
                k=2,
                token_budget=2048,
                required_roles=frozenset({EvidenceRole.GUIDELINE}),
            )
            response = client.search(request)
            optimizer = _ReverseOptimizer()
            optimized = optimizer.optimize_response(response)
            item_indices = [item.index for item in optimized.items]
            line_hashes = [hashlib.sha256(item.text.encode("utf-8")).hexdigest() for item in optimized.items]
            kept_index = optimized.items[0].index if optimized.items else -1
            dropped_indices = [item.index for item in response.items if item.index not in item_indices]
            answer = f"Measure in a midsagittal plane [E{kept_index}]."
            decision = verify_and_decide(client, answer=answer, search_response=optimized, safety_required=False)
            dropped_index = dropped_indices[0] if dropped_indices else -1
            invalid = verify_and_decide(client, answer=f"Unsupported claim [E{dropped_index}].", search_response=optimized, safety_required=False)
            errors: list[str] = []
            if len(response.items) < 2 or not all(item.line for item in response.items):
                errors.append("http_roundtrip_lost_rendered_line")
            if any(
                item.text_sha256 != hashlib.sha256(item.text.encode("utf-8")).hexdigest()
                or not item.line.startswith(f"[E{item.index}]")
                for item in response.items
            ):
                errors.append("http_roundtrip_identity_or_line_mismatch")
            if len(item_indices) != 1 or not dropped_indices:
                errors.append("optimizer_did_not_drop_to_single_sparse_item")
            if item_indices == [1]:
                errors.append("fixture_did_not_preserve_sparse_index")
            if decision.verdict.citations.get("status") != "mapped" or not decision.verdict.claim_binding.get("safe_to_publish"):
                errors.append("optimized_http_evidence_did_not_verify")
            if invalid.published or invalid.verdict.citations.get("status") != "out_of_range":
                errors.append("dropped_http_citation_not_blocked")
            payload = {
                "artifact": "pace-reme-http-roundtrip-probe",
                "status": "passed_local_offline" if not errors else "failed_local_offline",
                "external_requests": 0,
                "transport": "loopback-only",
                "schema_version": response.schema_version,
                "response_item_indices": [item.index for item in response.items],
                "optimized_item_indices": item_indices,
                "dropped_item_indices": dropped_indices,
                "optimized_text_hashes": line_hashes,
                "evidence_block_contains_lines": all(item.line in optimized.evidence_block for item in optimized.items),
                "valid_decision": {"published": decision.published, "reason": decision.reason, "citation_status": decision.verdict.citations.get("status"), "claim_binding_safe": decision.verdict.claim_binding.get("safe_to_publish")},
                "dropped_citation_decision": {"index": dropped_index, "published": invalid.published, "reason": invalid.reason, "citation_status": invalid.verdict.citations.get("status")},
                "errors": errors,
                "limitations": [
                    "Loopback HTTP and synthetic local store only; no external network or model was used.",
                    "This verifies transport/identity/gate parity, not semantic answer quality.",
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


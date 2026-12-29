"""Offline probe for publication behavior with an explicit old/new comparison."""
from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from prenatal_rag.application.answer import verification_block_reason
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import VerifyRequest, verify


def _item(index: int, *, old: bool, anchor_id: int, replacement_anchor_id: int | None = None) -> EvidencePackageItem:
    text = ("The threshold is 6 mm.\n" if old else "The threshold is 8 mm.\n")
    return EvidencePackageItem(
        index=index, anchor_id=str(anchor_id), source_id="guide-old" if old else "guide-new",
        bucket="primary_support", role_status="reviewed", applicability="Applicable",
        roles=("guideline",), version_status="clause_superseded" if old else "current_verified",
        version_basis="fixture", comparison_group="threshold", comparison_side="old" if old else "new",
        supersedes={"scope": "clause", "target_source_id": "guide-new", "target_anchor_id": str(replacement_anchor_id), "target_clause": "A"} if old else None,
        clause_id="A", selection_step=index, text=text,
        text_sha256=hashlib.sha256(text.encode()).hexdigest(),
        line=f"[E{index}] {text}", line_tokens=5,
        evidence_level="level_1",
    )


def run() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="pace-version-mixed-probe-") as temp_dir:
        with EvidenceStore(Path(temp_dir) / "store") as store:
            store.ingest_document("guide-old", "## Page 1\n\nThe threshold is 6 mm.\n", family_id="guide-old")
            store.ingest_document("guide-new", "## Page 1\n\nThe threshold is 8 mm.\n", family_id="guide-new")
            chunks = {chunk.source_id: chunk for chunk in store.iter_chunks()}
            items = (_item(1, old=True, anchor_id=chunks["guide-old"].anchor_id, replacement_anchor_id=chunks["guide-new"].anchor_id), _item(2, old=False, anchor_id=chunks["guide-new"].anchor_id))
            cases = {
                "old_only": "The threshold is 6 mm [E1].",
                "mixed_old_conclusion": "The threshold is 6 mm [E1][E2].",
                "mixed_explicit_comparison": "Older guidance says 6 mm, while current guidance says 8 mm [E1][E2].",
            }
            rows = []
            for name, answer in cases.items():
                verdict = verify(VerifyRequest(answer=answer, items=items, safety_required=False), store=store)
                rows.append({
                    "case": name,
                    "answer": answer,
                    "version_status": verdict.version["status"],
                    "citation_status": verdict.citations["status"],
                    "claim_binding_safe": verdict.claim_binding["safe_to_publish"],
                    "service_publishable": verdict.publishable,
                    "publication_block_reason": verification_block_reason(verdict, safety_required=False),
                })
    return {
        "artifact": "pace-version-mixed-comparison-probe",
        "status": "completed_local_offline",
        "external_requests": 0,
        "rows": rows,
        "limitations": ["Synthetic version fixtures; semantic support is unverified.", "No model or external request was used."],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    payload = run()
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(payload["rows"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Offline runtime probe for ReMe reorder and PACE citation-label parity."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from types import MethodType
from typing import Any

from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole
from prenatal_rag.service.contracts import Coverage, SearchResponse
from reme_pace_adapter.context import ReMeContextOptimizer
from reme_pace_adapter.prompt import generation_messages
from prenatal_rag.citation_syntax import extract_citations

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "docs/2026-12-02/pace-reme-runtime-label-probe-v1.json"


def _item(index: int, anchor_id: int, text: str) -> EvidencePackageItem:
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


def run(*, out: Path | None = DEFAULT_OUT) -> dict[str, Any]:
    response = SearchResponse(
        question="Which evidence applies?",
        items=(_item(1, 101, "First evidence."), _item(2, 202, "Second evidence.")),
        coverage=Coverage(facets=("evidence",)),
        budget={"k": 2, "token_budget": 256, "required_roles": [EvidenceRole.GUIDELINE.value]},
        trace=({"stage": "facet_evidence_attribution", "facet_evidence_indices": {"evidence": [1, 2]}},),
        fingerprint="runtime-probe",
        evidence_block="[E1] (来源:guide-1) First evidence.\n\n[E2] (来源:guide-2) Second evidence.",
        schema_version="pace-kb-v2",
    )
    optimizer = ReMeContextOptimizer()
    original_optimize = optimizer.optimize

    def reverse_selected(self: ReMeContextOptimizer, request: Any) -> Any:
        result = original_optimize(request)
        return replace(result, selected=tuple(reversed(result.selected)))

    optimizer.optimize = MethodType(reverse_selected, optimizer)
    optimized = optimizer.optimize_response(response)
    system, user = generation_messages(optimized)
    labels = extract_citations(optimized.evidence_block)
    selected_indices = tuple(item.index for item in optimized.items)
    trace = optimized.trace[-1]
    errors: list[str] = []
    if selected_indices != (2, 1):
        errors.append(f"unexpected_reordered_indices:{selected_indices}")
    if labels != (2, 1):
        errors.append(f"evidence_block_labels_do_not_follow_package_indices:{labels}")
    if optimized.evidence_block not in user:
        errors.append("generation_prompt_does_not_contain_optimized_evidence_block")
    if trace.get("evidence_label_policy") != "preserve_package_indices":
        errors.append("missing_label_policy_trace")
    if tuple(trace.get("evidence_block_indices", ())) != selected_indices:
        errors.append("trace_evidence_block_indices_mismatch")
    result = {
        "artifact": "pace-reme-runtime-label-probe",
        "status": "passed_local_offline" if not errors else "failed_local_offline",
        "external_requests": 0,
        "forced_reorder": True,
        "input_indices": [1, 2],
        "optimized_indices": list(selected_indices),
        "evidence_block_citations": list(labels),
        "prompt_contains_evidence_block": optimized.evidence_block in user,
        "trace_policy": trace.get("evidence_label_policy"),
        "trace_evidence_block_indices": trace.get("evidence_block_indices"),
        "errors": errors,
        "limitations": [
            "Synthetic local response; this verifies label/identity parity, not semantic answer quality.",
            "No model, ReMe SDK or external service was invoked.",
        ],
    }
    if out is not None:
        out = Path(out)
        if out.exists():
            raise FileExistsError(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    result = run(out=args.out)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "passed_local_offline" else 1


if __name__ == "__main__":
    raise SystemExit(main())


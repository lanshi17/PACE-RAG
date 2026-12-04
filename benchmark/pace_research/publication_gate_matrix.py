"""Deterministic publication-gate matrix for PACE/ReMe contract states.

This is a local contract probe only.  It does not call a model or change the
production gate.  The matrix makes the distinction explicit between an
unknown version relation (not proven stale), a stale/current-unavailable
relation, and an actually completed safety verdict.
"""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path
from typing import Any

from prenatal_rag.application.answer import AnswerWorkflow, verification_block_reason
from prenatal_rag.service.contracts import Coverage, SearchRequest, SearchResponse, VerifyResponse
from reme_pace_adapter.gate import verify_and_decide

VERSIONS = ("no_superseded_citations", "unknown_relations", "mixed_comparison", "stale_only", "current_unavailable")
SAFETY = (
    ("safety_checked_pass", {"status": "safety_checked", "safety_passed": True, "review_required": False}),
    ("safety_checked_review", {"status": "safety_checked", "safety_passed": True, "review_required": True}),
    ("safety_checked_fail", {"status": "safety_checked", "safety_passed": False, "review_required": False}),
    ("safety_pending", {"status": "safety_pending"}),
    ("safety_skipped", {"status": "safety_skipped"}),
)


class _Client:
    def __init__(self, verdict: VerifyResponse) -> None:
        self.verdict = verdict

    def verify(self, request: Any) -> VerifyResponse:
        return self.verdict

    def search(self, request: Any) -> SearchResponse:
        return SearchResponse(
            question=request.question, items=(), coverage=Coverage(facets=()),
            budget={}, trace=(), fingerprint="matrix", schema_version="pace-kb-v2",
        )


def _expected(version: str, safety_name: str, binding_safe: bool, citation: str) -> bool:
    return (
        citation == "mapped"
        and binding_safe
        and version in {"no_superseded_citations", "unknown_relations"}
        and safety_name == "safety_checked_pass"
    )


def run() -> dict[str, Any]:
    response = SearchResponse(
        question="matrix", items=(), coverage=Coverage(facets=()),
        budget={}, trace=(), fingerprint="matrix", schema_version="pace-kb-v2",
    )
    rows: list[dict[str, Any]] = []
    for citation, version, (safety_name, safety) , binding_safe in itertools.product(
        ("mapped", "mapping_failed"), VERSIONS, SAFETY, (True, False)
    ):
        verdict = VerifyResponse(
            citations={"status": citation}, version={"status": version},
            safety=safety, publishable=_expected(version, safety_name, binding_safe, citation),
            claim_binding={"safe_to_publish": binding_safe},
        )
        decision = verify_and_decide(
            _Client(verdict), answer="Answer [E1].", search_response=response,
            safety_required=True,
        )
        workflow = AnswerWorkflow(
            _Client(verdict),
            optimize_context=lambda result: result,
            render_prompt=lambda result: ("system", result.question),
            publication_check=lambda _answer, _result: None,
        ).run(
            SearchRequest(question="matrix"),
            generate=lambda _system, _user: "Answer [E1].",
            safety_required=True,
        )
        expected = _expected(version, safety_name, binding_safe, citation)
        rows.append({
            "citation": citation,
            "version": version,
            "safety": safety_name,
            "claim_binding_safe": binding_safe,
            "expected_published": expected,
            "observed_published": decision.published,
            "workflow_published": workflow.published,
            "reason": decision.reason,
            "verification_block_reason": verification_block_reason(verdict, safety_required=True),
        })
    mismatches = [row for row in rows if row["expected_published"] != row["observed_published"] or row["workflow_published"] != row["observed_published"]]
    by_version: dict[str, dict[str, int]] = {}
    for version in VERSIONS:
        subset = [row for row in rows if row["version"] == version]
        by_version[version] = {
            "cases": len(subset),
            "published": sum(row["observed_published"] for row in subset),
            "mismatches": sum(row in mismatches for row in subset),
        }
    return {
        "artifact": "pace-publication-gate-matrix",
        "status": "passed_local_offline" if not mismatches else "failed_local_offline",
        "external_requests": 0,
        "case_count": len(rows),
        "mismatch_count": len(mismatches),
        "by_version": by_version,
        "interpretation": {
            "unknown_relations": "allowed only when citation mapping, claim binding and completed safe verdict all pass; it does not assert version verification",
            "mixed_comparison": "blocked pending semantic review even when both sides are cited",
            "stale_or_current_unavailable": "always blocked",
            "safety_pending_or_skipped": "blocked when safety_required=true",
        },
        "rows": rows,
        "mismatches": mismatches,
        "limitations": [
            "Synthetic contract states only; no semantic or clinical correctness claim.",
            "This matrix validates existing gate behavior and does not replace expert review.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    payload = run()
    if args.out.exists():
        raise FileExistsError(args.out)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: payload[k] for k in ("status", "case_count", "mismatch_count", "by_version")}, ensure_ascii=False))
    return 0 if payload["status"] == "passed_local_offline" else 1


if __name__ == "__main__":
    raise SystemExit(main())

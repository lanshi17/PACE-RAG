"""Run the PACE deterministic verifier on frozen frontier answers, offline."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.application.answer import verification_block_reason
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import VerifyRequest, verify

PREFLIGHT = Path("docs/archive/2026-11-29/pace-frontier-answer-preflight-v2.json")
RESULTS = Path("eval/src/benchmark/results/pace_research/frontier_answer_generation_v1/results.jsonl")
STORE = Path("tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store")
OUT = Path("docs/archive/2026-11-29/pace-frontier-answer-verify.json")


def _diagnostic_blockers(verdict: Any, contract_reason: str | None) -> tuple[str, ...]:
    """List every observable blocker, ordered like the shared ReMe gate."""
    citations = verdict.citations if isinstance(verdict.citations, Mapping) else {}
    binding = verdict.claim_binding if isinstance(verdict.claim_binding, Mapping) else {}
    version = verdict.version if isinstance(verdict.version, Mapping) else {}
    safety = verdict.safety if isinstance(verdict.safety, Mapping) else {}
    blockers: list[str] = []

    citation_status = citations.get("status")
    if citation_status != "mapped":
        blockers.append(f"citation:{citation_status or 'unknown'}")

    if not binding:
        blockers.append("claim_binding:missing_from_response")
    elif binding.get("safe_to_publish") is not True:
        summary = binding.get("summary") or {}
        if summary.get("n_numeric_or_boundary_gaps"):
            blockers.append("claim_binding:numeric_or_boundary_support_gap")
        if summary.get("n_uncited_claims"):
            blockers.append("claim_binding:missing_citation")
        if not summary.get("n_numeric_or_boundary_gaps") and not summary.get("n_uncited_claims"):
            blockers.append("claim_binding:review_required")

    version_status = version.get("status")
    if version_status in {"stale_only", "current_unavailable"}:
        blockers.append(f"version:{version_status}")
    elif version_status not in {"no_superseded_citations", "unknown_relations", "mixed_comparison", "no_citations"}:
        blockers.append("version:invalid_or_unknown_status")

    safety_status = safety.get("status")
    if safety_status != "safety_checked" or safety.get("safety_passed") is not True or safety.get("review_required") is not False:
        blockers.append(f"safety:{safety_status or 'unknown'}")

    if contract_reason and contract_reason not in {"verification:not_publishable", "verification:inconsistent_verdict"}:
        blockers.append(contract_reason)
    elif contract_reason == "verification:inconsistent_verdict" and not blockers:
        blockers.append(contract_reason)
    if verdict.publishable is not True and not blockers:
        blockers.append(contract_reason or "verification:not_publishable")
    return tuple(dict.fromkeys(blockers))


def run(*, preflight_path: Path = PREFLIGHT, results_path: Path = RESULTS, out_path: Path = OUT) -> dict[str, Any]:
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    preflight = json.loads(preflight_path.read_text())
    generated = [json.loads(line) for line in results_path.read_text().splitlines() if line.strip()]
    by_id = {str(row["question_id"]): row for row in generated}
    audited: list[dict[str, Any]] = []
    with EvidenceStore(STORE, read_only=True) as store:
        for row in preflight["rows"]:
            qid = str(row["question_id"])
            answer = by_id.get(qid)
            if (
                not answer
                or answer.get("status") not in {"response_received", "reused_identical_messages"}
                or answer.get("finish_reason") != "completed"
            ):
                raise ValueError(f"missing completed answer: {qid}")
            if answer.get("messages_sha256") != row.get("messages_sha256"):
                raise ValueError(f"frozen message mismatch: {qid}")
            if answer.get("context_sha256") != row.get("context_sha256"):
                raise ValueError(f"frozen context mismatch: {qid}")
            if answer.get("status") == "reused_identical_messages":
                source = by_id.get(str(answer.get("reused_from_question_id")))
                if (
                    not source
                    or source.get("status") != "response_received"
                    or source.get("finish_reason") != "completed"
                    or source.get("messages_sha256") != answer.get("messages_sha256")
                    or source.get("text") != answer.get("text")
                ):
                    raise ValueError(f"invalid reused answer provenance: {qid}")
            bindings = row["evidence_bindings"]
            contexts = row["contexts"]
            if len(bindings) != len(contexts):
                raise ValueError(f"evidence binding count mismatch: {qid}")
            items: list[EvidencePackageItem] = []
            for rendered_index, (binding, context) in enumerate(
                zip(bindings, contexts, strict=True), 1
            ):
                if binding["label"] != f"E{rendered_index}":
                    raise ValueError(f"rendered citation binding mismatch: {qid}/E{rendered_index}")
                if (
                    context.get("anchor_id", binding["anchor_id"]) != binding["anchor_id"]
                    or context["source_id"] != binding["source_id"]
                ):
                    raise ValueError(f"evidence identity mismatch: {qid}/E{rendered_index}")
                if hashlib.sha256(str(context["text"]).encode()).hexdigest() != binding["text_sha256"]:
                    raise ValueError(f"evidence text hash mismatch: {qid}/{binding['label']}")
                index = int(str(binding["label"])[1:])
                text = str(context["text"])
                line = f"[{binding['label']}] (来源:{context['source_id']}) {text.strip()}"
                # Pre-hierarchy runs did not expose an evidence level. Preserve the
                # actual frozen input instead of retroactively grading its sources.
                level = binding.get("evidence_level")
                if level is not None and not isinstance(level, str):
                    raise ValueError(f"invalid evidence level: {qid}/E{rendered_index}")
                items.append(EvidencePackageItem(
                    index=index,
                    anchor_id=str(binding["anchor_id"]),
                    source_id=str(binding["source_id"]),
                    bucket=str(binding["bucket"]),
                    role_status="unreviewed_dev_rule",
                    applicability=str(binding["applicability"]),
                    roles=tuple(str(role) for role in binding["roles"]),
                    evidence_level=level,
                    version_status="unknown",
                    version_basis="preflight:no reviewed version relation attached",
                    comparison_group=None,
                    comparison_side=None,
                    supersedes=None,
                    clause_id=None,
                    selection_step=index,
                    text=text,
                    text_sha256=str(binding["text_sha256"]),
                    line=line,
                    line_tokens=0,
                ))
            verdict = verify(
                # Exercise the production-default publication contract. There
                # is no frozen safety verdict in this offline replay, so PACE
                # must report safety_pending and keep publication closed.
                VerifyRequest(answer=str(answer.get("text") or ""), items=items),
                store=store,
            )
            contract_reason = verification_block_reason(verdict, safety_required=True)
            blockers = _diagnostic_blockers(verdict, contract_reason)
            audited.append({
                "question_id": qid,
                "route": row.get("route", preflight.get("route")),
                "case_id": row.get("case_id"),
                "arm": row.get("arm"),
                "citation": dict(verdict.citations),
                "version": dict(verdict.version),
                "claim_binding": dict(verdict.claim_binding),
                "safety": {"status": "not_evaluated_no_safety_model_verdict", **dict(verdict.safety)},
                "safety_required": True,
                "service_publishable": verdict.publishable is True,
                "publishable": verdict.publishable is True and contract_reason is None,
                "publishable_reason": blockers[0] if blockers else "pace_gates_passed",
                "publishability_blockers": list(blockers),
            })
    summary = {
        "questions": len(audited),
        "citation_mapped": sum(row["citation"].get("status") == "mapped" for row in audited),
        "citation_mapping_failed": sum(row["citation"].get("status") == "mapping_failed" for row in audited),
        "claim_binding_safe": sum(bool(row["claim_binding"].get("safe_to_publish")) for row in audited),
        "claim_binding_review_required": sum(not bool(row["claim_binding"].get("safe_to_publish")) for row in audited),
        "version_status_counts": {},
        "safety_evaluated": False,
        "safety_pending": sum(row["safety"].get("status") == "safety_pending" for row in audited),
        "publishable_count": sum(row["publishable"] for row in audited),
        "service_publishable_count": sum(row["service_publishable"] for row in audited),
        "blocked_by_reason": {},
        "blocked_gate_counts": {},
    }
    for row in audited:
        status = str(row["version"].get("status", "unknown"))
        summary["version_status_counts"][status] = summary["version_status_counts"].get(status, 0) + 1
        if not row["publishable"]:
            reason = str(row["publishable_reason"])
            summary["blocked_by_reason"][reason] = summary["blocked_by_reason"].get(reason, 0) + 1
            for blocker in row["publishability_blockers"]:
                summary["blocked_gate_counts"][blocker] = summary["blocked_gate_counts"].get(blocker, 0) + 1
    payload = {
        "artifact": "pace-frontier-answer-verify",
        "status": "completed_offline_verify",
        "external_requests": 0,
        "preflight_sha256": hashlib.sha256(preflight_path.read_bytes()).hexdigest(),
        "generation_sha256": hashlib.sha256(results_path.read_bytes()).hexdigest(),
        "summary": summary,
        "rows": audited,
        "limitations": [
            "Safety was not evaluated because no safety-model verdict was supplied.",
            "Version relation metadata is unknown in this frozen preflight.",
            "Citation mapping proves source/span identity, not semantic entailment.",
        ],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    print(json.dumps(run(out_path=args.out), ensure_ascii=False))

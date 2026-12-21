"""Freeze answer-level prompts for the coverage-gap protected-union arm.

No model or judge requests are made. The script consumes frozen PRE retrieval
IDs, rebuilds the PACE selector with union limit 12, renders the v33 evidence
obligation prompt, and records hashes needed for a later sequential run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from benchmark.pace_research.paired_framework_run import render_generation_messages
from benchmark.pace_research.frontier_union_selector_sweep import (
    DATASET,
    HOLDOUT,
    STORE,
)
from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.evidence.joint_selection import JointSelectionConfig, select_joint
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service.candidates import build_joint_candidates
from pace_runtime.facets import plan_search_facets

OUT = Path("docs/archive/2026-11-29/pace-frontier-answer-preflight.json")
PROMPT_VERSION = "pace-v33-evidence-obligation-minimality"
UNION_LIMIT = 12
TOKEN_BUDGET = 8192
K = 16


def _sha(value: Any) -> str:
    if isinstance(value, bytes):
        data = value
    else:
        data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


def _coverage_gap(question: str, text: str) -> bool:
    baseline_terms = set(text.casefold().split())
    planned = plan_search_facets(question)
    return any(len(set(str(facet).casefold().split()) - baseline_terms) >= 3 for facet in planned[1:])


def run(*, out_path: Path = OUT) -> dict[str, Any]:
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    frozen = json.loads(HOLDOUT.read_text())
    cases = {str(row["question_id"]): row for row in json.loads(DATASET.read_text())}
    rows: list[dict[str, Any]] = []
    with EvidenceStore(STORE, read_only=True) as store:
        chunks = tuple(store.iter_chunks())
        by_anchor = {int(chunk.anchor_id): chunk for chunk in chunks}
        conditions = {int(chunk.anchor_id): store.conditions_for(chunk.anchor_id) for chunk in chunks}
        for item in frozen["rows"]:
            qid = str(item["question_id"])
            question = str(cases[qid]["question"])
            baseline_ids = list(item["baseline_anchor_ids"])
            corrective_ids = list(item["corrective_anchor_ids"])
            baseline_text = " ".join(by_anchor[a].text for a in baseline_ids if a in by_anchor)
            # The experiment arm under test: coverage-gap-only, protected union,
            # candidate limit 12. Agreement is retained as a diagnostic field
            # but does not trigger this arm.
            triggered = _coverage_gap(question, baseline_text)
            ranking = list(dict.fromkeys(baseline_ids + corrective_ids))[:UNION_LIMIT] if triggered else baseline_ids[:UNION_LIMIT]
            corrective_only = frozenset(int(a) for a in corrective_ids if int(a) not in set(baseline_ids)) if triggered else frozenset()
            candidates = build_joint_candidates(
                chunks=chunks,
                ranking=ranking,
                conditions=QueryConditions(),
                conditions_by_anchor=conditions,
                source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
                facet_reserve_ids=corrective_only,
            )
            selection = select_joint(
                candidates,
                k=K,
                token_budget=TOKEN_BUDGET,
                required_roles=frozenset({EvidenceRole.GUIDELINE}),
                config=JointSelectionConfig(
                    k=K,
                    token_budget=TOKEN_BUDGET,
                    required_roles=frozenset({EvidenceRole.GUIDELINE}),
                    stop_on_nonpositive=False,
                ),
            )
            contexts = [
                {"source_id": selected.candidate.source_id, "text": selected.candidate.text}
                for selected in selection.selected
            ]
            system, user = render_generation_messages(
                question,
                contexts,
                prompt_version=PROMPT_VERSION,
            )
            selected_ids = [int(selected.candidate.metadata["anchor_id"]) for selected in selection.selected]
            rows.append({
                "question_id": qid,
                "question": question,
                "route": "coverage_gap_union" if triggered else "baseline_protected",
                "coverage_gap": triggered,
                "agreement_diagnostic": item["agreement"],
                "candidate_limit": UNION_LIMIT,
                "selected_anchor_ids": selected_ids,
                "selected_source_ids": [str(selected.candidate.source_id) for selected in selection.selected],
                "evidence_bindings": [
                    {
                        "label": f"E{selected.index}",
                        "anchor_id": int(selected.candidate.metadata["anchor_id"]),
                        "source_id": str(selected.candidate.source_id),
                        "bucket": selected.bucket.value,
                        "applicability": selected.candidate.verdict.value,
                        "roles": sorted(role.value for role in selected.candidate.roles),
                        "text_sha256": hashlib.sha256(selected.candidate.text.encode("utf-8")).hexdigest(),
                    }
                    for selected in selection.selected
                ],
                "selection_budget": dict(selection.budget),
                "selection_incomplete_reasons": list(selection.incomplete_reasons),
                "contexts": contexts,
                "context_sha256": _sha(contexts),
                "system_prompt_sha256": _sha(system),
                "user_prompt_sha256": _sha(user),
                "messages_sha256": _sha({"system": system, "user": user}),
                "system_prompt": system,
                "user_prompt": user,
            })
    payload = {
        "artifact": "pace-frontier-answer-preflight",
        "status": "ready_no_requests",
        "external_requests": 0,
        "dataset_path": str(DATASET),
        "dataset_sha256": _sha(DATASET.read_bytes()),
        "frozen_retrieval_path": str(HOLDOUT),
        "frozen_retrieval_sha256": _sha(HOLDOUT.read_bytes()),
        "prompt_version": PROMPT_VERSION,
        "route": "coverage-gap-only + protected union",
        "candidate_limit": UNION_LIMIT,
        "k": K,
        "token_budget": TOKEN_BUDGET,
        "gold_isolation": "This preflight does not read gold fields or call a model/judge.",
        "question_count": len(rows),
        "coverage_gap_count": sum(row["coverage_gap"] for row in rows),
        "rows": rows,
        "next_step": "Run sequential generation against frozen messages, then PACE verify and independent judge.",
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    print(json.dumps(run(out_path=args.out), ensure_ascii=False))

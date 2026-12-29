"""Gold-blind protected-union selector over frozen PRE retrieval candidates."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.evidence.joint_selection import JointSelectionConfig, select_joint
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service.candidates import build_joint_candidates

HOLDOUT = Path("docs/archive/2026-11-29/pace-frontier-holdout.json")
STORE = Path("tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store")
OUT = Path("docs/archive/2026-11-29/pace-frontier-union-selector.json")


def run(*, out_path: Path = OUT, candidate_limit: int = 12) -> dict[str, Any]:
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    frozen = json.loads(HOLDOUT.read_text())
    rows: list[dict[str, Any]] = []
    with EvidenceStore(STORE, read_only=True) as store:
        chunks = tuple(store.iter_chunks())
        conditions = {int(chunk.anchor_id): store.conditions_for(chunk.anchor_id) for chunk in chunks}
        for item in frozen["rows"]:
            baseline = list(item["baseline_anchor_ids"])
            corrective = list(item["corrective_anchor_ids"])
            ranking = list(dict.fromkeys(baseline + corrective))[:candidate_limit]
            # Keep baseline rank precedence and mark only corrective-only IDs
            # as reserves; the selector can then preserve baseline evidence
            # while using the corrective path to fill complementary gaps.
            baseline_set = set(baseline)
            corrective_only = frozenset(int(value) for value in corrective if int(value) not in baseline_set)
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
                k=16,
                token_budget=8192,
                required_roles=frozenset({EvidenceRole.GUIDELINE}),
                config=JointSelectionConfig(
                    k=16,
                    token_budget=8192,
                    required_roles=frozenset({EvidenceRole.GUIDELINE}),
                    stop_on_nonpositive=False,
                ),
            )
            rows.append({
                "question_id": item["question_id"],
                "agreement": item["agreement"],
                "input_candidate_count": len(candidates),
                "selected_anchor_ids": [int(selected.candidate.metadata["anchor_id"]) for selected in selection.selected],
                "budget": dict(selection.budget),
                "trace": list(selection.trace),
                "incomplete_reasons": list(selection.incomplete_reasons),
            })
    payload = {
        "artifact": "pace-frontier-union-selector",
        "status": "completed_no_requests",
        "external_requests": 0,
        "candidate_limit": candidate_limit,
        "gold_isolation": "Selection was run without reading gold; only frozen retrieval IDs were consumed.",
        "rows": rows,
        "limitations": ["This artifact freezes selected IDs and budget only; answer-level evaluation is a separate step.", "No production behavior changed."],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    print(json.dumps(run(out_path=args.out), ensure_ascii=False))

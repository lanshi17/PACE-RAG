"""Offline sweep of protected-union candidate-pool sizes through select_joint."""

from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[3]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import json
import statistics
from pathlib import Path
from typing import Any

from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from pace_runtime.facets import plan_search_facets
from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.evidence.joint_selection import JointSelectionConfig, select_joint
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service.candidates import build_joint_candidates

HOLDOUT = Path("docs/archive/2026-11-29/pace-frontier-holdout.json")
DATASET = dataset_path("prenatal-qa-unified62-seed42")
STORE = Path("tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store")
OUT = Path("docs/archive/2026-11-29/pace-frontier-union-selector-sweep.json")
LIMITS = (8, 12, 16)


def run(*, out_path: Path = OUT, limits: tuple[int, ...] = LIMITS) -> dict[str, Any]:
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    frozen = json.loads(HOLDOUT.read_text())
    gold = {str(row["question_id"]): row for row in json.loads(DATASET.read_text())}
    policies: list[dict[str, Any]] = []
    policy_names = ("agreement_only", "coverage_gap_only", "agreement_or_coverage_gap")
    with EvidenceStore(STORE, read_only=True) as store:
        chunks = tuple(store.iter_chunks())
        chunks_by_id = {int(chunk.anchor_id): chunk for chunk in chunks}
        conditions = {int(chunk.anchor_id): store.conditions_for(chunk.anchor_id) for chunk in chunks}
        for policy_name in policy_names:
          for limit in limits:
            rows: list[dict[str, Any]] = []
            for item in frozen["rows"]:
                baseline = list(item["baseline_anchor_ids"])
                corrective = list(item["corrective_anchor_ids"])
                # Coverage-gap signal is computed only from the frozen
                # baseline text and planned retrieval facets; it is a routing
                # hint, never semantic support and never reads gold.
                baseline_text = " ".join(chunks_by_id[a].text for a in baseline if a in chunks_by_id)
                planned = plan_search_facets(str(item["question"]))
                baseline_terms = set(baseline_text.casefold().split())
                coverage_gap = any(
                    len(set(str(facet).casefold().split()) - baseline_terms) >= 3
                    for facet in planned[1:]
                )
                trigger = (
                    item["agreement"] < 0.15
                    if policy_name == "agreement_only"
                    else coverage_gap
                    if policy_name == "coverage_gap_only"
                    else item["agreement"] < 0.15 or coverage_gap
                )
                ranking = list(dict.fromkeys(baseline + corrective))[:limit] if trigger else baseline[:limit]
                candidate_ids = {int(value) for value in corrective if int(value) not in set(baseline)} if trigger else set()
                candidates = build_joint_candidates(
                    chunks=chunks,
                    ranking=ranking,
                    conditions=QueryConditions(),
                    conditions_by_anchor=conditions,
                    source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
                    facet_reserve_ids=frozenset(candidate_ids),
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
                selected_ids = [int(selected.candidate.metadata["anchor_id"]) for selected in selection.selected]
                evidence = [{"text": chunks_by_id[anchor].text, "source_id": chunks_by_id[anchor].source_id} for anchor in selected_ids]
                claims = [str(value) for value in gold[item["question_id"]].get("must_have_statements", []) if str(value).strip()]
                overlap = statistics.fmean(float(lexical_coverage(claim, evidence)["matched_term_ratio"]) for claim in claims) if claims else 0.0
                rows.append({"question_id": item["question_id"], "selected_anchor_ids": selected_ids, "overlap": overlap, "baseline_overlap": item["baseline_overlap"], "delta": overlap - item["baseline_overlap"], "used_tokens": selection.budget["used_tokens"], "n_selected": len(selected_ids), "coverage_gap": coverage_gap, "agreement_trigger": item["agreement"] < 0.15, "triggered": trigger})
            policies.append({"policy": policy_name, "candidate_limit": limit, "mean_delta": round(statistics.fmean(row["delta"] for row in rows), 4), "triggered": sum(row["triggered"] for row in rows), "wins_ties_losses": [sum(row["delta"] > 1e-12 for row in rows), sum(abs(row["delta"]) <= 1e-12 for row in rows), sum(row["delta"] < -1e-12 for row in rows)], "mean_used_tokens": round(statistics.fmean(row["used_tokens"] for row in rows), 1), "rows": rows})
    payload = {"artifact": "pace-frontier-union-selector-sweep", "status": "completed_offline_posthoc", "external_requests": 0, "gold_isolation": "Selection inputs were frozen before this post-hoc metric calculation.", "policies": policies, "limitations": ["Policy comparison reads gold after selection and is diagnostic only.", "Proxy overlap is not answer quality, citation correctness or safety.", "No production behavior changed."]}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    print(json.dumps(run(out_path=args.out), ensure_ascii=False))

"""Measure the effect of protecting facet-boundary candidates already in RRF."""

from __future__ import annotations

import hashlib
import json
import statistics
from pathlib import Path
from typing import Any

from benchmark.pace_research.incomplete_view_retrieval_experiment import (
    DEFAULT_DATASET,
    REPO,
    _require_identical_hashes,
    _score_arm,
)
from benchmark.pace_research.selector_reserve_ablation import (
    K,
    TOKEN_BUDGET,
    _channel_rankings,
    _reserve_candidate_ids,
    _select_candidates,
)
from benchmark.report.bm25_vector_rrf_ablation import _paired_bootstrap
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import DEFAULT_CANDIDATE_LIMIT

SOURCE = REPO / "docs/archive/2026-11-30/pace-incomplete-view-retrieval-replay-v1.json"
OUTPUT = REPO / "docs/archive/2026-11-30/pace-facet-boundary-reserve-ablation-v1.json"
EVIDENCE_STORE = (
    REPO
    / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store"
)
METRICS = ("macro_claim_overlap", "gold_source_recall", "selected_tokens")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _input_hashes() -> dict[str, str]:
    return {
        "experiment_code_sha256": _sha256(Path(__file__)),
        "selector_reconstruction_code_sha256": _sha256(
            REPO / "eval/src/benchmark/pace_research/selector_reserve_ablation.py"
        ),
        "replay_scoring_code_sha256": _sha256(
            REPO / "eval/src/benchmark/pace_research/incomplete_view_retrieval_experiment.py"
        ),
        "bootstrap_code_sha256": _sha256(
            REPO / "eval/src/benchmark/report/bm25_vector_rrf_ablation.py"
        ),
        "service_search_code_sha256": _sha256(REPO / "src/prenatal_rag/service/search.py"),
        "candidate_builder_sha256": _sha256(
            REPO / "src/prenatal_rag/service/candidates.py"
        ),
        "selector_code_sha256": _sha256(
            REPO / "src/prenatal_rag/evidence/joint_selection.py"
        ),
        "rrf_code_sha256": _sha256(REPO / "src/prenatal_rag/retrieval/rrf.py"),
        "replay_artifact_sha256": _sha256(SOURCE),
        "dataset_sha256": _sha256(DEFAULT_DATASET),
        "evidence_store_sha256": _sha256(EVIDENCE_STORE / "evidence.sqlite3"),
    }


def _expanded_protected_ids(
    rankings: list[list[int]], candidate_ids: list[int], existing_reserves: set[int]
) -> set[int]:
    """Protect all query head/tail candidates without changing the candidate pool.

    Production bypasses facet reserves for one-query searches. For multi-query
    searches, this expands only the reserve flags: candidate membership and rank
    remain fixed. Boundary candidates absent from the frozen pool indicate a
    reconstruction or reserve-collection bug and are rejected.
    """
    if len(rankings) <= 1:
        return set(existing_reserves)
    boundary_ids = {
        anchor_id
        for ranking in rankings
        for anchor_id in (ranking[:1] + ranking[-1:])
    }
    missing = boundary_ids - set(candidate_ids)
    if missing:
        raise ValueError(f"boundary candidates are missing from frozen pool: {sorted(missing)}")
    return existing_reserves | boundary_ids


def _freeze_case(row: dict[str, Any], store: EvidenceStore) -> dict[str, Any]:
    arm = row["planned_facets"]
    query_trace = arm["trace"]
    rankings = _channel_rankings(query_trace)
    if len(rankings) == 1:
        candidate_ids = list(rankings[0])
        baseline_reserves: list[int] = []
    else:
        candidate_ids, baseline_reserves = _reserve_candidate_ids(
            rankings, DEFAULT_CANDIDATE_LIMIT
        )
    observed_candidate_ids = next(
        step["candidate_ids"]
        for step in query_trace
        if step.get("stage") == "query_rrf"
    )
    if candidate_ids != [int(value) for value in observed_candidate_ids]:
        raise ValueError(f"candidate pool mismatch for {row['question_id']}")

    baseline = _select_candidates(candidate_ids, set(baseline_reserves), store)
    observed_selected_ids = [int(value) for value in arm["anchor_ids"]]
    if baseline["anchor_ids"] != observed_selected_ids:
        raise ValueError(f"baseline selector mismatch for {row['question_id']}")

    protected_ids = _expanded_protected_ids(
        rankings, candidate_ids, set(baseline_reserves)
    )
    expanded = _select_candidates(candidate_ids, protected_ids, store)
    for name, selection in (("baseline", baseline), ("expanded", expanded)):
        if int(selection["budget"]["used_tokens"]) > TOKEN_BUDGET:
            raise ValueError(f"{row['question_id']} {name} selection exceeds token budget")
    return {
        "question_id": str(row["question_id"]),
        "candidate_ids": candidate_ids,
        "baseline_reserve_ids": baseline_reserves,
        "expanded_protected_ids": sorted(protected_ids),
        "newly_protected_ids": sorted(protected_ids - set(baseline_reserves)),
        "arms": {"baseline": baseline, "expanded_boundary_reserves": expanded},
    }


def _metric_summary(rows: list[dict[str, Any]], metric: str) -> dict[str, Any]:
    baseline = [float(row["arms"]["baseline"]["metrics"][metric]) for row in rows]
    expanded = [
        float(row["arms"]["expanded_boundary_reserves"]["metrics"][metric])
        for row in rows
    ]
    return {
        "baseline_mean": round(statistics.fmean(baseline), 4),
        "expanded_mean": round(statistics.fmean(expanded), 4),
        **_paired_bootstrap(expanded, baseline),
    }


def _score_cases(
    frozen: list[dict[str, Any]],
    chunks_by_anchor: dict[int, dict[str, str]],
    dataset_path: Path,
) -> list[dict[str, Any]]:
    gold_by_id = {
        str(record["question_id"]): record
        for record in json.loads(dataset_path.read_text(encoding="utf-8"))
    }
    scored: list[dict[str, Any]] = []
    for row in frozen:
        gold = gold_by_id[row["question_id"]]
        arms: dict[str, Any] = {}
        for name, selection in row["arms"].items():
            score = _score_arm(
                selection, gold_record=gold, chunks_by_anchor=chunks_by_anchor
            )
            arms[name] = {
                "anchor_ids": score["anchor_ids"],
                "metrics": {metric: score[metric] for metric in METRICS},
                "budget": selection["budget"],
                "trace": selection["trace"],
            }
        scored.append(
            {
                "question_id": row["question_id"],
                "candidate_ids": row["candidate_ids"],
                "baseline_reserve_ids": row["baseline_reserve_ids"],
                "expanded_protected_ids": row["expanded_protected_ids"],
                "newly_protected_ids": row["newly_protected_ids"],
                "selected_set_changed": set(arms["baseline"]["anchor_ids"])
                != set(arms["expanded_boundary_reserves"]["anchor_ids"]),
                "arms": arms,
            }
        )
    return scored


def run(*, output_path: Path = OUTPUT) -> dict[str, Any]:
    if output_path.exists():
        raise FileExistsError(f"refusing to overwrite {output_path}")
    input_hashes = _input_hashes()
    replay = json.loads(SOURCE.read_text(encoding="utf-8"))
    if replay.get("status") != "completed_no_requests" or len(replay["rows"]) != 50:
        raise ValueError("expected the frozen, completed 50-question retrieval replay")

    # Both selector arms for every question are frozen before gold is loaded.
    with EvidenceStore(EVIDENCE_STORE, read_only=True) as store:
        frozen = [_freeze_case(row, store) for row in replay["rows"]]
        chunks_by_anchor = {
            int(chunk.anchor_id): {
                "source_id": str(chunk.source_id),
                "text": str(chunk.text),
            }
            for chunk in store.iter_chunks()
        }
    rows = _score_cases(frozen, chunks_by_anchor, DEFAULT_DATASET)
    _require_identical_hashes(input_hashes, _input_hashes())

    payload = {
        "artifact": "pace-facet-boundary-reserve-ablation",
        "status": "completed_posthoc_no_requests",
        "external_requests": 0,
        **input_hashes,
        "question_count": len(rows),
        "design": {
            "comparison": "current facet reserves vs protecting all query head/tail candidates",
            "factors_changed": ["facet_reserve_ids only"],
            "candidate_pool_and_order_fixed": True,
            "baseline_reconstructed_exactly": True,
            "gold_metrics_computed_after_both_arms_frozen": True,
            "k": K,
            "token_budget": TOKEN_BUDGET,
        },
        "policy": {
            "baseline": "protect only query head/tail candidates absent from query-level RRF, as the current service does",
            "expanded_boundary_reserves": "also protect query head/tail candidates already present in query-level RRF",
            "single_query_behavior": "unchanged; production bypasses facet reserves for one-query searches",
        },
        "summary": {
            metric: _metric_summary(rows, metric) for metric in METRICS
        },
        "selection_changes": {
            "questions_with_changed_selected_set": sum(
                bool(row["selected_set_changed"]) for row in rows
            ),
            "questions_with_any_new_protected_id": sum(
                bool(row["newly_protected_ids"]) for row in rows
            ),
            "newly_protected_ids_total": sum(
                len(row["newly_protected_ids"]) for row in rows
            ),
        },
        "gold_isolation": "Candidate pools and both selector arms were frozen from retrieval traces before gold data was loaded. Gold labels were used only to calculate the recorded post-hoc proxies.",
        "rows": rows,
        "limitations": [
            "These are public development questions and the reserve policy is post-hoc; results are exploratory, not holdout confirmation.",
            "Lexical claim overlap and source recall are retrieval proxies, not answer quality, entailment, citation correctness or safety.",
            "No answer generation, Judge, or expert review was performed.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))

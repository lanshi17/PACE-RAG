"""Separate query-head and query-tail facet reserve protection on frozen replay."""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

from benchmark.pace_research.facet_boundary_reserve_ablation import (
    EVIDENCE_STORE,
    SOURCE,
    _sha256,
)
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
from prenatal_rag.evidence.metadata import MetadataIndex, load_metadata
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import DEFAULT_CANDIDATE_LIMIT

OUTPUT = REPO / "docs/archive/2026-11-30/pace-facet-endpoint-reserve-factorial-v1.json"
POLICIES: dict[str, tuple[bool, bool]] = {
    "baseline": (False, False),
    "head_only": (True, False),
    "tail_only": (False, True),
    "head_and_tail": (True, True),
}
METRICS = ("macro_claim_overlap", "gold_source_recall", "selected_tokens")
METADATA_FILES = (
    "schema.json",
    "anchor-metadata.jsonl",
    "relations.jsonl",
    "comparison-config.json",
)


def _input_hashes(
    *, source_path: Path = SOURCE, metadata_path: Path | None = None
) -> dict[str, str]:
    hashes = {
        "experiment_code_sha256": _sha256(Path(__file__)),
        "boundary_ablation_code_sha256": _sha256(
            REPO / "eval/src/benchmark/pace_research/facet_boundary_reserve_ablation.py"
        ),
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
        "replay_artifact_sha256": _sha256(source_path),
        "dataset_sha256": _sha256(DEFAULT_DATASET),
        "evidence_store_sha256": _sha256(EVIDENCE_STORE / "evidence.sqlite3"),
    }
    if metadata_path is not None:
        for name in METADATA_FILES:
            path = metadata_path / name
            if not path.is_file():
                raise FileNotFoundError(f"metadata sidecar is missing {name}: {metadata_path}")
            hashes[f"metadata_{name.replace('.', '_')}_sha256"] = _sha256(path)
    return hashes


def _protected_ids(
    rankings: list[list[int]],
    candidate_ids: list[int],
    existing_reserves: set[int],
    *,
    protect_heads: bool,
    protect_tails: bool,
) -> set[int]:
    if len(rankings) <= 1:
        return set(existing_reserves)
    selected_boundaries: set[int] = set()
    for ranking in rankings:
        if protect_heads and ranking:
            selected_boundaries.add(ranking[0])
        if protect_tails and ranking:
            selected_boundaries.add(ranking[-1])
    missing = selected_boundaries - set(candidate_ids)
    if missing:
        raise ValueError(
            f"selected query endpoints are missing from frozen pool: {sorted(missing)}"
        )
    return existing_reserves | selected_boundaries


def _freeze_case(
    row: dict[str, Any],
    store: EvidenceStore,
    *,
    metadata: MetadataIndex | None = None,
) -> dict[str, Any]:
    planned = row["planned_facets"]
    rankings = _channel_rankings(planned["trace"])
    if len(rankings) == 1:
        candidate_ids, baseline_reserves = list(rankings[0]), []
    else:
        candidate_ids, baseline_reserves = _reserve_candidate_ids(
            rankings, DEFAULT_CANDIDATE_LIMIT
        )
    observed_pool = next(
        step["candidate_ids"]
        for step in planned["trace"]
        if step.get("stage") == "query_rrf"
    )
    if candidate_ids != [int(value) for value in observed_pool]:
        raise ValueError(f"candidate pool mismatch for {row['question_id']}")

    observed_selected = [int(value) for value in planned["anchor_ids"]]
    arms: dict[str, Any] = {}
    for name, (protect_heads, protect_tails) in POLICIES.items():
        protected = _protected_ids(
            rankings,
            candidate_ids,
            set(baseline_reserves),
            protect_heads=protect_heads,
            protect_tails=protect_tails,
        )
        selection = _select_candidates(
            candidate_ids, protected, store, metadata=metadata
        )
        if name == "baseline" and selection["anchor_ids"] != observed_selected:
            raise ValueError(f"baseline selector mismatch for {row['question_id']}")
        if int(selection["budget"]["used_tokens"]) > TOKEN_BUDGET:
            raise ValueError(f"{row['question_id']} {name} exceeded token budget")
        arms[name] = {
            "protect_heads": protect_heads,
            "protect_tails": protect_tails,
            "protected_ids": sorted(protected),
            "selection": selection,
        }

    head_ids = {ranking[0] for ranking in rankings if ranking} if len(rankings) > 1 else set()
    tail_ids = {ranking[-1] for ranking in rankings if ranking} if len(rankings) > 1 else set()
    return {
        "question_id": str(row["question_id"]),
        "candidate_ids": candidate_ids,
        "baseline_reserve_ids": baseline_reserves,
        "head_candidate_ids": sorted(head_ids & set(candidate_ids)),
        "tail_candidate_ids": sorted(tail_ids & set(candidate_ids)),
        "arms": arms,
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
    output: list[dict[str, Any]] = []
    for row in frozen:
        scored_arms: dict[str, Any] = {}
        for name, arm in row["arms"].items():
            selection = arm["selection"]
            score = _score_arm(
                selection,
                gold_record=gold_by_id[row["question_id"]],
                chunks_by_anchor=chunks_by_anchor,
            )
            scored_arms[name] = {
                "anchor_ids": score["anchor_ids"],
                "metrics": {metric: score[metric] for metric in METRICS},
                "budget": selection["budget"],
                "trace": selection["trace"],
            }
        output.append(
            {
                "question_id": row["question_id"],
                "candidate_ids": row["candidate_ids"],
                "baseline_reserve_ids": row["baseline_reserve_ids"],
                "head_candidate_ids": row["head_candidate_ids"],
                "tail_candidate_ids": row["tail_candidate_ids"],
                "selected_set_changed": {
                    policy: set(scored_arms[policy]["anchor_ids"])
                    != set(scored_arms["baseline"]["anchor_ids"])
                    for policy in POLICIES
                    if policy != "baseline"
                },
                "arms": scored_arms,
            }
        )
    return output


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    baseline_values = {
        metric: [float(row["arms"]["baseline"]["metrics"][metric]) for row in rows]
        for metric in METRICS
    }
    for policy in POLICIES:
        values = {
            metric: [float(row["arms"][policy]["metrics"][metric]) for row in rows]
            for metric in METRICS
        }
        summary[policy] = {
            metric: {
                "mean": round(statistics.fmean(values[metric]), 4),
                **(
                    {}
                    if policy == "baseline"
                    else _paired_bootstrap(values[metric], baseline_values[metric])
                ),
            }
            for metric in METRICS
        }
    return summary


def run(
    *,
    output_path: Path = OUTPUT,
    source_path: Path = SOURCE,
    metadata_path: Path | None = None,
) -> dict[str, Any]:
    if output_path.exists():
        raise FileExistsError(f"refusing to overwrite {output_path}")
    input_hashes = _input_hashes(
        source_path=source_path, metadata_path=metadata_path
    )
    replay = json.loads(source_path.read_text(encoding="utf-8"))
    if replay.get("status") != "completed_no_requests" or len(replay["rows"]) != 50:
        raise ValueError("expected the frozen, completed 50-question retrieval replay")

    # Freeze all four selector arms before loading gold labels.
    with EvidenceStore(EVIDENCE_STORE, read_only=True) as store:
        metadata = (
            load_metadata(metadata_path, store=store)
            if metadata_path is not None
            else None
        )
        frozen = [
            _freeze_case(row, store, metadata=metadata) for row in replay["rows"]
        ]
        chunks_by_anchor = {
            int(chunk.anchor_id): {
                "source_id": str(chunk.source_id),
                "text": str(chunk.text),
            }
            for chunk in store.iter_chunks()
        }
    rows = _score_cases(frozen, chunks_by_anchor, DEFAULT_DATASET)
    _require_identical_hashes(
        input_hashes,
        _input_hashes(source_path=source_path, metadata_path=metadata_path),
    )

    payload = {
        "artifact": "pace-facet-endpoint-reserve-factorial",
        "status": "completed_posthoc_no_requests",
        "external_requests": 0,
        **input_hashes,
        "source_replay_path": str(source_path),
        "metadata_enabled": metadata_path is not None,
        "metadata_version": metadata.version if metadata is not None else None,
        "question_count": len(rows),
        "design": {
            "type": "2x2 factorial selector-only ablation",
            "factors": ["protect query-head candidates", "protect query-tail candidates"],
            "candidate_pool_and_order_fixed": True,
            "baseline_reconstructed_exactly": True,
            "gold_metrics_computed_after_all_arms_frozen": True,
            "single_query_search_policy_unchanged": True,
            "k": K,
            "token_budget": TOKEN_BUDGET,
        },
        "policy": {
            "baseline": "current unseen head/tail reserve flags only",
            "head_only": "also protect query-head candidates already in the fused pool",
            "tail_only": "also protect query-tail candidates already in the fused pool",
            "head_and_tail": "also protect both endpoints already in the fused pool",
        },
        "summary": _summary(rows),
        "selection_changes": {
            policy: sum(bool(row["selected_set_changed"][policy]) for row in rows)
            for policy in POLICIES
            if policy != "baseline"
        },
        "gold_isolation": "All candidate pools and selector arms were frozen before gold labels were loaded; gold was used only for post-hoc proxy metrics.",
        "rows": rows,
        "limitations": [
            "Public development questions and post-hoc policy choices; this is exploratory, not a holdout confirmation.",
            "Lexical claim overlap and source recall are proxies, not semantic answer quality, citation correctness, or safety.",
            "No generation, Judge, or expert review was performed.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--metadata", type=Path)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args()
    print(
        json.dumps(
            run(
                output_path=args.out,
                source_path=args.source,
                metadata_path=args.metadata,
            ),
            ensure_ascii=False,
        )
    )

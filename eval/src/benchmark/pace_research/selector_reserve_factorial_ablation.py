"""Separate retrieval-rank promotion from selector reserve protection."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from statistics import fmean
from typing import Any

from benchmark.pace_research.incomplete_view_retrieval_experiment import (
    DEFAULT_DATASET,
    REPO,
    _require_identical_hashes,
    _score_arm,
)
from benchmark.pace_research.selector_reserve_ablation import (
    K,
    TARGET_ANCHOR,
    TOKEN_BUDGET,
    _channel_rankings,
    _promote_reserve,
    _reserve_candidate_ids,
    _select_candidates,
)
from prenatal_rag.evidence.metadata import MetadataIndex, load_metadata
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import DEFAULT_CANDIDATE_LIMIT

SOURCE = REPO / "docs/archive/2026-11-30/pace-nt-facet-ablation-v1.json"
OUTPUT = REPO / "docs/archive/2026-11-30/pace-nt-selector-factorial-ablation-v1.json"
EVIDENCE_STORE = (
    REPO
    / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store"
)
TARGET_IDS = ("PU-L2-017", "PU-L2-019")
POLICIES: dict[str, tuple[bool, bool]] = {
    "baseline": (False, False),
    "rank_cap_only": (True, False),
    "reserve_only": (False, True),
    "rank_cap_plus_reserve": (True, True),
}
METRICS = ("macro_claim_overlap", "gold_source_recall", "selected_tokens")
METADATA_FILES = (
    "schema.json",
    "anchor-metadata.jsonl",
    "relations.jsonl",
    "comparison-config.json",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _input_hashes(
    *, source_path: Path = SOURCE, metadata_path: Path | None = None
) -> dict[str, str]:
    hashes = {
        "experiment_code_sha256": _sha256(Path(__file__)),
        "selector_ablation_code_sha256": _sha256(
            REPO / "eval/src/benchmark/pace_research/selector_reserve_ablation.py"
        ),
        "retrieval_scoring_code_sha256": _sha256(
            REPO / "eval/src/benchmark/pace_research/incomplete_view_retrieval_experiment.py"
        ),
        "candidate_builder_sha256": _sha256(
            REPO / "src/prenatal_rag/service/candidates.py"
        ),
        "selector_code_sha256": _sha256(
            REPO / "src/prenatal_rag/evidence/joint_selection.py"
        ),
        "rrf_code_sha256": _sha256(REPO / "src/prenatal_rag/retrieval/rrf.py"),
        "source_ablation_sha256": _sha256(source_path),
        "dataset_sha256": _sha256(DEFAULT_DATASET),
        "evidence_store_sha256": _sha256(EVIDENCE_STORE / "evidence.sqlite3"),
    }
    if metadata_path is not None:
        for name in METADATA_FILES:
            path = metadata_path / name
            if path.is_file():
                hashes[f"metadata_{name.replace('.', '_')}_sha256"] = _sha256(path)
    return hashes


def _policy_inputs(
    candidate_ids: list[int],
    baseline_reserves: set[int],
    *,
    target_anchor: int,
    rank_cap_enabled: bool,
    protect_reserve: bool,
) -> tuple[list[int], set[int]]:
    if target_anchor not in candidate_ids:
        raise ValueError(
            f"reserve target {target_anchor} is absent from the frozen candidate pool"
        )
    ranked_ids = list(candidate_ids)
    if rank_cap_enabled and candidate_ids.index(target_anchor) > K // 3:
        ranked_ids = _promote_reserve(candidate_ids, target_anchor, K // 3)
    reserve_ids = set(baseline_reserves)
    if protect_reserve:
        reserve_ids.add(target_anchor)
    return ranked_ids, reserve_ids


def _freeze_case(
    row: dict[str, Any],
    store: EvidenceStore,
    *,
    metadata: MetadataIndex | None = None,
) -> dict[str, Any]:
    query_trace = row["arms"]["existing_plus_nt_facet"]["trace"]
    rankings = _channel_rankings(query_trace)
    candidate_ids, baseline_reserves = _reserve_candidate_ids(
        rankings, DEFAULT_CANDIDATE_LIMIT
    )
    observed_ids = next(
        step["candidate_ids"]
        for step in query_trace
        if step.get("stage") == "query_rrf"
    )
    if candidate_ids != [int(anchor_id) for anchor_id in observed_ids]:
        raise ValueError(
            f"reconstructed query-level RRF pool differs for {row['question_id']}"
        )

    target_rank = candidate_ids.index(TARGET_ANCHOR) + 1
    rank_cap = min(K // 3 + 1, len(candidate_ids))
    capped_rank = min(target_rank, rank_cap)
    arms: dict[str, Any] = {}
    for name, (rank_cap_enabled, protect_reserve) in POLICIES.items():
        ranked_ids, reserve_ids = _policy_inputs(
            candidate_ids,
            set(baseline_reserves),
            target_anchor=TARGET_ANCHOR,
            rank_cap_enabled=rank_cap_enabled,
            protect_reserve=protect_reserve,
        )
        selection = _select_candidates(
            ranked_ids, reserve_ids, store, metadata=metadata
        )
        used_tokens = int(selection["budget"]["used_tokens"])
        if used_tokens > TOKEN_BUDGET:
            raise ValueError(
                f"{row['question_id']} {name} exceeded the token budget: {used_tokens}"
            )
        arms[name] = {
            "rank_cap_enabled": rank_cap_enabled,
            "reserve_protected": protect_reserve,
            "selection": selection,
        }

    return {
        "question_id": str(row["question_id"]),
        "question": str(row["question"]),
        "candidate_ids": candidate_ids,
        "baseline_reserve_ids": baseline_reserves,
        "target_anchor_rank": {"original": target_rank, "after_rank_cap": capped_rank},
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
    scored_rows: list[dict[str, Any]] = []
    for row in frozen:
        gold = gold_by_id[row["question_id"]]
        if str(gold["question"]) != row["question"]:
            raise ValueError(f"question mismatch for {row['question_id']}")
        scored_arms: dict[str, Any] = {}
        for name, arm in row["arms"].items():
            score = _score_arm(
                arm["selection"], gold_record=gold, chunks_by_anchor=chunks_by_anchor
            )
            scored_arms[name] = {
                "rank_cap_enabled": arm["rank_cap_enabled"],
                "reserve_protected": arm["reserve_protected"],
                "anchor_ids": score["anchor_ids"],
                "metrics": {metric: score[metric] for metric in METRICS},
                "budget": arm["selection"]["budget"],
                "trace": arm["selection"]["trace"],
            }
        scored_rows.append(
            {
                "question_id": row["question_id"],
                "candidate_ids": row["candidate_ids"],
                "baseline_reserve_ids": row["baseline_reserve_ids"],
                "target_anchor_rank": row["target_anchor_rank"],
                "arms": scored_arms,
            }
        )
    return scored_rows


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for policy in POLICIES:
        summary[policy] = {
            metric: round(
                fmean(float(row["arms"][policy]["metrics"][metric]) for row in rows),
                4,
            )
            for metric in METRICS
        }
    baseline = summary["baseline"]
    for policy in POLICIES:
        if policy == "baseline":
            continue
        summary[policy]["paired_delta_vs_baseline"] = {
            metric: round(summary[policy][metric] - baseline[metric], 4)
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
    source = json.loads(source_path.read_text(encoding="utf-8"))
    source_rows = {
        str(row["question_id"]): row for row in source["rows"]
    }
    if any(question_id not in source_rows for question_id in TARGET_IDS):
        raise ValueError("frozen NT ablation is missing a target question")

    # Freeze every selector policy before loading the separate gold dataset.
    with EvidenceStore(EVIDENCE_STORE, read_only=True) as store:
        metadata = (
            load_metadata(metadata_path, store=store)
            if metadata_path is not None
            else None
        )
        frozen = [
            _freeze_case(source_rows[qid], store, metadata=metadata)
            for qid in TARGET_IDS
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
        "artifact": "pace-nt-selector-factorial-ablation",
        "status": "completed_no_requests",
        "external_requests": 0,
        **input_hashes,
        "question_ids": list(TARGET_IDS),
        "target_anchor_id": TARGET_ANCHOR,
        "source_ablation_path": str(source_path),
        "metadata_enabled": metadata_path is not None,
        "metadata_version": metadata.version if metadata is not None else None,
        "design": {
            "type": "2x2 factorial selector-only ablation",
            "factors": {
                "rank_cap_enabled": "promote the target to rank K//3+1 only when it is ranked lower",
                "reserve_protected": "enable facet_reserve bonus for target anchor",
            },
            "policies": {
                name: {
                    "rank_cap_enabled": flags[0],
                    "reserve_protected": flags[1],
                }
                for name, flags in POLICIES.items()
            },
            "fixed_candidate_pool": True,
            "gold_read_after_all_selector_arms_frozen": True,
        },
        "retrieval": {
            "channels": ["bm25", "vector"],
            "fusion": "per-query BM25/vector RRF then query-level RRF",
            "candidate_limit": DEFAULT_CANDIDATE_LIMIT,
        },
        "summary": _summary(rows),
        "rows": rows,
        "limitations": [
            "Two development questions; descriptive only, not a population estimate.",
            "The target anchor and questions were selected from earlier development results, so this is exploratory rather than a holdout confirmation.",
            "Scoring uses lexical claim overlap and gold-source recall; no generation, Judge, or clinical review is included.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


if __name__ == "__main__":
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

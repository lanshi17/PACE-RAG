"""Ablate verified successor protection on a fixed metadata-aware replay."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from benchmark.pace_research.incomplete_view_retrieval_experiment import (
    DEFAULT_DATASET,
    REPO,
    _require_identical_hashes,
    _score_arm,
)
from benchmark.pace_research.pace_offline import comparison_requested
from benchmark.pace_research.selector_reserve_ablation import (
    K,
    TOKEN_BUDGET,
    _channel_rankings,
    _reserve_candidate_ids,
)
from benchmark.report.bm25_vector_rrf_ablation import _paired_bootstrap
from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.evidence.joint_selection import (
    JointCandidate,
    JointSelectionConfig,
    candidate_bucket,
    count_text_tokens,
    select_joint,
)
from prenatal_rag.evidence.metadata import MetadataIndex, load_metadata
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import DEFAULT_CANDIDATE_LIMIT, DEFAULT_REQUIRED_ROLES
from prenatal_rag.service.candidates import build_joint_candidates

SOURCE = REPO / "docs/archive/2026-12-01/pace-incomplete-view-retrieval-replay-v5-metadata.json"
OUTPUT = REPO / "docs/archive/2026-12-01/pace-version-successor-selector-ablation-v1.json"
EVIDENCE_STORE = (
    REPO
    / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store"
)
METADATA = (
    REPO
    / "eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata"
)
POLICIES = (
    "baseline",
    "successor_reserve_only",
    "superseded_omission_only",
    "successor_reserve_plus_omission",
)
METRICS = ("macro_claim_overlap", "gold_source_recall", "selected_tokens")
METADATA_FILES = (
    "schema.json",
    "anchor-metadata.jsonl",
    "relations.jsonl",
    "comparison-config.json",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _successor_chain(source: str, successors: Mapping[str, str]) -> tuple[str, ...]:
    chain = [source]
    while chain[-1] in successors:
        successor = successors[chain[-1]]
        if successor in chain:
            raise ValueError(f"verified source metadata contains a cycle at {successor}")
        chain.append(successor)
    return tuple(chain)


def _source_version_policy_ids(
    candidate_ids: Sequence[int],
    source_by_anchor: Mapping[int, str],
    successors: Mapping[str, str],
    *,
    comparison_intent: bool,
) -> tuple[set[int], set[int]]:
    """Find terminal-version candidates and ancestors from verified source edges."""
    if comparison_intent:
        return set(), set()

    present_sources = {source_by_anchor[anchor] for anchor in candidate_ids}
    chains: dict[str, tuple[str, ...]] = {}
    for source in present_sources:
        chains[source] = _successor_chain(source, successors)

    terminal_sources = {
        chain[-1]
        for source, chain in chains.items()
        if len(chain) > 1 and chain[-1] in present_sources
    }
    if not terminal_sources:
        return set(), set()

    reserve_ids: set[int] = set()
    suppressed_ids: set[int] = set()
    for anchor in candidate_ids:
        source = source_by_anchor[anchor]
        chain = chains[source]
        terminal = chain[-1]
        if terminal not in terminal_sources:
            continue
        if source == terminal:
            reserve_ids.add(int(anchor))
        else:
            suppressed_ids.add(int(anchor))
    return reserve_ids, suppressed_ids


def _metadata_sha256(metadata_path: Path) -> dict[str, str]:
    output: dict[str, str] = {}
    for name in METADATA_FILES:
        path = metadata_path / name
        if not path.is_file():
            raise FileNotFoundError(f"version metadata is missing {name}: {metadata_path}")
        output[f"metadata_{name.replace('.', '_')}_sha256"] = _sha256(path)
    return output


def _input_hashes(
    *, source_path: Path = SOURCE, metadata_path: Path = METADATA,
    dataset_path: Path = DEFAULT_DATASET,
) -> dict[str, str]:
    return {
        "experiment_code_sha256": _sha256(Path(__file__)),
        "replay_scoring_code_sha256": _sha256(
            REPO / "eval/src/benchmark/pace_research/incomplete_view_retrieval_experiment.py"
        ),
        "selector_code_sha256": _sha256(
            REPO / "src/prenatal_rag/evidence/joint_selection.py"
        ),
        "candidate_builder_sha256": _sha256(
            REPO / "src/prenatal_rag/service/candidates.py"
        ),
        "retrieval_rrf_code_sha256": _sha256(
            REPO / "src/prenatal_rag/retrieval/rrf.py"
        ),
        "selector_reconstruction_code_sha256": _sha256(
            REPO / "eval/src/benchmark/pace_research/selector_reserve_ablation.py"
        ),
        "metadata_loader_code_sha256": _sha256(
            REPO / "src/prenatal_rag/evidence/metadata.py"
        ),
        "comparison_detection_code_sha256": _sha256(
            REPO / "eval/src/benchmark/pace_research/pace_offline.py"
        ),
        "bootstrap_code_sha256": _sha256(
            REPO / "eval/src/benchmark/report/bm25_vector_rrf_ablation.py"
        ),
        "source_replay_sha256": _sha256(source_path),
        "dataset_sha256": _sha256(dataset_path),
        "evidence_store_sha256": _sha256(EVIDENCE_STORE / "evidence.sqlite3"),
        **_metadata_sha256(metadata_path),
    }


def _is_comparison_question(question: str, question_id: str, metadata: MetadataIndex) -> bool:
    return comparison_requested({"question": question}) or any(
        marker in question for marker in ("比较", "对比", "差异", "区别", "版本", "新旧")
    ) or (
        metadata.comparison_group_for_question(question_id) is not None
    )


def _select(
    candidates: Sequence[JointCandidate],
    *,
    reserve_ids: set[int],
    omitted_ids: set[int],
) -> dict[str, Any]:
    prepared = [
        replace(
            candidate,
            metadata={
                **candidate.metadata,
                "facet_reserve": bool(candidate.metadata.get("facet_reserve"))
                or int(candidate.metadata.get("anchor_id", candidate.id)) in reserve_ids,
            },
        )
        for candidate in candidates
        if int(candidate.metadata.get("anchor_id", candidate.id)) not in omitted_ids
    ]
    config = JointSelectionConfig(
        k=K,
        token_budget=TOKEN_BUDGET,
        required_roles=DEFAULT_REQUIRED_ROLES,
        include_evidence_level=False,
    )
    selection = select_joint(
        prepared,
        k=K,
        token_budget=TOKEN_BUDGET,
        required_roles=DEFAULT_REQUIRED_ROLES,
        count_tokens=count_text_tokens,
        config=config,
    )
    return {
        "anchor_ids": [int(item.candidate.id) for item in selection.selected],
        "trace": [dict(step) for step in selection.trace],
        "budget": dict(selection.budget),
    }


def _comparison_for_row(row: Mapping[str, Any], metadata: MetadataIndex) -> bool:
    return _is_comparison_question(
        str(row["question"]), str(row["question_id"]), metadata
    )


def _freeze_row(
    row: dict[str, Any], store: EvidenceStore, metadata: MetadataIndex
) -> dict[str, Any]:
    planned = row["planned_facets"]
    rankings = _channel_rankings(planned["trace"])
    if len(rankings) == 1:
        candidate_ids, existing_reserves = list(rankings[0]), set()
    else:
        candidate_ids, reserve_list = _reserve_candidate_ids(
            rankings, DEFAULT_CANDIDATE_LIMIT
        )
        existing_reserves = set(reserve_list)
    observed_pool = next(
        step["candidate_ids"]
        for step in planned["trace"]
        if step.get("stage") == "query_rrf"
    )
    if candidate_ids != [int(anchor) for anchor in observed_pool]:
        raise ValueError(f"reconstructed candidate pool differs for {row['question_id']}")

    chunks = tuple(store.iter_chunks())
    chunks_by_id = {int(chunk.anchor_id): chunk for chunk in chunks}
    conditions = {
        anchor: store.conditions_for(anchor) for anchor in candidate_ids
    }
    candidates = build_joint_candidates(
        chunks=chunks,
        ranking=candidate_ids,
        conditions=QueryConditions(),
        conditions_by_anchor=conditions,
        metadata=metadata,
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
        facet_reserve_ids=frozenset(existing_reserves),
    )
    source_by_anchor = {
        anchor: chunks_by_id[anchor].source_id for anchor in candidate_ids
    }
    successors = {
        source: str(relation["target_source_id"])
        for source, relation in metadata.superseded_by_source.items()
    }
    comparison_intent = _comparison_for_row(row, metadata)
    candidate_successor_ids, superseded_omission_ids = _source_version_policy_ids(
        candidate_ids,
        source_by_anchor,
        successors,
        comparison_intent=comparison_intent,
    )
    # Version reserve only rewards candidates that still qualify as direct
    # support after applicability, role, anchor and supersession checks.
    candidate_by_id = {int(candidate.id): candidate for candidate in candidates}
    candidate_successor_ids = {
        anchor
        for anchor in candidate_successor_ids
        if anchor in candidate_by_id
        and candidate_bucket(
            candidate_by_id[anchor], required_roles=DEFAULT_REQUIRED_ROLES
        )
        is EvidenceBucket.PRIMARY_SUPPORT
    }
    eligible_sources = {source_by_anchor[anchor] for anchor in candidate_successor_ids}
    superseded_omission_ids = {
        anchor for anchor in superseded_omission_ids
        if any(source in eligible_sources for source in _successor_chain(
            source_by_anchor[anchor], successors
        ))
    }

    policy_inputs = {
        "baseline": (set(), set()),
        "successor_reserve_only": (candidate_successor_ids, set()),
        "superseded_omission_only": (set(), superseded_omission_ids),
        "successor_reserve_plus_omission": (
            candidate_successor_ids,
            superseded_omission_ids,
        ),
    }
    arms: dict[str, Any] = {}
    for name, (reserve_ids, omitted_ids) in policy_inputs.items():
        selection = _select(
            candidates,
            reserve_ids=set(reserve_ids),
            omitted_ids=set(omitted_ids),
        )
        if int(selection["budget"]["used_tokens"]) > TOKEN_BUDGET:
            raise ValueError(f"{row['question_id']} {name} exceeded token budget")
        arms[name] = {
            "reserve_ids": sorted(reserve_ids),
            "omitted_superseded_ids": sorted(omitted_ids),
            "selection": selection,
        }
    baseline_ids = arms["baseline"]["selection"]["anchor_ids"]
    if baseline_ids != [int(anchor) for anchor in planned["anchor_ids"]]:
        raise ValueError(f"metadata baseline does not reproduce replay for {row['question_id']}")

    return {
        "question_id": str(row["question_id"]),
        "question": str(row["question"]),
        "candidate_ids": candidate_ids,
        "successor_reserve_ids": sorted(candidate_successor_ids),
        "superseded_omission_ids": sorted(superseded_omission_ids),
        "comparison_intent": comparison_intent,
        "arms": arms,
    }


def _score_rows(
    frozen: list[dict[str, Any]], dataset_path: Path, store: EvidenceStore
) -> list[dict[str, Any]]:
    gold = {
        str(row["question_id"]): row
        for row in json.loads(dataset_path.read_text(encoding="utf-8"))
    }
    chunks = {
        int(chunk.anchor_id): {
            "source_id": str(chunk.source_id),
            "text": str(chunk.text),
        }
        for chunk in store.iter_chunks()
    }
    output: list[dict[str, Any]] = []
    for row in frozen:
        gold_row = gold[row["question_id"]]
        if str(gold_row["question"]) != row["question"]:
            raise ValueError(f"question mismatch for {row['question_id']}")
        scored_arms: dict[str, Any] = {}
        for name, arm in row["arms"].items():
            score = _score_arm(
                arm["selection"],
                gold_record=gold_row,
                chunks_by_anchor=chunks,
            )
            scored_arms[name] = {
                **arm,
                "metrics": {metric: score[metric] for metric in METRICS},
            }
        output.append({**{k: v for k, v in row.items() if k != "arms"}, "arms": scored_arms})
    return output


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    baseline: dict[str, list[float]] = {
        metric: [float(row["arms"]["baseline"]["metrics"][metric]) for row in rows]
        for metric in METRICS
    }
    summary: dict[str, Any] = {}
    for policy in POLICIES:
        summary[policy] = {}
        for metric in METRICS:
            values = [float(row["arms"][policy]["metrics"][metric]) for row in rows]
            summary[policy][metric] = {
                "mean": round(statistics.fmean(values), 4),
                **({} if policy == "baseline" else _paired_bootstrap(values, baseline[metric])),
            }
    return summary


def run(
    *,
    output_path: Path = OUTPUT,
    source_path: Path = SOURCE,
    metadata_path: Path = METADATA,
    dataset_path: Path = DEFAULT_DATASET,
) -> dict[str, Any]:
    if output_path.exists():
        raise FileExistsError(f"refusing to overwrite {output_path}")
    hashes = _input_hashes(source_path=source_path, metadata_path=metadata_path, dataset_path=dataset_path)
    replay = json.loads(source_path.read_text(encoding="utf-8"))
    if replay.get("status") != "completed_no_requests" or len(replay.get("rows", ())) != 50:
        raise ValueError("expected a completed version-aware 50-question replay")
    if replay.get("external_requests") != 0 or not replay.get("selection_metadata", {}).get("enabled"):
        raise ValueError("source replay must have metadata enabled and no external requests")
    for key in ("dataset_sha256", "evidence_store_sha256", *_metadata_sha256(metadata_path)):
        if replay.get(key) != hashes[key]:
            raise ValueError(f"source replay input mismatch: {key}")

    # Freeze all selector arms from the unchanged candidate pool before Gold.
    with EvidenceStore(EVIDENCE_STORE, read_only=True) as store:
        metadata = load_metadata(metadata_path, store=store)
        frozen = [_freeze_row(row, store, metadata) for row in replay["rows"]]
        rows = _score_rows(frozen, dataset_path, store)
    _require_identical_hashes(hashes, _input_hashes(source_path=source_path, metadata_path=metadata_path, dataset_path=dataset_path))
    payload = {
        "artifact": "pace-version-successor-selector-ablation",
        "status": "completed_posthoc_no_requests",
        "external_requests": 0,
        **hashes,
        "source_replay_path": str(source_path),
        "metadata_version": metadata.version,
        "question_count": len(rows),
        "design": {
            "type": "2x2 version-successor reserve × superseded-context omission",
            "candidate_pool_and_ranking_fixed": True,
            "comparison_questions_exempt_from_both_factors": True,
            "gold_loaded_after_all_selector_arms_frozen": True,
        },
        "policies": list(POLICIES),
        "summary": _summary(rows),
        "selection_changes": {
            policy: sum(
                set(row["arms"][policy]["selection"]["anchor_ids"])
                != set(row["arms"]["baseline"]["selection"]["anchor_ids"])
                for row in rows
            )
            for policy in POLICIES
            if policy != "baseline"
        },
        "rows": rows,
        "limitations": [
            "Public development questions; this post-hoc policy ablation is exploratory, not a holdout confirmation.",
            "Version edges are strictly loaded from reviewed metadata; no year/title inference is used.",
            "Metrics are lexical claim-overlap and source-recall proxies, not answer correctness, safety, or clinical review.",
            "No answer generation, Judge, expert review, model, external HTTP, or release was run.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--metadata", type=Path, default=METADATA)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    result = run(
        output_path=args.out,
        source_path=args.source,
        metadata_path=args.metadata,
        dataset_path=args.dataset,
    )
    print(json.dumps({k: v for k, v in result.items() if k not in {"rows"}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Test whether promoting a retrieved specialist anchor protects it under budget pressure."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from benchmark.pace_research.incomplete_view_retrieval_experiment import (
    DEFAULT_DATASET,
    REPO,
    _require_identical_hashes,
    _score_arm,
)
from benchmark.pace_research.nt_facet_ablation import NT_FACET
from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.evidence.joint_selection import (
    JointSelectionConfig,
    count_text_tokens,
    select_joint,
)
from prenatal_rag.evidence.metadata import MetadataIndex
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import bm25_vector_rrf
from prenatal_rag.retrieval.rrf import RANKING_K, reciprocal_rank_fusion, top_k
from prenatal_rag.service import DEFAULT_CANDIDATE_LIMIT, DEFAULT_REQUIRED_ROLES
from prenatal_rag.service.candidates import build_joint_candidates

SOURCE = REPO / "docs/archive/2026-11-30/pace-nt-facet-ablation-v1.json"
OUTPUT = REPO / "docs/archive/2026-11-30/pace-nt-selector-reserve-ablation-v1.json"
TARGET_ID = "PU-L2-019"
TARGET_ANCHOR = 542
K = 16
TOKEN_BUDGET = 8192


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _anchor_id(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"expected integer anchor id, got {value!r}")
    return value


def _channel_rankings(trace: list[dict[str, Any]]) -> list[list[int]]:
    query_steps = [step for step in trace if step.get("stage") == "query_recall"]
    return [
        [
            _anchor_id(anchor)
            for anchor in bm25_vector_rrf(
                step["channel_top_ids"]["bm25"],
                step["channel_top_ids"]["vector"],
                k=DEFAULT_CANDIDATE_LIMIT,
                rrf_k=RANKING_K,
            )
        ]
        for step in query_steps
    ]


def _reserve_candidate_ids(
    rankings: list[list[int]], limit: int
) -> tuple[list[int], list[int]]:
    fused = [
        _anchor_id(anchor)
        for anchor in top_k(reciprocal_rank_fusion(rankings, k=RANKING_K), limit)
    ]
    reserves: list[int] = []
    for ranking in rankings:
        added = 0
        for anchor in dict.fromkeys([*ranking[:1], *ranking[-1:]]):
            if anchor in fused or anchor in reserves:
                continue
            reserves.append(anchor)
            added += 1
            if added == 2:
                break
    slot = min(len(fused), max(1, K // 3))
    return fused[:slot] + reserves + fused[slot:], reserves


def _promote_reserve(candidate_ids: list[int], anchor_id: int, slot: int) -> list[int]:
    if anchor_id not in candidate_ids:
        raise ValueError(
            f"reserve target {anchor_id} is absent from the frozen candidate pool"
        )
    remaining = [value for value in candidate_ids if value != anchor_id]
    insertion = min(max(slot, 0), len(remaining))
    return remaining[:insertion] + [anchor_id] + remaining[insertion:]


def _select_candidates(
    candidate_ids: list[int],
    reserve_ids: set[int],
    store: EvidenceStore,
    *,
    metadata: MetadataIndex | None = None,
) -> dict[str, Any]:
    chunks = tuple(store.iter_chunks())
    conditions = {anchor: store.conditions_for(anchor) for anchor in candidate_ids}
    candidates = build_joint_candidates(
        chunks=chunks,
        ranking=candidate_ids,
        conditions=QueryConditions(),
        conditions_by_anchor=conditions,
        metadata=metadata,
        source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
        facet_reserve_ids=frozenset(reserve_ids),
    )
    config = JointSelectionConfig(
        k=K,
        token_budget=TOKEN_BUDGET,
        required_roles=DEFAULT_REQUIRED_ROLES,
        include_evidence_level=False,
    )
    selected = select_joint(
        candidates,
        k=K,
        token_budget=TOKEN_BUDGET,
        required_roles=DEFAULT_REQUIRED_ROLES,
        count_tokens=count_text_tokens,
        config=config,
    )
    return {
        "anchor_ids": [int(item.candidate.id) for item in selected.selected],
        "trace": [dict(step) for step in selected.trace],
        "budget": dict(selected.budget),
    }


def _freeze_arms(row: dict[str, Any], store: EvidenceStore) -> dict[str, Any]:
    ranking = _channel_rankings(row["arms"]["existing_plus_nt_facet"]["trace"])
    candidate_ids, reserve_ids = _reserve_candidate_ids(
        ranking, DEFAULT_CANDIDATE_LIMIT
    )
    observed = next(
        step["candidate_ids"]
        for step in row["arms"]["existing_plus_nt_facet"]["trace"]
        if step.get("stage") == "query_rrf"
    )
    if candidate_ids != [int(anchor) for anchor in observed]:
        raise ValueError(
            "reconstructed query-level RRF pool does not match the frozen replay"
        )
    original = _select_candidates(candidate_ids, set(reserve_ids), store)
    promoted_ids = _promote_reserve(candidate_ids, TARGET_ANCHOR, K // 3)
    promoted = _select_candidates(
        promoted_ids, set(reserve_ids) | {TARGET_ANCHOR}, store
    )
    return {
        "candidate_ids": candidate_ids,
        "original_reserves": reserve_ids,
        "original": original,
        "promoted": promoted,
    }


def _score_arms(
    frozen: dict[str, Any], gold: dict[str, Any], store: EvidenceStore
) -> dict[str, Any]:
    chunks = {
        int(chunk.anchor_id): {
            "source_id": str(chunk.source_id),
            "text": str(chunk.text),
        }
        for chunk in store.iter_chunks()
    }
    return {
        name: _score_arm(frozen[name], gold_record=gold, chunks_by_anchor=chunks)
        for name in ("original", "promoted")
    }


def _input_hashes() -> dict[str, str]:
    return {
        "selector_code_sha256": _sha256(Path(__file__)),
        "source_ablation_sha256": _sha256(SOURCE),
        "dataset_sha256": _sha256(DEFAULT_DATASET),
        "evidence_store_sha256": _sha256(
            REPO
            / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store/evidence.sqlite3"
        ),
    }


def run(*, output_path: Path = OUTPUT) -> dict[str, Any]:
    if output_path.exists():
        raise FileExistsError(f"refusing to overwrite {output_path}")
    hashes = _input_hashes()
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    case = next(row for row in source["rows"] if row["question_id"] == TARGET_ID)
    dataset = {
        row["question_id"]: row
        for row in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
    }
    with EvidenceStore(
        REPO
        / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store",
        read_only=True,
    ) as store:
        frozen = _freeze_arms(case, store)
        arms = _score_arms(frozen, dataset[TARGET_ID], store)
    _require_identical_hashes(hashes, _input_hashes())
    payload = {
        "artifact": "pace-nt-selector-reserve-ablation",
        "status": "completed_no_requests",
        "external_requests": 0,
        **hashes,
        "question_id": TARGET_ID,
        "target_anchor_id": TARGET_ANCHOR,
        "facet": NT_FACET,
        "retrieval_pool": frozen["candidate_ids"],
        "original_reserve_ids": frozen["original_reserves"],
        "arms": arms,
        "limitations": [
            "One targeted development question; not a population estimate.",
            "Promoting the anchor changes rank and reserve bonus together; this estimates the combined selector policy, not their separate effects.",
            "No generation, Judge, or promotion decision is included.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))

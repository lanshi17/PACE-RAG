"""Isolate the incremental retrieval effect of the NT >= 3.5 mm facet."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from benchmark.pace_research.incomplete_view_retrieval_experiment import (
    DEFAULT_CASES,
    DEFAULT_DATASET,
    REPO,
    SearchResources,
    _cached_vectors_for_question,
    _capture_input_hashes,
    _load_bound_cache,
    _load_search_resources,
    _load_chunks,
    _require_identical_hashes,
    _search_arm,
    _score_arm,
)
from prenatal_rag.evidence_store import EvidenceStore
from pace_runtime.facets import plan_search_facets

NT_FACET = "increased nuchal translucency 3.5 mm fetal echocardiography indication cardiac evaluation referral"
TARGET_IDS = ("PU-L2-017", "PU-L2-019")
OUTPUT = REPO / "docs/archive/2026-11-30/pace-nt-facet-ablation-v1.json"
DEFAULT_CACHE = (
    REPO
    / "eval/src/benchmark/results/pace_research/facet_embeddings/20261128-v33-planned-facets-r2.json"
)


def _read_target_cases(path: Path) -> list[dict[str, str]]:
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    by_id = {str(row["question_id"]): row for row in rows}
    if any(question_id not in by_id for question_id in TARGET_IDS):
        raise ValueError("frozen development cases do not include both NT targets")
    return [
        {"question_id": question_id, "question": str(by_id[question_id]["question"])}
        for question_id in TARGET_IDS
    ]


def _three_arm_queries(question: str) -> dict[str, tuple[str, ...]]:
    planned = plan_search_facets(question)
    if NT_FACET not in planned:
        raise ValueError(f"current query planner omitted the target facet: {question}")
    existing = tuple(facet for facet in planned[1:] if facet != NT_FACET)
    return {
        "question_only": (),
        "existing_facets": existing,
        "existing_plus_nt_facet": tuple((*existing, NT_FACET)),
    }


def _freeze_three_arms(
    case: dict[str, str],
    query_vectors: dict[str, list[float]],
    resources: SearchResources,
) -> dict[str, Any]:
    if any(
        len(vector) != resources.vectors.dimensions for vector in query_vectors.values()
    ):
        raise ValueError("cached query vectors do not match the vector index dimension")
    query_arms = _three_arm_queries(case["question"])
    return {
        name: _search_arm(case["question"], queries, query_vectors, resources)
        for name, queries in query_arms.items()
    }


def _freeze_cases(
    cases: list[dict[str, str]], cache: dict[str, Any], store: EvidenceStore
) -> list[dict[str, Any]]:
    resources = _load_search_resources(store)
    frozen = []
    for case in cases:
        vectors = _cached_vectors_for_question(
            case["question"], plan_search_facets(case["question"]), cache
        )
        frozen.append({**case, "arms": _freeze_three_arms(case, vectors, resources)})
    return frozen


def _score_target(
    frozen: dict[str, Any], gold: dict[str, Any], chunks: dict[int, dict[str, str]]
) -> dict[str, Any]:
    return {
        "question_id": frozen["question_id"],
        "question": frozen["question"],
        "arms": {
            name: _score_arm(arm, gold_record=gold, chunks_by_anchor=chunks)
            for name, arm in frozen["arms"].items()
        },
    }


def _score_targets(
    frozen: list[dict[str, Any]], dataset_path: Path, store: EvidenceStore
) -> list[dict[str, Any]]:
    gold_by_id = {
        str(row["question_id"]): row
        for row in json.loads(dataset_path.read_text(encoding="utf-8"))
    }
    chunks = _load_chunks(store)
    output = []
    for row in frozen:
        gold = gold_by_id[row["question_id"]]
        if str(gold["question"]) != row["question"]:
            raise ValueError(f"question mismatch for {row['question_id']}")
        output.append(_score_target(row, gold, chunks))
    return output


def _payload_hashes(hashes: dict[str, str]) -> dict[str, str]:
    return {
        "cases_sha256": hashes["cases_sha256"],
        "facet_cache_sha256": hashes["facet_cache_sha256"],
        "dataset_sha256": hashes["dataset_sha256"],
        "planner_code_sha256": hashes["planner_code_sha256"],
        "experiment_code_sha256": hashes["experiment_code_sha256"],
        "ablation_code_sha256": hashes["ablation_code_sha256"],
        "evidence_store_sha256": hashes["evidence_store_sha256"],
        "vector_projection_sha256": hashes["vector_projection_sha256"],
    }


def _capture_ablation_hashes(
    cases_path: Path, cache_path: Path, dataset_path: Path
) -> dict[str, str]:
    return {
        **_capture_input_hashes(cases_path, cache_path, dataset_path),
        "ablation_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }


def run(
    *,
    cases_path: Path = DEFAULT_CASES,
    cache_path: Path = DEFAULT_CACHE,
    dataset_path: Path = DEFAULT_DATASET,
    out_path: Path = OUTPUT,
) -> dict[str, Any]:
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    hashes = _capture_ablation_hashes(cases_path, cache_path, dataset_path)
    cache = _load_bound_cache(cache_path, hashes["cases_sha256"])
    if hashlib.sha256(NT_FACET.encode("utf-8")).hexdigest() not in cache["vectors"]:
        raise ValueError("facet cache is missing the target NT facet vector")
    cases = _read_target_cases(cases_path)
    with EvidenceStore(
        REPO
        / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store",
        read_only=True,
    ) as store:
        frozen = _freeze_cases(cases, cache, store)
        rows = _score_targets(frozen, dataset_path, store)
    _require_identical_hashes(
        hashes, _capture_ablation_hashes(cases_path, cache_path, dataset_path)
    )
    payload = {
        "artifact": "pace-nt-facet-incremental-ablation",
        "status": "completed_no_requests",
        "external_requests": 0,
        **_payload_hashes(hashes),
        "facet": NT_FACET,
        "question_ids": list(TARGET_IDS),
        "retrieval": {
            "channels": ["bm25", "vector"],
            "fusion_policy": "bm25_vector_rrf+query_level_rrf",
            "rrf_k": 60,
            "candidate_k_per_channel": 8,
            "result_k": 16,
        },
        "gold_isolation": "All three retrieval arms for both targets were frozen before gold fields were read.",
        "rows": rows,
        "limitations": [
            "Two development questions are a targeted diagnostic, not a population estimate.",
            "Metrics are retrieval proxies; no generation, Judge, or promotion decision is included.",
        ],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    report = run(
        cases_path=args.cases,
        cache_path=args.cache,
        dataset_path=args.dataset,
        out_path=args.out,
    )
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

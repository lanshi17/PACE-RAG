"""Audit a bounded cross-framework source-recall proxy.

The audit reuses frozen mature50 rows from the unified62 benchmark and a
frozen PACE depth-16 replay.  It compares one identical source-level metric;
it does not evaluate generation, safety, semantic quality, or production
readiness.
"""

from __future__ import annotations

import hashlib
import json
import random
import statistics
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from benchmark.datasets import dataset_path  # noqa: E402

from benchmark.common.unified_corpus import load_corpus_manifest  # noqa: E402

DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
SCORING = REPO / "eval/src/benchmark/qa/dataset/scoring_config.yaml"
CANDIDATE = REPO / "docs/archive/2026-12-02/pace-depth16-exact-fragment-paired-posthoc.json"
BASELINE_DIR = REPO / "eval/src/benchmark/results/unified62"
CORPUS_DIR = REPO / "eval/src/benchmark/data/corpus"
UNIFIED_TEXT = REPO / "eval/src/benchmark/data/light_rag_unified62/rag_storage/light_rag_unified62/kv_store_text_chunks.json"
PACE_TEXT = REPO / "eval/src/benchmark/data/light_rag_pace_b0_20260914/rag_storage/light_rag_pace_b0_20260914/kv_store_text_chunks.json"
FRAMEWORKS = ("graphrag", "lightrag", "kag", "hipporag")
BOOTSTRAP_SEED = 20261203
BOOTSTRAP_ROUNDS = 10000


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path) -> dict[str, Any] | list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def _mature_gold(dataset: list[dict[str, Any]]) -> dict[str, set[str]]:
    return {
        str(row["question_id"]): {
            str(source["guide"])
            for source in row.get("gold_sources", [])
            if source.get("guide")
        }
        for row in dataset
        if "PRE" not in str(row["question_id"])
    }


def _source_recall(retrieved: list[str], gold: set[str]) -> float:
    return len(set(retrieved) & gold) / len(gold) if gold else 1.0


def _corpus_fingerprint() -> str:
    manifest = load_corpus_manifest(CORPUS_DIR)
    documents = [
        {key: row.get(key) for key in ("source_id", "pdf_sha256", "input_file", "status")}
        for row in manifest.get("documents", [])
    ]
    payload = json.dumps(documents, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _text_fingerprint(path: Path) -> str:
    chunks = _load(path)
    assert isinstance(chunks, dict)
    payload = "".join(
        f"{key}:{hashlib.sha256(str(value.get('content', '')).encode()).hexdigest()}\n"
        for key, value in sorted(chunks.items())
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _baseline_scores(path: Path, gold: dict[str, set[str]]) -> dict[str, float]:
    payload = _load(path)
    assert isinstance(payload, dict)
    conditions = payload["metadata"]["benchmark_conditions"]
    if conditions["top_k"] != 16:
        raise ValueError(f"{path} is not a top_k=16 evaluation")
    rows = {str(row["question_id"]): row for row in payload["results"]}
    if not set(gold).issubset(rows):
        raise ValueError(f"{path} is missing mature50 rows")
    return {
        qid: _source_recall(
            list(rows[qid].get("retrieved_sources") or [])[:16], gold[qid]
        )
        for qid in gold
    }


def _candidate_scores(path: Path, gold: dict[str, set[str]]) -> dict[str, float]:
    payload = _load(path)
    assert isinstance(payload, dict)
    if payload.get("status") != "completed_local_offline_exploration":
        raise ValueError("PACE candidate is not a completed local offline replay")
    rows = {str(row["question_id"]): row for row in payload["rows"]}
    if set(rows) != set(gold):
        raise ValueError("PACE candidate does not contain exactly the mature50 rows")
    return {qid: float(rows[qid]["fragment_gold_source_recall"]) for qid in gold}


def _bootstrap_ci(deltas: list[float]) -> tuple[float, float]:
    rng = random.Random(BOOTSTRAP_SEED)
    means = [
        statistics.fmean(rng.choice(deltas) for _ in deltas)
        for _ in range(BOOTSTRAP_ROUNDS)
    ]
    means.sort()
    return means[int(0.025 * BOOTSTRAP_ROUNDS)], means[int(0.975 * BOOTSTRAP_ROUNDS) - 1]


def _paired_summary(candidate: dict[str, float], reference: dict[str, float]) -> dict[str, Any]:
    question_ids = sorted(candidate)
    deltas = [candidate[qid] - reference[qid] for qid in question_ids]
    confidence_interval = _bootstrap_ci(deltas)
    return {
        "candidate_mean": round(statistics.fmean(candidate.values()), 4),
        "reference_mean": round(statistics.fmean(reference.values()), 4),
        "mean_delta": round(statistics.fmean(deltas), 4),
        "paired_bootstrap_95_ci": [round(value, 4) for value in confidence_interval],
        "wins_ties_losses": [
            sum(delta > 0 for delta in deltas),
            sum(delta == 0 for delta in deltas),
            sum(delta < 0 for delta in deltas),
        ],
        "proxy_superiority_supported": confidence_interval[0] > 0,
    }


def _controls(gold: dict[str, set[str]]) -> dict[str, Any]:
    unified_text = _text_fingerprint(UNIFIED_TEXT)
    pace_text = _text_fingerprint(PACE_TEXT)
    return {
        "corpus_fingerprint": _corpus_fingerprint(),
        "corpus_text_fingerprint": unified_text,
        "pace_candidate_text_fingerprint": pace_text,
        "corpus_text_match": unified_text == pace_text,
        "dataset_sha256": _sha(DATASET),
        "scoring_config_sha256": _sha(SCORING),
        "mature_question_count": len(gold),
        "baseline_top_k": 16,
        "candidate_depth": 16,
        "pace_rrf_k": 60,
        "pace_candidate_limit": 16,
        "question_ids_match": True,
    }


def _provenance(root: Path) -> dict[str, Any]:
    return {
        "source": {
            "path": Path(__file__).resolve().relative_to(root).as_posix(),
            "sha256": _sha(Path(__file__).resolve()),
        },
        "dataset": {"path": DATASET.relative_to(root).as_posix(), "sha256": _sha(DATASET)},
        "scoring_config": {"path": SCORING.relative_to(root).as_posix(), "sha256": _sha(SCORING)},
        "unified_text_corpus": {"path": UNIFIED_TEXT.relative_to(root).as_posix(), "sha256": _sha(UNIFIED_TEXT)},
        "pace_text_corpus": {"path": PACE_TEXT.relative_to(root).as_posix(), "sha256": _sha(PACE_TEXT)},
        "candidate": {"path": CANDIDATE.relative_to(root).as_posix(), "sha256": _sha(CANDIDATE)},
        "references": {
            framework: {
                "path": (BASELINE_DIR / framework / "evaluation.json").relative_to(root).as_posix(),
                "sha256": _sha(BASELINE_DIR / framework / "evaluation.json"),
            }
            for framework in FRAMEWORKS
        },
    }


def _decision(comparison: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {
        "partial_proxy_frontier": all(row["mean_delta"] > 0 for row in comparison.values()),
        "proxy_superiority_supported_against_all": all(
            row["proxy_superiority_supported"] for row in comparison.values()
        ),
        "qa_generation_evaluated": False,
        "reme_required_for_qa": True,
        "independent_holdout_confirmed": False,
        "semantic_and_safety_review_complete": False,
        "production_promotion": False,
    }


def build_report(*, root: Path = REPO) -> dict[str, Any]:
    raise ValueError(
        "Cross-framework comparison disabled: the candidate replay used "
        "candidate_limit=16, and the reference and candidate contexts were "
        "measured at different stages. See docs/archive/2026-12-03/"
        "pace-cross-framework-comparison-correction.md."
    )


def _historical_report(*, root: Path = REPO) -> dict[str, Any]:
    """Retained for inspecting historical calculations; do not publish as comparison."""
    root = Path(root).resolve()
    dataset = _load(DATASET)
    assert isinstance(dataset, list)
    gold = _mature_gold(dataset)
    candidate = _candidate_scores(CANDIDATE, gold)
    references = {
        framework: _baseline_scores(BASELINE_DIR / framework / "evaluation.json", gold)
        for framework in FRAMEWORKS
    }
    comparison = {
        framework: _paired_summary(candidate, scores)
        for framework, scores in references.items()
    }
    return {
        "artifact": "pace-cross-framework-partial-proxy-v1",
        "status": "completed_local_offline_audit",
        "external_requests": 0,
        "scope": "cross_framework_partial_retrieval_proxy",
        "cross_framework_sota_claim": False,
        "metric": {
            "name": "exact_source_recall_at_depth16",
            "formula": "|retrieved_source_ids ∩ gold_source_ids| / |gold_source_ids|",
            "candidate_field": "fragment_gold_source_recall",
            "reference_field": "retrieved_sources from frozen evaluation rows",
            "not_context_recall": "This source-level proportion is distinct from unified62 binary Context Recall@16.",
        },
        "controls": _controls(gold),
        "candidate": {
            "name": "PACE exact_fragment_context",
            "mean": round(statistics.fmean(candidate.values()), 4),
            "n": len(candidate),
        },
        "references": comparison,
        "decision": _decision(comparison),
        "provenance": _provenance(root),
        "limitations": [
            "The comparison is one retrieval/source proxy, not an answer-quality or safety benchmark.",
            "The PACE replay is a post-hoc development artifact and is not an independent holdout.",
            "The candidate has no generation result; its mandatory ReMe QA path is therefore not evaluated here.",
            "Do not interpret this report as a cross-framework SOTA claim or production approval.",
        ],
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = args.out.resolve()
    if output.exists():
        raise FileExistsError(output)
    report = build_report()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

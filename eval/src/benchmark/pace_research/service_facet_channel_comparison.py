"""Paired BM25/vector/RRF replay over the current frozen service trace."""
from __future__ import annotations

import hashlib
import json
import statistics
from pathlib import Path
from typing import Any

from benchmark.pace_research.facet_endpoint_reserve_factorial import EVIDENCE_STORE
from benchmark.pace_research.gold_facet_evidence_coverage import content_terms
from benchmark.pace_research.incomplete_view_retrieval_experiment import (
    DEFAULT_DATASET,
    _gold_sources,
    _load_chunks,
    _score_arm,
)
from benchmark.pace_research.selector_reserve_ablation import (
    K,
    TOKEN_BUDGET,
    _reserve_candidate_ids,
    _select_candidates,
)
from benchmark.report.bm25_vector_rrf_ablation import _paired_bootstrap
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import bm25_vector_rrf
from prenatal_rag.retrieval.rrf import RANKING_K
from prenatal_rag.service import DEFAULT_CANDIDATE_LIMIT

REPO = Path(__file__).resolve().parents[4]
REPLAY = REPO / "docs/archive/2026-12-03/pace-service-facet-replay-current-v4.json"
ARMS = ("bm25", "vector", "rrf")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _candidate_pool(rankings: list[list[int]]) -> tuple[list[int], list[int]]:
    return _reserve_candidate_ids(rankings, DEFAULT_CANDIDATE_LIMIT)


def _freeze(row: dict[str, Any], store: EvidenceStore) -> dict[str, Any]:
    trace = row["trace"]
    query_rows = [item for item in trace if item.get("stage") == "query_recall"]
    channel_rankings = {
        arm: [list(map(int, item["channel_top_ids"][arm])) for item in query_rows]
        for arm in ("bm25", "vector")
    }
    rrf_rankings = [
        bm25_vector_rrf(
            item["channel_top_ids"]["bm25"],
            item["channel_top_ids"]["vector"],
            k=DEFAULT_CANDIDATE_LIMIT,
            rrf_k=RANKING_K,
        )
        for item in query_rows
    ]
    channel_rankings["rrf"] = rrf_rankings
    pools = {arm: _candidate_pool(ranks) for arm, ranks in channel_rankings.items()}
    observed = next(item["candidate_ids"] for item in trace if item.get("stage") == "query_rrf")
    if pools["rrf"][0] != list(map(int, observed)):
        raise ValueError(f"cannot reconstruct current RRF pool for {row['question_id']}")
    selections = {
        arm: _select_candidates(pool, set(reserves), store)
        for arm, (pool, reserves) in pools.items()
    }
    if selections["rrf"]["anchor_ids"] != list(map(int, row["anchor_ids"])):
        raise ValueError(f"cannot reproduce current RRF selection for {row['question_id']}")
    return {
        "question_id": row["question_id"],
        "facets": [item["query"] for item in query_rows],
        "candidate_pools": {arm: pool for arm, (pool, _) in pools.items()},
        "reserve_ids": {arm: reserves for arm, (_, reserves) in pools.items()},
        "selections": selections,
    }


def _candidate_metrics(
    candidate_ids: list[int], *, gold: dict[str, Any], chunks: dict[int, dict[str, str]], facets: list[str]
) -> dict[str, float]:
    sources = {chunks[anchor]["source_id"] for anchor in candidate_ids if anchor in chunks}
    gold_sources = _gold_sources(gold)
    terms = content_terms("\n".join(chunks[anchor]["text"] for anchor in candidate_ids if anchor in chunks))
    facet_recall = [len(content_terms(facet) & terms) / len(content_terms(facet)) for facet in facets if content_terms(facet)]
    return {
        "source_recall": len(sources & gold_sources) / len(gold_sources) if gold_sources else 0.0,
        "source_precision": len(sources & gold_sources) / len(sources) if sources else 0.0,
        "facet_term_recall": statistics.fmean(facet_recall) if facet_recall else 0.0,
    }


def run(*, output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(output)
    replay = json.loads(REPLAY.read_text())
    if replay.get("status") != "completed_no_requests" or replay.get("external_requests") != 0:
        raise ValueError("current service replay is not a completed offline artifact")
    cases = replay["rows"]
    frozen = []
    with EvidenceStore(EVIDENCE_STORE, read_only=True) as store:
        for row in cases:
            frozen.append(_freeze(row, store))
        chunks = _load_chunks(store)
    dataset = json.loads(DEFAULT_DATASET.read_text())
    gold = {str(item["question_id"]): item for item in dataset}
    arms: dict[str, list[dict[str, Any]]] = {arm: [] for arm in ARMS}
    rows = []
    for row in frozen:
        scores = {}
        for arm in ARMS:
            candidate = _candidate_metrics(row["candidate_pools"][arm], gold=gold[row["question_id"]], chunks=chunks, facets=row["facets"])
            answer_proxy = _score_arm(row["selections"][arm], gold_record=gold[row["question_id"]], chunks_by_anchor=chunks)
            scores[arm] = {"candidate": candidate, "selected": {k: answer_proxy[k] for k in ("macro_claim_overlap", "gold_source_recall", "selected_tokens")}}
            arms[arm].append(scores[arm])
        rows.append({"question_id": row["question_id"], "candidate_pools": row["candidate_pools"], "selected_anchor_ids": {arm: row["selections"][arm]["anchor_ids"] for arm in ARMS}, "metrics": scores})
    summary = {}
    for stage in ("candidate", "selected"):
        fields = ("source_recall", "source_precision", "facet_term_recall") if stage == "candidate" else ("macro_claim_overlap", "gold_source_recall", "selected_tokens")
        summary[stage] = {}
        for field in fields:
            values = {arm: [float(item[stage][field]) for item in arms[arm]] for arm in ARMS}
            summary[stage][field] = {arm: round(statistics.fmean(seq), 4) for arm, seq in values.items()}
            summary[stage][field]["rrf_vs_bm25"] = _paired_bootstrap(values["rrf"], values["bm25"])
            summary[stage][field]["rrf_vs_vector"] = _paired_bootstrap(values["rrf"], values["vector"])
            best_single = [max(values["bm25"][i], values["vector"][i]) for i in range(len(cases))]
            summary[stage][field]["rrf_vs_per_question_best_single"] = _paired_bootstrap(values["rrf"], best_single)
    inputs = {
        "replay": _sha(REPLAY),
        "dataset": _sha(DEFAULT_DATASET),
        "evidence_store": _sha(EVIDENCE_STORE / "evidence.sqlite3"),
        "runner": _sha(Path(__file__)),
        "selector_reconstruction": _sha(REPO / "eval/src/benchmark/pace_research/selector_reserve_ablation.py"),
        "selector_scoring": _sha(REPO / "eval/src/benchmark/pace_research/incomplete_view_retrieval_experiment.py"),
        "selector": _sha(REPO / "src/prenatal_rag/evidence/joint_selection.py"),
        "candidate_builder": _sha(REPO / "src/prenatal_rag/service/candidates.py"),
        "rrf": _sha(REPO / "src/prenatal_rag/retrieval/rrf.py"),
        "service_replay_runner": _sha(REPO / "eval/src/benchmark/pace_research/service_facet_replay.py"),
        "lexical_metric": _sha(REPO / "eval/src/benchmark/pace_research/gold_facet_evidence_coverage.py"),
        "bootstrap": _sha(REPO / "eval/src/benchmark/report/bm25_vector_rrf_ablation.py"),
    }
    result = {
        "artifact": "pace-service-facet-channel-comparison",
        "status": "completed_posthoc_no_requests",
        "external_requests": 0,
        "design": f"Paired 50-question replay; candidate_limit={DEFAULT_CANDIDATE_LIMIT} and RRF k={RANKING_K}; BM25-only, vector-only and BM25+vector RRF channel rankings are each passed through the same facet candidate fusion, boundary reserve and selector (k={K}, {TOKEN_BUDGET}-token budget), with metadata disabled to match the current service replay. RRF arm must reproduce frozen current service candidate pool and selected anchors exactly. All arms are frozen before gold is loaded.",
        "question_count": len(rows),
        "input_sha256": inputs,
        "summary": summary,
        "rows": rows,
        "limitations": ["Public development replay, not an independent holdout.", "Lexical/facet/source measures are retrieval proxies, not semantic answer quality or safety.", "This ablation substitutes retrieval rankings only; it does not establish framework-level SOTA."],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(output=args.out)["summary"], ensure_ascii=False))

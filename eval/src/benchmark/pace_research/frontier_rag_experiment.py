"""Offline frontier-RAG screening on the frozen PACE corpus.

This experiment isolates two literature-inspired, gold-blind controls:

* CRAG-style retrieval-quality gate: inspect only channel agreement and the
  returned context, then trigger at most one corrective facet retrieval;
* KAG-style numeric/temporal routing: send threshold/gestational-age queries
  through the existing planned-facet cache when the first context lacks a
  numeric signal.

Production retrieval remains BM25 + vector RRF(k=60). Gold is read only after
all baseline and adaptive contexts have been frozen.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
from pathlib import Path
from typing import Any

from benchmark.common.embeddings import decode_vector
from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from benchmark.pace_research.rrf_context_candidate import (
    DEFAULT_DATASET,
    DEFAULT_QUERY_VECTORS,
    DEFAULT_STORE,
    DEFAULT_VDB,
)
from benchmark.report.bm25_vector_rrf_ablation import _paired_bootstrap
from pace_runtime.facets import plan_search_facets
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import Bm25Index, OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest, search

DEFAULT_CASES = Path(
    "eval/src/benchmark/results/pace_research/paired_framework/20261127-v32-obligation-rrf8-preflight-r2/cases.jsonl"
)
DEFAULT_FACET_CACHE = Path(
    "eval/src/benchmark/results/pace_research/facet_embeddings/20261127-v33-planned-facets.json"
)
DEFAULT_OUT = Path("docs/archive/2026-11-29/pace-frontier-rag-experiment.json")
_NUMBER_SIGNAL = re.compile(r"\d|mm|毫米|周|week|threshold|range|crl|nt", re.IGNORECASE)


def _load_cases(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _fingerprint(*paths: Path) -> dict[str, str]:
    return {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def _quality_gate(question: str, response: Any) -> tuple[bool, list[str]]:
    """Return a deterministic, gold-blind corrective-retrieval decision."""
    reasons: list[str] = []
    trace = [item for item in response.trace if item.get("stage") == "query_recall"]
    if not trace:
        return True, ["missing_query_recall_trace"]
    first = trace[0]
    counts = first.get("channels") or {}
    bm25_count = int(counts.get("bm25") or 0)
    vector_count = int(counts.get("vector") or 0)
    if min(bm25_count, vector_count) == 0:
        reasons.append("empty_required_channel")
    channel_ids = first.get("channel_top_ids") or {}
    bm25_ids = set(channel_ids.get("bm25") or ())
    vector_ids = set(channel_ids.get("vector") or ())
    if bm25_ids and vector_ids:
        agreement = len(bm25_ids & vector_ids) / len(bm25_ids | vector_ids)
        if agreement < 0.25:
            reasons.append("low_bm25_vector_agreement")
    selected_text = "\n".join(str(item.text) for item in response.items)
    if not selected_text.strip():
        reasons.append("empty_context")
    numeric_query = bool(
        re.search(r"\d|mm|毫米|周|week|threshold|range|crl", question, re.IGNORECASE)
    )
    numeric_context = bool(
        re.search(r"\d|mm|毫米|周|week|threshold|range", selected_text, re.IGNORECASE)
    )
    if numeric_query and not numeric_context:
        reasons.append("numeric_boundary_signal_missing")
    if response.coverage.uncovered_facets:
        reasons.append("uncovered_question_terms")
    return bool(reasons), reasons


def run(
    *,
    cases_path: Path = DEFAULT_CASES,
    facet_cache_path: Path = DEFAULT_FACET_CACHE,
    out_path: Path = DEFAULT_OUT,
) -> dict[str, Any]:
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    cases = _load_cases(cases_path)
    whole_vectors = json.loads(DEFAULT_QUERY_VECTORS.read_text())
    facet_payload = json.loads(facet_cache_path.read_text())
    facet_by_text = {
        str(row["text"]): str(row["facet_id"])
        for row in facet_payload.get("facets", [])
    }
    facet_vectors = {
        str(key): decode_vector(value) for key, value in facet_payload["vectors"].items()
    }
    frozen: list[dict[str, Any]] = []
    with EvidenceStore(DEFAULT_STORE, read_only=True) as store:
        chunks = tuple(store.iter_chunks())
        projection = json.loads(DEFAULT_VDB.read_text())["data"]
        projection_texts = {str(row["__id__"]): str(row.get("content", "")) for row in projection}
        text_path = DEFAULT_VDB.parent / "kv_store_text_chunks.json"
        if text_path.exists():
            projection_texts.update(
                {str(k): str(v.get("content", "") if isinstance(v, dict) else v) for k, v in json.loads(text_path.read_text()).items()}
            )
        bm25 = Bm25Index.from_store(store)
        vectors = VectorIndex.from_vdb_json(DEFAULT_VDB)
        bridge = OverlapBridge.build(projection_texts, store)
        for case in cases:
            qid = str(case["question_id"])
            question = str(case["question"])
            query_vector = decode_vector(whole_vectors["queries"][qid])
            kwargs = {
                "store": store,
                "bm25": bm25,
                "bridge": bridge,
                "vectors": vectors,
                "embed_query": lambda _query, value=query_vector: value,
                "source_roles": lambda _source: frozenset({EvidenceRole.GUIDELINE}),
            }
            baseline = search(
                SearchRequest(question=question, k=16, candidate_limit=8), **kwargs
            )
            triggered, reasons = _quality_gate(question, baseline)
            selected = baseline
            mode = "baseline"
            facet_texts: tuple[str, ...] = ()
            missing_facets: list[str] = []
            if triggered:
                planned = plan_search_facets(question)
                facet_texts = tuple(planned[1:])
                facet_vectors_for_query: dict[str, list[float]] = {}
                for facet in planned:
                    facet_id = facet_by_text.get(facet)
                    if facet_id is None or facet_id not in facet_vectors:
                        missing_facets.append(facet)
                    else:
                        facet_vectors_for_query[facet] = facet_vectors[facet_id]
                if not missing_facets and facet_texts:
                    selected = search(
                        SearchRequest(
                            question=question,
                            queries=facet_texts,
                            k=16,
                            candidate_limit=8,
                        ),
                        **{
                            **kwargs,
                            "embed_query": lambda query, values=facet_vectors_for_query: values[query],
                        },
                    )
                    mode = "adaptive_facet"
            frozen.append(
                {
                    "question_id": qid,
                    "question": question,
                    "mode": mode,
                    "gate_triggered": triggered,
                    "gate_reasons": reasons,
                    "facet_queries": list(facet_texts),
                    "missing_facets": missing_facets,
                    "baseline_anchor_ids": [int(item.anchor_id) for item in baseline.items],
                    "selected_anchor_ids": [int(item.anchor_id) for item in selected.items],
                    "trace": [dict(step) for step in selected.trace],
                    "coverage": selected.coverage.as_dict(),
                }
            )

    # Gold is intentionally loaded only after every context has been frozen.
    gold = {str(row["question_id"]): row for row in json.loads(DEFAULT_DATASET.read_text())}
    chunk_by_id = {int(chunk.anchor_id): chunk for chunk in chunks}
    rows: list[dict[str, Any]] = []
    for item in frozen:
        gold_row = gold[item["question_id"]]
        claims = [str(value) for value in gold_row.get("must_have_statements", []) if str(value).strip()]
        evidence = [{"text": chunk_by_id[anchor].text, "source_id": chunk_by_id[anchor].source_id} for anchor in item["selected_anchor_ids"]]
        baseline_evidence = [{"text": chunk_by_id[anchor].text, "source_id": chunk_by_id[anchor].source_id} for anchor in item["baseline_anchor_ids"]]
        overlaps = [float(lexical_coverage(claim, evidence)["matched_term_ratio"]) for claim in claims]
        baseline_overlaps = [float(lexical_coverage(claim, baseline_evidence)["matched_term_ratio"]) for claim in claims]
        sources = {str(value.get("guide") or value.get("source_id") or "") for value in gold_row.get("gold_sources", []) if isinstance(value, dict)} - {""}
        selected_sources = {str(value["source_id"]) for value in evidence}
        rows.append({
            **item,
            "macro_claim_overlap": statistics.fmean(overlaps) if overlaps else 0.0,
            "baseline_macro_claim_overlap": statistics.fmean(baseline_overlaps) if baseline_overlaps else 0.0,
            "gold_source_recall": len(sources & selected_sources) / len(sources) if sources else None,
        })
    adaptive = [row for row in rows if row["mode"] == "adaptive_facet"]
    baseline = [row for row in rows if row["mode"] == "baseline"]
    paired = [row for row in rows if row["gate_triggered"] and row["mode"] == "adaptive_facet"]
    payload = {
        "artifact": "pace-frontier-rag-experiment",
        "status": "completed_no_requests",
        "external_requests": 0,
        "frameworks": ["CRAG-style retrieval-quality gate", "KAG-style numeric/temporal routing"],
        "rrf_k": 60,
        "gold_isolation": "All baseline and adaptive contexts were frozen before gold was read.",
        "inputs_sha256": _fingerprint(cases_path, facet_cache_path, DEFAULT_QUERY_VECTORS, DEFAULT_DATASET, DEFAULT_VDB),
        "summary": {
            "questions": len(rows),
            "gate_triggered": sum(bool(row["gate_triggered"]) for row in rows),
            "adaptive_questions": len(adaptive),
            "mean_macro_claim_overlap": round(statistics.fmean(row["macro_claim_overlap"] for row in rows), 4) if rows else 0.0,
            "mean_gold_source_recall": round(statistics.fmean(row["gold_source_recall"] for row in rows if row["gold_source_recall"] is not None), 4),
            "baseline_mean_overlap": round(statistics.fmean(row["macro_claim_overlap"] for row in baseline), 4) if baseline else None,
            "adaptive_mean_overlap": round(statistics.fmean(row["macro_claim_overlap"] for row in adaptive), 4) if adaptive else None,
            "paired_baseline_mean_overlap": round(statistics.fmean(row["baseline_macro_claim_overlap"] for row in paired), 4) if paired else None,
            "paired_adaptive_mean_overlap": round(statistics.fmean(row["macro_claim_overlap"] for row in paired), 4) if paired else None,
            "paired_mean_delta": round(statistics.fmean(row["macro_claim_overlap"] - row["baseline_macro_claim_overlap"] for row in paired), 4) if paired else None,
            "paired_bootstrap": _paired_bootstrap(
                [row["macro_claim_overlap"] for row in paired],
                [row["baseline_macro_claim_overlap"] for row in paired],
            ) if paired else None,
        },
        "rows": rows,
        "limitations": [
            "Development-set lexical overlap and source recall are proxies, not answer quality or safety.",
            "Adaptive path uses cached planned-facet vectors; no network requests were made.",
            "The adaptive arm is not promoted to production without a paired answer-level evaluation.",
        ],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    print(json.dumps(run(out_path=args.out), ensure_ascii=False))

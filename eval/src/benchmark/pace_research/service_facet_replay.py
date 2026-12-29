"""Replay the online planned-facet BM25+vector RRF path from cached vectors."""

from __future__ import annotations

import hashlib
import json
import statistics
from pathlib import Path
from typing import Any

from benchmark.common.embeddings import decode_vector
from benchmark.pace_research.rrf_context_candidate import (
    DEFAULT_DATASET,
    DEFAULT_STORE,
    DEFAULT_VDB,
)
from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from pace_runtime.facets import plan_search_facets
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import Bm25Index, OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest, search

DEFAULT_CASES = Path(
    "eval/src/benchmark/results/pace_research/paired_framework/20261127-v32-obligation-rrf8-preflight-r2/cases.jsonl"
)
DEFAULT_CACHE = Path(
    "eval/src/benchmark/results/pace_research/facet_embeddings/20261128-v33-planned-facets-r2.json"
)
DEFAULT_OUT = Path("docs/archive/2026-11-27/pace-service-facet-replay.json")


def _load_cases(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def selected_evidence(items: list[dict[str, Any]], chunks: dict[int, Any]) -> list[dict[str, str]]:
    """Score only the exact selected text, after verifying truth-store offsets."""
    evidence = []
    for item in items:
        chunk = chunks[int(item["anchor_id"])]
        text = item["text"]
        if item["source_id"] != chunk.source_id:
            raise ValueError("selected evidence source mismatch")
        if item.get("fragment_id") is None:
            expected = chunk.text
        else:
            start, end = item.get("fragment_char_start"), item.get("fragment_char_end")
            if type(start) is not int or type(end) is not int or not (chunk.char_start <= start < end <= chunk.char_end):
                raise ValueError("selected fragment offsets invalid")
            expected = chunk.text[start - chunk.char_start:end - chunk.char_start]
        if text != expected or hashlib.sha256(text.encode("utf-8")).hexdigest() != item["text_sha256"]:
            raise ValueError("selected evidence text mismatch")
        evidence.append({"text": text, "source_id": chunk.source_id})
    return evidence


def validate_facet_cache(cases: list[dict[str, Any]], cache: dict[str, Any]) -> None:
    """Reject stale caches before building indexes or running retrieval."""
    facet_texts = {str(row["text"]) for row in cache.get("facets", [])}
    missing = [
        (str(case["question_id"]), facet)
        for case in cases
        for facet in plan_search_facets(str(case["question"]))
        if facet not in facet_texts
    ]
    if missing:
        question_id, facet = missing[0]
        raise ValueError(
            f"facet cache missing planned facet for {question_id}: {facet}"
        )


def run(
    *,
    cases_path: Path = DEFAULT_CASES,
    cache_path: Path = DEFAULT_CACHE,
    out_path: Path = DEFAULT_OUT,
) -> dict[str, Any]:
    if out_path.exists():
        raise FileExistsError(out_path)
    if not cache_path.exists():
        raise FileNotFoundError(f"facet cache is incomplete or missing: {cache_path}")
    cases_sha256 = hashlib.sha256(cases_path.read_bytes()).hexdigest()
    cache_preview = json.loads(cache_path.read_text(encoding="utf-8"))
    if cache_preview.get("cases_sha256") != cases_sha256:
        raise ValueError(
            "facet cache cases hash mismatch: "
            f"expected {cases_sha256}, got {cache_preview.get('cases_sha256')}"
        )
    cases = _load_cases(cases_path)
    validate_facet_cache(cases, cache_preview)
    text_path = DEFAULT_VDB.parent / "kv_store_text_chunks.json"
    inputs = [cases_path, cache_path, DEFAULT_DATASET, DEFAULT_STORE / "evidence.sqlite3", DEFAULT_VDB,
              Path(__file__), Path("src/pace_runtime/facets.py"), Path("src/prenatal_rag/service/search.py"),
              Path("src/prenatal_rag/service/candidates.py"), Path("src/prenatal_rag/retrieval/pipeline.py"),
              Path("src/prenatal_rag/retrieval/vectors.py"), Path("src/prenatal_rag/retrieval/rrf.py"),
              Path("src/prenatal_rag/retrieval/bm25.py"), Path("src/prenatal_rag/retrieval/bridge.py"),
              Path("src/prenatal_rag/evidence/joint_selection.py"),
              Path("eval/src/benchmark/pace_research/gold_facet_evidence_coverage.py")]
    if text_path.is_file():
        inputs.append(text_path)
    input_hashes = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in inputs}
    cache = cache_preview
    facet_vectors = {
        str(key): decode_vector(value) for key, value in cache["vectors"].items()
    }
    facet_by_text = {str(row["text"]): str(row["facet_id"]) for row in cache["facets"]}
    frozen: list[dict[str, Any]] = []
    projection_payload = json.loads(DEFAULT_VDB.read_text(encoding="utf-8"))
    projection_texts = {
        str(row["__id__"]): str(row.get("content", ""))
        for row in projection_payload["data"]
    }
    if text_path.exists():
        projection_texts.update(
            {
                str(k): str(v.get("content", "") if isinstance(v, dict) else v)
                for k, v in json.loads(text_path.read_text()).items()
            }
        )
    with EvidenceStore(DEFAULT_STORE, read_only=True) as store:
        bm25 = Bm25Index.from_store(store)
        vectors = VectorIndex.from_vdb_json(DEFAULT_VDB)
        bridge = OverlapBridge.build(projection_texts, store)
        for case in cases:
            question = str(case["question"])
            facets = plan_search_facets(question)
            vector_by_query = {
                facet: facet_vectors[facet_by_text[facet]] for facet in facets
            }
            response = search(
                SearchRequest(
                    question=question,
                    queries=tuple(facets[1:]),
                    k=16,
                    candidate_limit=8,
                ),
                store=store,
                bm25=bm25,
                bridge=bridge,
                vectors=vectors,
                embed_query=lambda query, values=vector_by_query: values[query],
                source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
            )
            frozen.append(
                {
                    "question_id": str(case["question_id"]),
                    "anchor_ids": [int(item.anchor_id) for item in response.items],
                    "selected_items": [item.as_dict() for item in response.items],
                    "trace": [dict(item) for item in response.trace],
                    "coverage": response.coverage.as_dict(),
                }
            )
    # Gold is read only after every online-path context has been frozen.
    gold = {
        str(row["question_id"]): row
        for row in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
    }
    with EvidenceStore(DEFAULT_STORE, read_only=True) as store:
        chunks = {int(chunk.anchor_id): chunk for chunk in store.iter_chunks()}
    metrics = []
    for row in frozen:
        g = gold[row["question_id"]]
        evidence = selected_evidence(row["selected_items"], chunks)
        claims = [
            str(value)
            for value in g.get("must_have_statements", [])
            if str(value).strip()
        ]
        overlaps = [
            float(lexical_coverage(claim, evidence)["matched_term_ratio"])
            for claim in claims
        ]
        sources = {
            str(value.get("guide") or value.get("source_id") or "")
            for value in g.get("gold_sources", [])
            if isinstance(value, dict)
        } - {""}
        selected_sources = {str(item["source_id"]) for item in evidence}
        metrics.append(
            {
                **row,
                "macro_claim_overlap": statistics.fmean(overlaps) if overlaps else 0.0,
                "gold_source_recall": len(sources & selected_sources) / len(sources)
                if sources
                else None,
            }
        )
    if input_hashes != {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in inputs}:
        raise RuntimeError("replay inputs changed during execution")
    payload = {
        "artifact": "pace-service-facet-replay",
        "status": "completed_no_requests",
        "external_requests": 0,
        "gold_isolation": "All online facet service searches were frozen before reading gold.",
        "cases_sha256": hashlib.sha256(cases_path.read_bytes()).hexdigest(),
        "facet_cache_sha256": hashlib.sha256(cache_path.read_bytes()).hexdigest(),
        "input_binding": {"cases_sha256": input_hashes[str(cases_path)],
                          "evidence_store_sha256": input_hashes[str(DEFAULT_STORE / "evidence.sqlite3")],
                          "dataset_sha256": input_hashes[str(DEFAULT_DATASET)]},
        "input_sha256": input_hashes,
        "facet_count": cache["facet_count"],
        "summary": {
            "questions": len(metrics),
            "mean_macro_claim_overlap": round(
                statistics.fmean(row["macro_claim_overlap"] for row in metrics), 4
            ),
            "mean_gold_source_recall": round(
                statistics.fmean(
                    row["gold_source_recall"]
                    for row in metrics
                    if row["gold_source_recall"] is not None
                ),
                4,
            ),
            "mean_anchor_count": round(
                statistics.fmean(len(row["anchor_ids"]) for row in metrics), 3
            ),
            "mean_query_recall_stages": round(
                statistics.fmean(
                    sum(item.get("stage") == "query_recall" for item in row["trace"])
                    for row in metrics
                ),
                3,
            ),
        },
        "rows": metrics,
        "limitations": [
            "Lexical coverage and source recall are proxies, not semantic answer quality or safety.",
            "Facet vectors were generated through the configured relay and are not independently price-audited.",
        ],
    }
    with out_path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return payload


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))

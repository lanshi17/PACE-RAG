"""Gold-isolated sweep of CRAG-style retrieval-quality gate policies.

Every question's baseline and corrective facet context is frozen before gold
is read. Policies are then evaluated post-hoc by agreement threshold, which
keeps policy selection auditable and prevents gold leakage into retrieval.
"""

from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[3]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import hashlib
import json
import re
import statistics
from pathlib import Path
from typing import Any

from benchmark.common.embeddings import decode_vector
from benchmark.pace_research.frontier_rag_experiment import (
    DEFAULT_CASES,
    DEFAULT_FACET_CACHE,
    DEFAULT_QUERY_VECTORS,
    DEFAULT_STORE,
    DEFAULT_VDB,
    _load_cases,
)
from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from benchmark.report.bm25_vector_rrf_ablation import _paired_bootstrap
from pace_runtime.facets import plan_search_facets
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import Bm25Index, OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest, search

DEFAULT_OUT = Path("docs/archive/2026-11-29/pace-frontier-gate-sweep.json")
THRESHOLDS = (0.0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35)
_NUMERIC = re.compile(r"\d|mm|毫米|周|week|threshold|range", re.IGNORECASE)


def _agreement(response: Any) -> float:
    row = next((item for item in response.trace if item.get("stage") == "query_recall"), {})
    channels = row.get("channel_top_ids") or {}
    left, right = set(channels.get("bm25") or ()), set(channels.get("vector") or ())
    union = left | right
    return len(left & right) / len(union) if union else 1.0


def _numeric_gap(question: str, response: Any) -> bool:
    numeric_query = bool(re.search(r"\d|mm|毫米|周|week|threshold|range|crl", question, re.IGNORECASE))
    text = "\n".join(str(item.text) for item in response.items)
    return numeric_query and not bool(_NUMERIC.search(text))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _freeze(*, cases_path: Path, facet_cache_path: Path) -> list[dict[str, Any]]:
    cases = _load_cases(cases_path)
    whole_vectors = json.loads(DEFAULT_QUERY_VECTORS.read_text())
    facet_payload = json.loads(facet_cache_path.read_text())
    facet_by_text = {str(row["text"]): str(row["facet_id"]) for row in facet_payload.get("facets", [])}
    facet_vectors = {str(key): decode_vector(value) for key, value in facet_payload["vectors"].items()}
    frozen: list[dict[str, Any]] = []
    with EvidenceStore(DEFAULT_STORE, read_only=True) as store:
        projection = json.loads(DEFAULT_VDB.read_text())["data"]
        projection_texts = {str(row["__id__"]): str(row.get("content", "")) for row in projection}
        text_path = DEFAULT_VDB.parent / "kv_store_text_chunks.json"
        if text_path.exists():
            projection_texts.update({str(k): str(v.get("content", "") if isinstance(v, dict) else v) for k, v in json.loads(text_path.read_text()).items()})
        bm25 = Bm25Index.from_store(store)
        vectors = VectorIndex.from_vdb_json(DEFAULT_VDB)
        bridge = OverlapBridge.build(projection_texts, store)
        for case in cases:
            qid, question = str(case["question_id"]), str(case["question"])
            whole_vector = decode_vector(whole_vectors["queries"][qid])
            common = {
                "store": store,
                "bm25": bm25,
                "bridge": bridge,
                "vectors": vectors,
                "source_roles": lambda _source: frozenset({EvidenceRole.GUIDELINE}),
            }
            baseline = search(
                SearchRequest(question=question, k=16, candidate_limit=8),
                **common,
                embed_query=lambda _query, value=whole_vector: value,
            )
            planned = plan_search_facets(question)
            facet_vectors_for_query = {
                facet: facet_vectors[facet_by_text[facet]]
                for facet in planned
                if facet in facet_by_text and facet_by_text[facet] in facet_vectors
            }
            missing = [facet for facet in planned if facet not in facet_vectors_for_query]
            corrective = None
            if not missing and len(planned) > 1:
                corrective = search(
                    SearchRequest(question=question, queries=tuple(planned[1:]), k=16, candidate_limit=8),
                    **common,
                    embed_query=lambda query, values=facet_vectors_for_query: values[query],
                )
            frozen.append({
                "question_id": qid,
                "question": question,
                "agreement": round(_agreement(baseline), 6),
                "numeric_gap": _numeric_gap(question, baseline),
                "planned_facets": list(planned),
                "missing_facets": missing,
                "baseline_anchor_ids": [int(item.anchor_id) for item in baseline.items],
                "corrective_anchor_ids": [int(item.anchor_id) for item in corrective.items] if corrective else None,
            })
    return frozen


def _metrics(frozen: list[dict[str, Any]], threshold: float, *, include_numeric_gap: bool, gold: dict[str, Any], chunks: dict[int, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for item in frozen:
        trigger = item["agreement"] < threshold or (include_numeric_gap and item["numeric_gap"])
        use_corrective = trigger and item["corrective_anchor_ids"] is not None
        selected_ids = item["corrective_anchor_ids"] if use_corrective else item["baseline_anchor_ids"]
        base_evidence = [{"text": chunks[aid].text, "source_id": chunks[aid].source_id} for aid in item["baseline_anchor_ids"]]
        selected_evidence = [{"text": chunks[aid].text, "source_id": chunks[aid].source_id} for aid in selected_ids]
        claims = [str(value) for value in gold[item["question_id"]].get("must_have_statements", []) if str(value).strip()]
        base_scores = [float(lexical_coverage(claim, base_evidence)["matched_term_ratio"]) for claim in claims]
        selected_scores = [float(lexical_coverage(claim, selected_evidence)["matched_term_ratio"]) for claim in claims]
        rows.append({
            "question_id": item["question_id"],
            "agreement": item["agreement"],
            "numeric_gap": item["numeric_gap"],
            "triggered": trigger,
            "used_corrective": use_corrective,
            "baseline_overlap": statistics.fmean(base_scores) if base_scores else 0.0,
            "selected_overlap": statistics.fmean(selected_scores) if selected_scores else 0.0,
        })
    paired = [row for row in rows if row["used_corrective"]]
    return {
        "threshold": threshold,
        "include_numeric_gap": include_numeric_gap,
        "triggered": sum(row["triggered"] for row in rows),
        "corrective": len(paired),
        "mean_delta_corrective": round(statistics.fmean(row["selected_overlap"] - row["baseline_overlap"] for row in paired), 4) if paired else None,
        "paired": _paired_bootstrap([row["selected_overlap"] for row in paired], [row["baseline_overlap"] for row in paired]) if paired else None,
        "rows": rows,
    }


def run(*, cases_path: Path = DEFAULT_CASES, facet_cache_path: Path = DEFAULT_FACET_CACHE, out_path: Path = DEFAULT_OUT) -> dict[str, Any]:
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    frozen = _freeze(cases_path=cases_path, facet_cache_path=facet_cache_path)
    # Gold is read only after baseline and corrective contexts for all cases are frozen.
    gold = {str(row["question_id"]): row for row in json.loads(dataset_path("prenatal-qa-unified62-seed42").read_text())}
    with EvidenceStore(DEFAULT_STORE, read_only=True) as store:
        chunks = {int(chunk.anchor_id): chunk for chunk in store.iter_chunks()}
    policies = [_metrics(frozen, threshold, include_numeric_gap=include_gap, gold=gold, chunks=chunks) for include_gap in (False, True) for threshold in THRESHOLDS]
    payload = {
        "artifact": "pace-frontier-gate-sweep",
        "status": "completed_no_requests",
        "external_requests": 0,
        "gold_isolation": "All baseline and corrective contexts were frozen before gold was read.",
        "inputs_sha256": {str(path): _sha256(path) for path in (cases_path, facet_cache_path, DEFAULT_QUERY_VECTORS, DEFAULT_VDB)},
        "policies": policies,
        "limitations": [
            "Lexical claim overlap is a retrieval proxy, not answer quality or safety.",
            "Policy choice is exploratory and must be confirmed by paired answer-level evaluation.",
            "No policy changes production retrieval or RRF(k=60).",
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

"""Fixed-threshold holdout for the CRAG-style gate.

The threshold is fixed at 0.15 from the prior development sweep. This module
uses only PRE questions and their independently generated embedding cache;
gold is read after all contexts are frozen.
"""

from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[4]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import base64
import hashlib
import json
import statistics
from pathlib import Path
from array import array
from typing import Any

from benchmark.pace_research.frontier_gate_sweep import _agreement
from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from pace_runtime.facets import plan_search_facets
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import Bm25Index, OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest, search

CASES = Path("eval/src/benchmark/results/pace_research/holdout/pre_cases.jsonl")
CACHE = Path("eval/src/benchmark/results/pace_research/holdout/pre_facet_embeddings.json")
DATASET = dataset_path("prenatal-qa-unified62-seed42")
STORE = Path("tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store")
VDB = Path("eval/src/benchmark/data/light_rag_pace_b0_20260914/rag_storage/light_rag_pace_b0_20260914/vdb_chunks.json")
OUT = Path("docs/archive/2026-11-29/pace-frontier-holdout.json")
THRESHOLD = 0.15


def _decode(value: str) -> list[float]:
    raw = array("f")
    raw.frombytes(base64.b64decode(value, validate=True))
    return [float(v) for v in raw]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(*, out_path: Path = OUT) -> dict[str, Any]:
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    cases = [json.loads(line) for line in CASES.read_text().splitlines() if line.strip()]
    cache = json.loads(CACHE.read_text())
    facet_by_text = {str(row["text"]): str(row["facet_id"]) for row in cache["facets"]}
    vectors = {str(key): _decode(value) for key, value in cache["vectors"].items()}
    frozen: list[dict[str, Any]] = []
    with EvidenceStore(STORE, read_only=True) as store:
        payload = json.loads(VDB.read_text())
        projection = {str(row["__id__"]): str(row.get("content", "")) for row in payload["data"]}
        text_path = VDB.parent / "kv_store_text_chunks.json"
        if text_path.exists():
            projection.update({str(k): str(v.get("content", "") if isinstance(v, dict) else v) for k, v in json.loads(text_path.read_text()).items()})
        bm25 = Bm25Index.from_store(store)
        vector_index = VectorIndex.from_vdb_json(VDB)
        bridge = OverlapBridge.build(projection, store)
        common = {"store": store, "bm25": bm25, "bridge": bridge, "vectors": vector_index, "source_roles": lambda _source: frozenset({EvidenceRole.GUIDELINE})}
        for case in cases:
            qid, question = str(case["question_id"]), str(case["question"])
            planned = plan_search_facets(question)
            missing = [facet for facet in planned if facet not in facet_by_text or facet_by_text[facet] not in vectors]
            if missing:
                raise ValueError(f"missing holdout vectors for {qid}: {missing}")
            by_query = {facet: vectors[facet_by_text[facet]] for facet in planned}
            baseline = search(SearchRequest(question=question, k=16, candidate_limit=8), **common, embed_query=lambda _q, v=by_query[planned[0]]: v)
            corrective = search(SearchRequest(question=question, queries=tuple(planned[1:]), k=16, candidate_limit=8), **common, embed_query=lambda q, values=by_query: values[q]) if len(planned) > 1 else baseline
            frozen.append({"question_id": qid, "question": question, "agreement": _agreement(baseline), "baseline_anchor_ids": [int(x.anchor_id) for x in baseline.items], "corrective_anchor_ids": [int(x.anchor_id) for x in corrective.items], "planned_facets": len(planned)})

    # Gold is read only after every holdout context is frozen.
    gold = {str(row["question_id"]): row for row in json.loads(DATASET.read_text())}
    with EvidenceStore(STORE, read_only=True) as store:
        chunks = {int(chunk.anchor_id): chunk for chunk in store.iter_chunks()}
    rows: list[dict[str, Any]] = []
    for item in frozen:
        selected = item["corrective_anchor_ids"] if item["agreement"] < THRESHOLD else item["baseline_anchor_ids"]
        base_evidence = [{"text": chunks[a].text, "source_id": chunks[a].source_id} for a in item["baseline_anchor_ids"]]
        selected_evidence = [{"text": chunks[a].text, "source_id": chunks[a].source_id} for a in selected]
        claims = [str(v) for v in gold[item["question_id"]].get("must_have_statements", []) if str(v).strip()]
        base_scores = [float(lexical_coverage(c, base_evidence)["matched_term_ratio"]) for c in claims]
        selected_scores = [float(lexical_coverage(c, selected_evidence)["matched_term_ratio"]) for c in claims]
        sources = {str(v.get("guide") or v.get("source_id") or "") for v in gold[item["question_id"]].get("gold_sources", []) if isinstance(v, dict)} - {""}
        selected_sources = {str(v["source_id"]) for v in selected_evidence}
        rows.append({**item, "triggered": item["agreement"] < THRESHOLD, "baseline_overlap": statistics.fmean(base_scores) if base_scores else 0.0, "selected_overlap": statistics.fmean(selected_scores) if selected_scores else 0.0, "gold_source_recall": len(sources & selected_sources) / len(sources) if sources else None})
    triggered = [r for r in rows if r["triggered"]]
    payload = {"artifact": "pace-frontier-holdout", "status": "completed_no_requests", "external_requests": 0, "fixed_threshold": THRESHOLD, "gold_isolation": "All PRE baseline and corrective contexts were frozen before gold was read.", "inputs_sha256": {str(p): _sha(p) for p in (CASES, CACHE, DATASET, VDB)}, "summary": {"questions": len(rows), "triggered": len(triggered), "mean_baseline_overlap": round(statistics.fmean(r["baseline_overlap"] for r in rows), 4), "mean_selected_overlap": round(statistics.fmean(r["selected_overlap"] for r in rows), 4), "mean_delta": round(statistics.fmean(r["selected_overlap"] - r["baseline_overlap"] for r in rows), 4), "triggered_delta": round(statistics.fmean(r["selected_overlap"] - r["baseline_overlap"] for r in triggered), 4) if triggered else None, "mean_gold_source_recall": round(statistics.fmean(r["gold_source_recall"] for r in rows if r["gold_source_recall"] is not None), 4)}, "rows": rows, "limitations": ["PRE questions were held out from development threshold selection but are adversarial/development probes, not an independent clinical benchmark.", "Metrics are lexical/source proxies; no answer-generation or safety score is claimed."]}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    print(json.dumps(run(out_path=args.out), ensure_ascii=False))

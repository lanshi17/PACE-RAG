"""Materialize frozen service-facet contexts as a paired-run comparison input."""

from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[4]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import copy
import hashlib
import json
from pathlib import Path

from prenatal_rag.evidence_store import EvidenceStore

REPO = Path(__file__).resolve().parents[4]
SOURCE = (
    REPO
    / "eval/src/benchmark/results/pace_research/context_candidates/20261125-bm25-vector-rrf-top8-context-v1.json"
)
REPLAY = REPO / "docs/archive/2026-11-27/pace-service-facet-replay.json"
DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
STORE = (
    REPO
    / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store"
)
OUT = (
    REPO
    / "eval/src/benchmark/results/pace_research/context_candidates/20261127-service-facet-rrf-context-v1.json"
)


def build(*, out: Path = OUT) -> dict:
    if out.exists():
        raise FileExistsError(f"refusing to overwrite {out}")
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    replay = json.loads(REPLAY.read_text(encoding="utf-8"))
    records = {str(row["question_id"]): row for row in source["records"]}
    replay_rows = {str(row["question_id"]): row for row in replay["rows"]}
    with EvidenceStore(STORE, read_only=True) as store:
        chunks = {int(chunk.anchor_id): chunk for chunk in store.iter_chunks()}
        for qid, row in records.items():
            anchors = replay_rows[qid]["anchor_ids"]
            selected = []
            for index, anchor in enumerate(anchors):
                chunk = chunks[int(anchor)]
                selected.append(
                    {
                        "anchor_id": int(anchor),
                        "fragment_id": f"{int(anchor)}:service",
                        "source_id": str(chunk.source_id),
                        "text": str(chunk.text).strip(),
                    }
                )
            row["pace_selector"]["selected_fragments"] = selected
            row["pace_selector"]["n_selected"] = len(selected)
            row["pace_selector"]["selector_tokens"] = sum(
                len(str(item["text"]).split()) for item in selected
            )
            row["pace_selector"]["retrieval"] = {
                "channels": ["bm25", "vector"],
                "fusion_policy": "bm25_vector_rrf+query_level_rrf",
                "rrf_k": 60,
                "candidate_k_per_channel": 8,
                "query_count": sum(
                    item.get("stage") == "query_recall"
                    for item in replay_rows[qid]["trace"]
                ),
                "anchor_ids": [int(value) for value in anchors],
            }
    output = copy.deepcopy(source)
    source_summary = copy.deepcopy(source.get("summary", {}))
    service_rows = {str(row["question_id"]): row for row in replay["rows"]}
    for row in output["records"]:
        qid = str(row["question_id"])
        service_row = service_rows[qid]
        row["systems"]["PACE_service_planned_facet_RRF"] = {
            "macro_claim_overlap": service_row.get("macro_claim_overlap"),
            "gold_source_recall": service_row.get("gold_source_recall"),
            "selected_anchor_ids": list(service_row.get("anchor_ids", [])),
            "n_selected": len(service_row.get("anchor_ids", [])),
            "within_budget": True,
        }
    service_macro = [
        float(row.get("macro_claim_overlap", 0.0)) for row in service_rows.values()
    ]
    service_recall = [
        float(row["gold_source_recall"])
        for row in service_rows.values()
        if row.get("gold_source_recall") is not None
    ]
    output.update(
        {
            "experiment": "pace-service-planned-facet-bm25-vector-rrf-context-v1",
            "scope": "frozen PACE service path with gold-blind planned retrieval facets, per-facet BM25+vector RRF and query-level RRF",
            "retrieval": {
                "channels": ["bm25", "vector"],
                "fusion_policy": "bm25_vector_rrf+query_level_rrf",
                "candidate_k_per_channel": 8,
                "rrf_k": 60,
                "planned_facets": True,
                "facet_cache_sha256": replay["facet_cache_sha256"],
            },
            "external_requests": 0,
            "gold_isolation": "service facet contexts were frozen before gold was read",
            "summary_basis": "online service metrics are recorded separately; source summary is retained only as an offline snapshot",
            "source_summary_snapshot": source_summary,
            "summary": {
                "n_questions": len(service_rows),
                "mean_macro_claim_overlap": sum(service_macro) / len(service_macro)
                if service_macro
                else None,
                "mean_gold_source_recall": sum(service_recall) / len(service_recall)
                if service_recall
                else None,
                "external_requests": 0,
            },
            "derived_from": {
                "source_comparison_sha256": hashlib.sha256(
                    SOURCE.read_bytes()
                ).hexdigest(),
                "service_replay_sha256": hashlib.sha256(
                    REPLAY.read_bytes()
                ).hexdigest(),
                "dataset_sha256": hashlib.sha256(DATASET.read_bytes()).hexdigest(),
                "evidence_store_sha256": hashlib.sha256(
                    (STORE / "evidence.sqlite3").read_bytes()
                ).hexdigest(),
            },
        }
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {
        "path": str(out),
        "records": len(output["records"]),
        "external_requests": 0,
        "experiment": output["experiment"],
    }


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False))

"""Freeze a gold-blind paired-input comparison from the current ReMe+ pipeline.

The builder reads only question text, frozen ReMe hits, the source manifest and
the local EvidenceStore.  Gold fields are intentionally never loaded.  The
result can be consumed by ``paired_framework_run`` without rebuilding context.
"""

from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[2]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from benchmark.pace_research.reme_plus_pipeline_offline_audit import FrozenReMeBackend
from reme_pace_adapter import (
    EvidenceStoreBackend,
    ReMePlusPipeline,
    ReMePlusPipelineConfig,
)
from prenatal_rag.evidence_store import EvidenceStore

REPO = Path(__file__).resolve().parents[2]
BASE_COMPARISON = REPO / "tmp/pace-reme-plus-comparison-20261116-current.json"
REME_RESULTS = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/reme-results.json"
ANCHORS = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/anchors.json"
DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
EVIDENCE_STORE = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store"
DEFAULT_OUT = REPO / "tmp/pace-reme-plus-pipeline-comparison-20261116-v1.json"


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _anchor_id(hit: dict[str, Any]) -> int:
    return int(str(hit.get("path", "")).rsplit("/", 1)[-1].split(".", 1)[0])


def build(
    *,
    base_comparison_path: Path = BASE_COMPARISON,
    reme_results_path: Path = REME_RESULTS,
    anchors_path: Path = ANCHORS,
    dataset_path: Path = DATASET,
    evidence_store_path: Path = EVIDENCE_STORE,
    out_path: Path | None = None,
) -> dict[str, Any]:
    base_path = Path(base_comparison_path)
    reme_path = Path(reme_results_path)
    anchors_path = Path(anchors_path)
    dataset_path = Path(dataset_path)
    dataset = {
        str(row["question_id"]): str(row["question"])
        for row in json.loads(dataset_path.read_text(encoding="utf-8"))
    }
    base = json.loads(base_path.read_text(encoding="utf-8"))
    reme = json.loads(reme_path.read_text(encoding="utf-8"))
    source_manifest = {
        int(row["anchor_id"]): row
        for row in json.loads(anchors_path.read_text(encoding="utf-8"))
    }
    base_rows = {str(row["question_id"]): row for row in base["records"]}
    reme_rows = {str(row["question_id"]): row for row in reme["rows"]}
    if set(base_rows) != set(reme_rows) or set(reme_rows) - set(dataset):
        raise ValueError("frozen comparison, ReMe results and question sets differ")
    if base.get("materials", {}).get("dataset_sha256") != reme.get("materials", {}).get("dataset_sha256"):
        raise ValueError("frozen comparison and ReMe results use different datasets")

    config = ReMePlusPipelineConfig(
        search_limit=8,
        max_candidates=32,
        context_budget=8192,
        preserve_native=True,
    )
    rows: list[dict[str, Any]] = []
    selection_gold_isolation = "only question text, frozen ReMe hits, anchor manifest and local EvidenceStore entered selection"
    with EvidenceStore(Path(evidence_store_path), read_only=True) as store:
        supplemental = EvidenceStoreBackend(store)
        for qid in [str(row["question_id"]) for row in base["records"]]:
            base_row = dict(base_rows[qid])
            # Keep the generated-case input gold-blind even though the source
            # comparison artifact itself contains posthoc gold diagnostics.
            base_row.pop("gold_sources", None)
            systems = base_row.get("systems")
            if isinstance(systems, dict):
                for system_payload in systems.values():
                    if isinstance(system_payload, dict):
                        for key in tuple(system_payload):
                            if "gold" in str(key).casefold():
                                system_payload.pop(key, None)
            selected_ids = [
                int(value)
                for value in base_row["systems"]["ReMe_expanded_ordered_pack"]["selected_anchor_ids"]
            ]
            by_anchor: dict[int, list[dict[str, Any]]] = {}
            for hit in reme_rows[qid].get("results", []):
                by_anchor.setdefault(_anchor_id(hit), []).append(hit)
            native_hits: list[dict[str, Any]] = []
            for anchor_id in selected_ids:
                if anchor_id not in source_manifest or not by_anchor.get(anchor_id):
                    raise ValueError(f"selected ReMe hit is absent for {qid}/{anchor_id}")
                native_hits.append(by_anchor[anchor_id].pop(0))

            pipeline = ReMePlusPipeline(
                FrozenReMeBackend(native_hits),
                supplemental_backend=supplemental,
                source_manifest=source_manifest,
                config=config,
            )
            result = pipeline.run(dataset[qid])
            selected_fragments: list[dict[str, Any]] = []
            for fragment in result.ordered_fragments:
                anchor = fragment.metadata.get("anchor_id")
                if anchor is None:
                    raise ValueError(f"selected fragment is not anchored: {qid}/{fragment.id}")
                selected_fragments.append(
                    {
                        "anchor_id": int(anchor),
                        "fragment_id": str(fragment.id),
                        "source_id": str(fragment.source_id),
                        "text": str(fragment.text),
                        "retrieval_queries": list(fragment.metadata.get("retrieval_queries", ())),
                    }
                )
            base_row["pace_selector"] = {
                "selected_fragments": selected_fragments,
                "n_selected": len(selected_fragments),
                "selector_tokens": result.budget["used_tokens"],
                "selection_profile": "reme_plus_query_frame_native_anchor_coverage_v1",
                "facet_candidates": {
                    key: list(value) for key, value in result.context.facet_candidates.items()
                },
                "unmatched_facets": list(result.uncovered_facets),
                "pipeline_fingerprint": result.fingerprint,
                "pipeline_status": result.status,
                "budget": dict(result.budget),
                "trace_summary": [
                    {
                        key: value
                        for key, value in step.items()
                        if key in {"stage", "backend", "hits", "fragment_count", "covered_facets", "uncovered_facets"}
                    }
                    for step in result.trace
                ],
            }
            rows.append(base_row)

    payload = {
        "artifact": "reme-plus-query-frame-pipeline-paired-comparison-input",
        "status": "validated_offline_gold_blind_context_transform",
        "experiment": "reme-plus-differential-query-frame-budgeted-evidence-v1",
        "selection_gold_isolation": selection_gold_isolation,
        "external_requests": 0,
        "selector": {
            "architecture": "ReMe owns native retrieval; ReMe+ expands differential retrieval queries, fragments long hits, reserves native anchor coverage, and budget-packs one top fragment per query/source",
            "answer_facets_are_separate_from_search_facets": True,
            "native_budget_fraction": config.native_budget_fraction,
            "native_fragment_tokens": config.native_fragment_tokens,
            "supplemental_sources_per_query": config.supplemental_sources_per_query,
        },
        "materials": {
            "dataset_sha256": _sha(dataset_path),
            "base_comparison_sha256": _sha(base_path),
            "reme_results_sha256": _sha(reme_path),
            "anchor_manifest_sha256": _sha(anchors_path),
        },
        "question_count": len(rows),
        "records": rows,
    }
    if out_path is not None:
        target = Path(out_path)
        if target.exists():
            raise FileExistsError(f"refusing to overwrite: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    payload = build(out_path=args.out)
    print(
        json.dumps(
            {
                "question_count": payload["question_count"],
                "external_requests": payload["external_requests"],
                "status": payload["status"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

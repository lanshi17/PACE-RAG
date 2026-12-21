"""Replay the current ReMe+ runtime against the frozen ReMe candidate set.

Only question text and frozen ReMe hits enter the pipeline. Dataset gold fields
are intentionally ignored. The report checks native-set preservation, expected
facet-RRF order, and deterministic fingerprint stability without a ReMe service
or model request.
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

from reme_pace_adapter import (
    ReMePlusPipeline,
    ReMePlusPipelineConfig,
    ReMeSearchResponse,
)

REPO = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_COMPARISON = REPO / "tmp/pace-reme-plus-comparison-20261116-current.json"
DEFAULT_REME = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/reme-results.json"
DEFAULT_ANCHORS = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/anchors.json"
DEFAULT_OUT = REPO / "tmp/reme-plus-current-runtime-replay-20261116-current-v2.json"


class FrozenBackend:
    def __init__(self, hits: list[dict[str, Any]]) -> None:
        self.hits = tuple(hits)

    def search(self, *, query: str, limit: int, **kwargs: Any) -> ReMeSearchResponse:
        return ReMeSearchResponse(query=str(query), hits=self.hits[: int(limit)])


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _anchor_id(hit: dict[str, Any]) -> int:
    return int(str(hit.get("path", "")).rsplit("/", 1)[-1].split(".", 1)[0])


def replay(
    *,
    dataset_path: Path = DEFAULT_DATASET,
    comparison_path: Path = DEFAULT_COMPARISON,
    reme_path: Path = DEFAULT_REME,
    anchors_path: Path = DEFAULT_ANCHORS,
    out_path: Path | None = None,
) -> dict[str, Any]:
    dataset_rows = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    dataset = {str(row["question_id"]): row for row in dataset_rows}
    comparison = json.loads(Path(comparison_path).read_text(encoding="utf-8"))
    reme = json.loads(Path(reme_path).read_text(encoding="utf-8"))
    anchors = json.loads(Path(anchors_path).read_text(encoding="utf-8"))
    manifest = {int(row["anchor_id"]): row for row in anchors}
    comparison_rows = {str(row["question_id"]): row for row in comparison["records"]}
    reme_rows = {str(row["question_id"]): row for row in reme["rows"]}
    if set(comparison_rows) != set(reme_rows) or not set(reme_rows).issubset(dataset):
        raise ValueError("frozen replay materials have different question IDs")

    config = ReMePlusPipelineConfig(
        search_limit=64,
        max_candidates=64,
        context_budget=8192,
        facet_search=False,
        read_repair_on_parts=False,
        graph_repair_on_uncovered=False,
        native_fragmentation=False,
    )
    rows: list[dict[str, Any]] = []
    native_preservation_failures: list[str] = []
    order_mismatches: list[str] = []
    fingerprint_mismatches: list[str] = []
    for qid in [str(row["question_id"]) for row in comparison["records"]]:
        comparison_row = comparison_rows[qid]
        selected_ids = [
            int(value)
            for value in comparison_row["systems"]["ReMe_expanded_ordered_pack"]["selected_anchor_ids"]
        ]
        by_anchor: dict[int, list[dict[str, Any]]] = {}
        for hit in reme_rows[qid].get("results", []):
            by_anchor.setdefault(_anchor_id(hit), []).append(hit)
        hits: list[dict[str, Any]] = []
        for anchor_id in selected_ids:
            if anchor_id not in manifest or not by_anchor.get(anchor_id):
                raise ValueError(f"frozen ReMe hit missing for {qid}/{anchor_id}")
            hits.append(by_anchor[anchor_id].pop(0))
        backend = FrozenBackend(hits)
        pipeline = ReMePlusPipeline(backend, source_manifest=manifest, config=config)
        first = pipeline.run(str(dataset[qid]["question"]))
        second = pipeline.run(str(dataset[qid]["question"]))
        expected_order = [
            (int(item["anchor_id"]), str(item["source_id"]), str(item["text"]).strip())
            for item in comparison_row["pace_selector"]["selected_fragments"]
        ]
        actual_order = [
            (
                int(item.metadata.get("anchor_id")) if item.metadata.get("anchor_id") is not None else _anchor_id({"path": item.metadata.get("path", "")}),
                str(item.source_id),
                str(item.text).strip(),
            )
            for item in first.ordered_fragments
        ]
        native_ids = {item.id for item in first.native_fragments}
        selected_context_ids = {item.id for item in first.ordered_fragments}
        native_preserved = native_ids.issubset(selected_context_ids)
        order_match = actual_order == expected_order
        fingerprint_stable = first.fingerprint == second.fingerprint
        if not native_preserved:
            native_preservation_failures.append(qid)
        if not order_match:
            order_mismatches.append(qid)
        if not fingerprint_stable:
            fingerprint_mismatches.append(qid)
        rows.append(
            {
                "question_id": qid,
                "native_count": len(first.native_fragments),
                "selected_count": len(first.ordered_fragments),
                "native_preserved": native_preserved,
                "expected_order_matches": order_match,
                "fingerprint_stable": fingerprint_stable,
                "read_repair_count": first.budget.get("read_repair_count", 0),
                "graph_repair_count": first.budget.get("graph_repair_count", 0),
                "supplemental_fragment_count": first.budget.get("supplemental_fragment_count", 0),
                "status": first.status,
            }
        )
    result = {
        "artifact": "reme-plus-current-runtime-replay",
        "status": "passed" if not (native_preservation_failures or order_mismatches or fingerprint_mismatches) else "failed",
        "external_requests": 0,
        "selection_gold_isolation": "only question text, frozen ReMe hits, and source manifest entered the pipeline; gold fields were not read",
        "materials": {
            "dataset_sha256": _sha(dataset_path),
            "comparison_sha256": _sha(comparison_path),
            "reme_results_sha256": _sha(reme_path),
            "anchor_manifest_sha256": _sha(anchors_path),
            "pipeline_source_sha256": _sha(REPO / "reme_pace_adapter/pipeline.py"),
        },
        "question_count": len(rows),
        "native_preservation_failure_count": len(native_preservation_failures),
        "native_preservation_failure_ids": native_preservation_failures,
        "order_mismatch_count": len(order_mismatches),
        "order_mismatch_ids": order_mismatches,
        "fingerprint_mismatch_count": len(fingerprint_mismatches),
        "fingerprint_mismatch_ids": fingerprint_mismatches,
        "mean_native_count": sum(row["native_count"] for row in rows) / len(rows) if rows else None,
        "mean_selected_count": sum(row["selected_count"] for row in rows) / len(rows) if rows else None,
        "rows": rows,
    }
    if out_path is not None:
        out_path = Path(out_path)
        if out_path.exists():
            raise FileExistsError(f"refusing to overwrite: {out_path}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    result = replay(out_path=args.out)
    print(json.dumps({key: result[key] for key in (
        "status", "question_count", "native_preservation_failure_count",
        "order_mismatch_count", "fingerprint_mismatch_count", "external_requests",
    )}, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

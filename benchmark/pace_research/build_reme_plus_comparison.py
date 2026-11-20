"""Build a gold-blind paired-run input: ReMe+ ordering vs native ReMe order."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from prenatal_rag.evidence.reme_plus import fragments_from_reme_hits, rerank_reme_context

REPO = Path(__file__).resolve().parents[2]
DEFAULT_COMPARISON = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v3.json"
DEFAULT_REME = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/reme-results.json"
DEFAULT_ANCHORS = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/anchors.json"
DEFAULT_OUT = REPO / "tmp/pace-reme-plus-comparison-20261116-v1.json"


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(*, comparison_path: Path = DEFAULT_COMPARISON, reme_path: Path = DEFAULT_REME,
          anchor_manifest_path: Path = DEFAULT_ANCHORS, out_path: Path | None = None) -> dict[str, Any]:
    comparison_path, reme_path, anchor_manifest_path = map(Path, (comparison_path, reme_path, anchor_manifest_path))
    comparison = json.loads(comparison_path.read_text(encoding="utf-8"))
    reme = json.loads(reme_path.read_text(encoding="utf-8"))
    manifest_rows = json.loads(anchor_manifest_path.read_text(encoding="utf-8"))
    if comparison.get("materials", {}).get("dataset_sha256") != reme.get("materials", {}).get("dataset_sha256"):
        raise ValueError("frozen comparison and ReMe results use different datasets")
    source_manifest = {int(row["anchor_id"]): row for row in manifest_rows}
    comparison_rows = {str(row["question_id"]): row for row in comparison.get("records", [])}
    reme_rows = {str(row["question_id"]): row for row in reme.get("rows", [])}
    if not comparison_rows or set(comparison_rows) != set(reme_rows):
        raise ValueError("frozen comparison and ReMe result question IDs differ")

    records = []
    changed = []
    for qid in [str(row["question_id"]) for row in comparison["records"]]:
        comp = copy.deepcopy(comparison_rows[qid])
        selected_anchor_ids = [int(value) for value in comp["systems"]["ReMe_expanded_ordered_pack"]["selected_anchor_ids"]]
        hits_by_anchor: dict[int, list[dict[str, Any]]] = {}
        for hit in reme_rows[qid].get("results", []):
            hit_fragments = fragments_from_reme_hits([hit], source_manifest)
            anchor_id = int(hit_fragments[0].metadata["anchor_id"])
            hits_by_anchor.setdefault(anchor_id, []).append(hit)
        selected_hits = []
        for anchor_id in selected_anchor_ids:
            hits = hits_by_anchor.get(anchor_id, [])
            if not hits:
                raise ValueError(f"selected ReMe anchor has no matching search result: {qid}/{anchor_id}")
            selected_hits.append(hits.pop(0))
        baseline_fragments = fragments_from_reme_hits(selected_hits, source_manifest)
        reme_context = rerank_reme_context(str(reme_rows[qid].get("query", "")), baseline_fragments)
        selected = []
        for item in reme_context.ordered_fragments:
            selected.append({
                "anchor_id": int(item.metadata["anchor_id"]),
                "fragment_id": item.id,
                "source_id": item.source_id,
                "text": item.text,
            })
        before = {item.id: (item.source_id, item.text) for item in baseline_fragments}
        after = {item["fragment_id"]: (item["source_id"], item["text"]) for item in selected}
        if before != after:
            raise ValueError(f"ReMe+ changed the frozen ReMe fragment set or text: {qid}")
        baseline_order = [item.id for item in baseline_fragments]
        reme_plus_order = [item["fragment_id"] for item in selected]
        if baseline_order != reme_plus_order:
            changed.append(qid)
        comp["pace_selector"] = {
            "selected_fragments": selected,
            "n_selected": len(selected),
            "selector_tokens": None,
            "selection_profile": "ReMe_plus_facet_RRF_reorder_preserve_all_ReMe_selected_fragments",
            "facet_candidates": {key: list(value) for key, value in reme_context.facet_candidates.items()},
            "unmatched_facets": list(reme_context.unmatched_facets),
        }
        records.append(comp)

    payload = {
        "artifact": "reme-plus-vs-reme-paired-comparison-input",
        "status": "validated_offline_gold_blind_context_transform",
        "experiment": "reme-plus-facet-rrf-order-preserving-reme-selected-set-v1",
        "selection_gold_isolation": "ordering uses only ReMe query text, selected ReMe result fragments and source IDs; no gold fields are read",
        "external_requests": 0,
        "selector": {
            "architecture": "ReMe selected context preserved exactly; only evidence ordering and facet-candidate metadata are added",
            "ordering": "question facet BM25 rankings fused with RRF",
            "selected_set_preserved": True,
        },
        "materials": {
            "dataset_sha256": comparison["materials"]["dataset_sha256"],
            "base_comparison_sha256": _sha(comparison_path),
            "reme_results_sha256": _sha(reme_path),
            "anchor_manifest_sha256": _sha(anchor_manifest_path),
        },
        "question_count": len(records),
        "changed_order_question_count": len(changed),
        "changed_order_question_ids": changed,
        "records": records,
    }
    if out_path is not None:
        out_path = Path(out_path)
        if out_path.exists():
            raise FileExistsError(f"refusing to overwrite: {out_path}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", type=Path, default=DEFAULT_COMPARISON)
    parser.add_argument("--reme", type=Path, default=DEFAULT_REME)
    parser.add_argument("--anchors", type=Path, default=DEFAULT_ANCHORS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    result = build(comparison_path=args.comparison, reme_path=args.reme,
                   anchor_manifest_path=args.anchors, out_path=args.out)
    print(json.dumps({key: result[key] for key in ("question_count", "changed_order_question_count", "external_requests")}, ensure_ascii=False))

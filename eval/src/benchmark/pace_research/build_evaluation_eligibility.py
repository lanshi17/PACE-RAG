"""Build an offline eligibility manifest for fair PACE/ReMe evaluation."""
from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[4]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_ANCHORS = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/anchors.json"
DEFAULT_SOURCE_CHECK = REPO / "eval/src/benchmark/results/pace_research/data/pace-data03-20261109-v1/china-source-check.json"
DEFAULT_OUT = REPO / "tmp/pace-evaluation-eligibility-20261115.json"
COMPARISON_MARKERS = re.compile(r"比较|差异|different|difference|versus|\bvs\.?\b|stricter|thresholds?", re.I)


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(*, dataset_path: Path = DEFAULT_DATASET, anchor_manifest_path: Path = DEFAULT_ANCHORS, source_check_path: Path = DEFAULT_SOURCE_CHECK) -> dict[str, Any]:
    dataset_path, anchor_manifest_path, source_check_path = map(Path, (dataset_path, anchor_manifest_path, source_check_path))
    rows = json.loads(dataset_path.read_text(encoding="utf-8"))
    inventory = {str(row["source_id"]) for row in json.loads(anchor_manifest_path.read_text(encoding="utf-8"))}
    source_check = json.loads(source_check_path.read_text(encoding="utf-8"))
    unknown_sources = {
        str(source_check["china_screening"]["source_id"]): source_check["china_screening"]["status"]
    }
    eligibility = []
    for row in rows:
        sources = sorted({str(item["guide"]) for item in row.get("gold_sources", []) if isinstance(item, dict) and item.get("guide")})
        missing = sorted(set(sources) - inventory)
        reasons = []
        if missing:
            reasons.append("gold_source_absent_from_frozen_inventory")
        if any(source in unknown_sources for source in missing):
            reasons.append("gold_source_identity_or_primary_text_unverified")
        comparison_like = bool(COMPARISON_MARKERS.search(str(row.get("question", ""))))
        if comparison_like and len(sources) >= 2 and missing:
            reasons.append("comparison_has_missing_gold_source_side")
        eligibility.append({
            "question_id": str(row["question_id"]),
            "difficulty": row.get("difficulty"),
            "question_type": row.get("question_type"),
            "gold_source_ids": sources,
            "missing_gold_source_ids": missing,
            "comparison_like": comparison_like,
            "eligible_for_clean_paired_quality_comparison": not reasons,
            "exclusion_reasons": reasons,
        })
    excluded = [row for row in eligibility if not row["eligible_for_clean_paired_quality_comparison"]]
    return {
        "artifact": "pace-evaluation-eligibility-manifest",
        "status": "completed_offline_provenance_gate",
        "external_requests": 0,
        "dataset_question_count": len(rows),
        "eligible_question_count": len(rows) - len(excluded),
        "excluded_question_count": len(excluded),
        "excluded_question_ids": [row["question_id"] for row in excluded],
        "exclusion_reason_counts": {
            reason: sum(reason in row["exclusion_reasons"] for row in excluded)
            for reason in sorted({reason for row in excluded for reason in row["exclusion_reasons"]})
        },
        "source_inventory_count": len(inventory),
        "source_artifacts": {
            "dataset": {"path": str(dataset_path.relative_to(REPO)), "sha256": sha256(dataset_path)},
            "anchor_manifest": {"path": str(anchor_manifest_path.relative_to(REPO)), "sha256": sha256(anchor_manifest_path)},
            "source_check": {"path": str(source_check_path.relative_to(REPO)), "sha256": sha256(source_check_path)},
        },
        "rows": eligibility,
        "limitations": [
            "Eligibility only checks source inventory/provenance; it does not establish evidence entailment or answer quality.",
            "Excluded questions may become eligible after their primary sources are independently verified and added to the frozen corpus.",
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"output exists; refusing to overwrite: {args.out}")
    payload = build()
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: payload[key] for key in ("dataset_question_count", "eligible_question_count", "excluded_question_count", "excluded_question_ids")}, ensure_ascii=False))

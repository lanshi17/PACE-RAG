"""Offline audit of gold source IDs absent from the frozen evidence inventory."""
from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[3]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import hashlib
import json
import re
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_ANCHORS = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/anchors.json"
DEFAULT_OUT = REPO / "tmp/pace-dataset-source-inventory-audit-20261115.json"
COMPARISON_MARKERS = re.compile(r"比较|差异|different|difference|versus|\bvs\.?\b|stricter|thresholds?", re.I)


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def audit(*, dataset_path: Path = DEFAULT_DATASET, anchor_manifest_path: Path = DEFAULT_ANCHORS) -> dict[str, Any]:
    dataset_path, anchor_manifest_path = Path(dataset_path), Path(anchor_manifest_path)
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    manifest = json.loads(anchor_manifest_path.read_text(encoding="utf-8"))
    inventory = sorted({str(row["source_id"]) for row in manifest})
    missing: list[dict[str, Any]] = []
    comparison_missing: list[dict[str, Any]] = []
    for row in dataset:
        gold_sources = sorted({
            str(item["guide"])
            for item in row.get("gold_sources", [])
            if isinstance(item, dict) and item.get("guide")
        })
        missing_ids = sorted(set(gold_sources) - set(inventory))
        if missing_ids:
            missing.append({"question_id": str(row["question_id"]), "gold_source_ids": gold_sources, "missing_source_ids": missing_ids, "question": row["question"]})
        if COMPARISON_MARKERS.search(str(row.get("question", ""))) and len(gold_sources) >= 2 and missing_ids:
            comparison_missing.append({"question_id": str(row["question_id"]), "gold_source_ids": gold_sources, "missing_source_ids": missing_ids, "question": row["question"]})
    return {
        "artifact": "pace-dataset-source-inventory-audit",
        "status": "completed_offline_source_inventory_only",
        "external_requests": 0,
        "dataset_question_count": len(dataset),
        "frozen_inventory_source_count": len(inventory),
        "gold_source_missing_question_count": len(missing),
        "gold_source_missing_rows": missing,
        "comparison_questions_with_missing_gold_sources": comparison_missing,
        "source_artifacts": {
            "dataset": {"path": str(dataset_path.relative_to(REPO)), "sha256": sha256(dataset_path)},
            "anchor_manifest": {"path": str(anchor_manifest_path.relative_to(REPO)), "sha256": sha256(anchor_manifest_path)},
        },
        "limitations": [
            "A missing source ID indicates corpus coverage failure, not a claim about the source's actual contents.",
            "This audit does not alter gold, retrieval, or generation inputs.",
        ],
    }


if __name__ == "__main__":
    payload = audit()
    DEFAULT_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: payload[key] for key in ("dataset_question_count", "frozen_inventory_source_count", "gold_source_missing_question_count", "comparison_questions_with_missing_gold_sources")}, ensure_ascii=False))

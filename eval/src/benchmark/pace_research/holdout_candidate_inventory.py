"""Inventory local question files without promoting any to a holdout."""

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
import unicodedata
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
CANDIDATES = (
    dataset_path("prenatal-qa-condition-pairs30", root=REPO),
    dataset_path("prenatal-qa-l4-safety6", root=REPO),
    REPO / "eval/src/benchmark/qa/dataset/preclinical_challenge_draft.json",
    dataset_path("prenatal-qa-dev50", root=REPO),
    dataset_path("prenatal-qa-unified62-seed42", root=REPO),
)
HISTORICAL = dataset_path("prenatal-qa-unified62-seed42", root=REPO)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _norm(value: Any) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def _rows(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload if isinstance(payload, list) else payload.get("questions", [])
    return [row for row in rows if isinstance(row, dict)]


def build_inventory(*, root: Path = REPO) -> dict[str, Any]:
    root = Path(root).resolve()
    historical = _rows(HISTORICAL)
    historical_ids = {str(row.get("question_id")) for row in historical}
    historical_texts = {_norm(row.get("question")) for row in historical}
    records: list[dict[str, Any]] = []
    for path in CANDIDATES:
        rows = _rows(path)
        ids = {str(row.get("question_id")) for row in rows if row.get("question_id")}
        texts = {_norm(row.get("question")) for row in rows if row.get("question")}
        splits = sorted({row.get("split") for row in rows})
        variant_groups = sorted({str(row.get("variant_group")) for row in rows if row.get("variant_group")})
        errors: list[str] = []
        if len(rows) < 50:
            errors.append("sample_size_below_minimum")
        if any(row.get("split") != "independent_holdout" for row in rows):
            errors.append("split_not_independent")
        if ids & historical_ids:
            errors.append("question_ids_reused")
        if texts & historical_texts:
            errors.append("question_texts_reused")
        if variant_groups:
            errors.append("variant_groups_present")
        records.append({
            "path": path.relative_to(root).as_posix(),
            "sha256": _sha(path),
            "question_count": len(rows),
            "splits": splits,
            "variant_group_count": len(variant_groups),
            "errors": sorted(set(errors)),
            "candidate_ready": not errors,
        })
    return {
        "artifact": "pace-holdout-candidate-inventory-v1",
        "status": "completed_local_offline_inventory",
        "external_requests": 0,
        "minimum_sample_size": 50,
        "historical_dataset": {"path": HISTORICAL.relative_to(root).as_posix(), "sha256": _sha(HISTORICAL)},
        "candidates": records,
        "independent_candidate_available": any(record["candidate_ready"] for record in records),
        "decision": "No local candidate is eligible for independent holdout registration.",
        "limitations": [
            "This inventory checks identity and structure only; it does not validate clinical semantics or safety.",
            "Variant pairs and public drafts remain development material even when their IDs do not overlap historical IDs.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = args.out.resolve()
    if output.exists():
        raise FileExistsError(output)
    result = build_inventory()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"artifact": result["artifact"], "status": result["status"], "independent_candidate_available": result["independent_candidate_available"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

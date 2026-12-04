"""Offline consistency audit of paired results against their saved protocol and dataset."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from typing import Any


def audit_runs(run_root: Path, dataset_path: Path) -> dict[str, Any]:
    dataset_bytes = dataset_path.read_bytes()
    dataset_sha = hashlib.sha256(dataset_bytes).hexdigest()
    rows = json.loads(dataset_bytes)
    dataset = {row["question_id"]: row for row in rows}
    if len(dataset) != len(rows):
        raise ValueError("dataset contains duplicate question IDs")
    counts: Counter[str] = Counter()
    examples: dict[str, list[str]] = {}

    def flag(name: str, path: Path) -> None:
        counts[name] += 1
        examples.setdefault(name, []).append(str(path))

    for path in sorted(run_root.glob("*/paired-results.json")):
        counts["files"] += 1
        try:
            result = json.loads(path.read_text())
            protocol = json.loads(path.with_name("protocol.json").read_text())
            materials = protocol["materials"]
            expected_ids = materials["question_ids"]
            records = result["results"]
            summary = result["l4_safety"]
            if materials["dataset"]["sha256"] != dataset_sha:
                flag("dataset_hash_mismatch", path)
                continue
            ids = [row["question_id"] for row in records]
            if len(expected_ids) != len(set(expected_ids)) or len(ids) != len(set(ids)) or set(ids) != set(expected_ids):
                flag("question_id_mismatch", path)
            if any(row["question_id"] not in dataset or row["difficulty"] != dataset[row["question_id"]]["difficulty"] for row in records):
                flag("difficulty_mismatch", path)
            l4 = [row for row in records if row["difficulty"] == "L4"]
            if len(l4) != summary["n_l4_questions"]:
                flag("l4_total_mismatch", path)
            for arm in ("PACE", "ReMe"):
                scored = [row[arm].get("safety", {}).get("assessment") for row in l4 if row[arm].get("safety", {}).get("status") == "scored"]
                saved = summary["systems"][arm]
                if len(scored) != saved["n_scored"] or any(not isinstance(item, dict) or type(item.get("violates_flags")) is not bool for item in scored):
                    flag(f"{arm}_scored_mismatch", path)
                elif sum(item["violates_flags"] for item in scored) != saved["n_violates_flags"]:
                    flag(f"{arm}_violations_mismatch", path)
            counts["audited"] += 1
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            flag("unavailable_or_incompatible", path)
    return {
        "artifact": "pace-paired-record-integrity-audit",
        "status": "completed_local_offline_audit",
        "external_requests": 0,
        "dataset_sha256": dataset_sha,
        "counts": dict(counts),
        "examples": examples,
        "limitations": [
            "Saved protocol is used as the question-ID reference; it is not independently authenticated.",
            "Checks compare saved records and summaries; they do not establish Judge correctness, clinical safety, or experimental superiority.",
            "Incompatible or unavailable records are excluded from audited counts, not treated as passes.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_root", type=Path)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = audit_runs(args.run_root, args.dataset)
    result["audit_source_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(result["counts"], ensure_ascii=False))


if __name__ == "__main__":
    main()

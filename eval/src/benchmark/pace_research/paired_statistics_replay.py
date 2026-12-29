"""Replay completed full-pair statistics from saved records without network calls."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from benchmark.pace_research.paired_framework_run import summarize_paired_answers
from benchmark.pace_research.reme_plus_promotion_gate import evaluate_paired_results


def replay(root: Path, expected_questions: int = 50) -> dict[str, Any]:
    runs: list[dict[str, Any]] = []
    skipped = 0
    incompatible: list[str] = []
    for path in sorted(root.glob("*/paired-results.json")):
        try:
            raw = path.read_bytes()
            result = json.loads(raw)
            metrics = result["paired_metrics"]
            if result["status"] != "completed" or metrics["n_questions_scored_paired"] != expected_questions:
                skipped += 1
                continue
            records = result["results"]
            ids = [row["question_id"] for row in records]
            if len(ids) != expected_questions or len(set(ids)) != expected_questions:
                raise ValueError("expected unique question IDs")
            recomputed = summarize_paired_answers(records)
            if recomputed["n_questions_scored_paired"] != expected_questions:
                raise ValueError("expected complete paired scores")
            differences = [
                f"{field}.{key}"
                for field, row in recomputed["metrics"].items()
                for key, value in row.items()
                if metrics["metrics"].get(field, {}).get(key) != value
            ]
            gate = evaluate_paired_results(result, expected_questions=expected_questions)
            composite = recomputed["metrics"]["four_axis_mean"]
            runs.append({
                "path": str(path),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "differences": differences,
                "composite_mean_difference": composite["mean_paired_difference_pace_minus_reme"],
                "composite_ci": composite["paired_bootstrap_95_percent_ci"],
                "promotion_status": gate["status"],
                "promotion_reasons": gate["reasons"],
            })
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            incompatible.append(str(path))
    return {
        "artifact": "pace-paired-statistics-replay",
        "status": "completed_local_offline_audit",
        "external_requests": 0,
        "expected_questions": expected_questions,
        "replayed": len(runs),
        "skipped_noncompleted_or_partial": skipped,
        "incompatible": incompatible,
        "runs": runs,
        "limitations": [
            "Replay uses the current runner implementation; agreement does not independently validate the statistical algorithm.",
            "Saved Judge scores and protocol identity are not independently verified; results do not establish clinical safety or superiority.",
            "Only completed runs whose saved summary reports the expected paired count are selected.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = replay(args.root)
    result["source_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    result["dependency_sha256"] = {
        name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        for name in ("paired_framework_run.py", "reme_plus_promotion_gate.py")
    }
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({key: result[key] for key in ("replayed", "skipped_noncompleted_or_partial", "incompatible")}))


if __name__ == "__main__":
    main()

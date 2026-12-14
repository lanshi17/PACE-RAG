"""Score submitted human reviews of the existing blinded E6 faithfulness packet."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean

from benchmark.medical.runner.harness import RESULTS, load_results
from benchmark.medical.stats import mean_ci, paired_bootstrap

OUT = RESULTS / "e6"
_MIN_REVIEWS = 2


def score_human_reviews(ratings_path: Path) -> dict:
    """Read JSONL rows with audit_id, reviewer_id, and integer faithfulness (0–3)."""
    audit_rows = load_results(OUT / "e6_audit.jsonl")
    audit_ids = set()
    for row in audit_rows:
        audit_id = row.pop("audit_id")
        payload = json.dumps(row, sort_keys=True, ensure_ascii=False).encode()
        if audit_id in audit_ids or sha256(payload).hexdigest() != audit_id:
            raise ValueError(f"Duplicate or modified blinded audit input: {audit_id}")
        audit_ids.add(audit_id)

    ratings: dict[str, dict[str, int]] = defaultdict(dict)
    for row in load_results(ratings_path):
        audit_id, reviewer, grade = row["audit_id"], row["reviewer_id"], row["faithfulness"]
        if audit_id not in audit_ids:
            raise ValueError(f"Unknown blinded audit ID: {audit_id}")
        if not isinstance(reviewer, str) or not reviewer.strip() or type(grade) is not int or not 0 <= grade <= 3:
            raise ValueError("Expected a reviewer ID and a faithfulness rating of 0, 1, 2, or 3")
        reviewer = reviewer.strip()
        if reviewer in ratings[audit_id]:
            raise ValueError(f"Duplicate reviewer rating for audit ID: {audit_id}")
        ratings[audit_id][reviewer] = grade
    if not ratings:
        raise ValueError("No submitted human ratings")
    per_input = {audit_id: mean(values.values()) / 3 for audit_id, values in ratings.items()
                 if len(values) >= _MIN_REVIEWS}

    # The historical judge output supplies only the attempt-to-audit mapping.
    # Its model scores are deliberately never read.
    attempts = load_results(OUT / "e6_raw.jsonl")
    by_system = defaultdict(lambda: defaultdict(list))
    seen = set()
    used = set()
    for row in attempts:
        audit_id = row["audit_id"]
        system, dataset, qid, k, repeat = (row[key] for key in ("system", "dataset", "qid", "k", "repeat"))
        key = system, dataset, qid, k, repeat
        if key in seen or audit_id not in audit_ids:
            raise ValueError("Invalid E6 attempt-to-audit mapping")
        seen.add(key)
        used.add(audit_id)
        by_system[system][dataset, qid].append(audit_id)
    if used != audit_ids:
        raise ValueError("The E6 attempt log and blinded packet have different input coverage")

    systems = {}
    complete = {}
    for system, groups in sorted(by_system.items()):
        questions = {key: mean(per_input[audit_id] for audit_id in ids)
                     for key, ids in sorted(groups.items()) if all(audit_id in per_input for audit_id in ids)}
        complete[system] = questions
        systems[system] = {
            "n_selected_questions": len(groups), "n_reviewed_questions": len(questions),
            "n_selected_attempts": sum(map(len, groups.values())),
            "n_reviewed_attempts": sum(audit_id in per_input for ids in groups.values() for audit_id in ids),
            "faithfulness": asdict(mean_ci(list(questions.values()))) if questions else None,
        }
    ours = complete.get("ours", {})
    paired = {}
    for system, questions in complete.items():
        if system != "ours" and (common := sorted(questions.keys() & ours.keys())):
            paired[system] = paired_bootstrap([ours[key] for key in common], [questions[key] for key in common])
    summary = {
        "eval": "e6_human_faithfulness", "status": "complete" if per_input.keys() == audit_ids else "partial",
        "n_audit_inputs": len(audit_ids), "n_inputs_with_any_rating": len(ratings),
        "n_inputs_with_min_reviews": len(per_input), "min_distinct_reviewer_ids": _MIN_REVIEWS,
        "n_submitted_ratings": sum(map(len, ratings.values())), "n_selected_attempts": len(attempts),
        "ratings_file_sha256": sha256(ratings_path.read_bytes()).hexdigest(),
        "population": "answered-only historical E6 audit sample; faithfulness only",
        "bootstrap_unit": "question", "systems": systems, "paired_ours_minus_baseline": paired,
    }
    path = OUT / "e6_human_faithfulness_summary.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ratings", type=Path, required=True, help="JSONL with audit_id, reviewer_id, faithfulness (0–3)")
    args = parser.parse_args()
    data = score_human_reviews(args.ratings)
    print(f"{data['status']}: {data['n_inputs_with_min_reviews']}/{data['n_audit_inputs']} inputs have two reviews")

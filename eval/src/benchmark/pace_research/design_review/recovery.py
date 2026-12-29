"""Read-only comparison of the two original R2 exports with both conversion versions."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmark.pace_research.aggregate_expert_review import aggregate
from benchmark.pace_research.design_review.audit import R2, digest, read, require
from benchmark.qa.label_studio_review import build_r2_tasks, export_r2_package

RECOVERED = R2 / "expert_review_v2"
FIELDS = {
    "must_have": ("clinical_fields", "必需陈述"),
    "forbidden_claims": ("clinical_fields", "禁止断言"),
    "condition_change": ("conditional_fields", "应变项"),
    "invariant_control": ("conditional_fields", "应保持项"),
}
REPORTS = ("validation_report", "family_status_table", "gold_draft", "disagreement_log", "worktime_summary")


def check_package(raw_file: Path, side: str, project: int, tmp: Path) -> dict:
    blank = R2 / f"review_package_{side}.json"
    legacy = R2 / f"review_package_{side}_annotated.json"
    current = RECOVERED / legacy.name
    provenance = R2 / f"review_package_{side}_provenance.json"
    raw = read(raw_file)
    expected = {t["data"]["draft_question_id"]: t["data"] for t in build_r2_tasks(blank)}
    require(
        len(raw) == len(expected)
        and Counter(t["data"]["draft_question_id"] for t in raw) == Counter(expected.keys()),
        "raw task roster differs from the assigned project",
    )
    export_r2_package(raw_file, blank, tmp / legacy.name, tmp / provenance.name)
    for ref in (current, provenance):
        require(digest(tmp / ref.name) == digest(ref), f"conversion does not reproduce {ref.name}")

    # Independent check against every raw list element. Reproduce legacy truncation separately.
    original = read(legacy)
    recovered = read(current)
    projected = deepcopy(recovered)
    by_id = {r["draft_question_id"]: r for r in projected["rows"]}
    counts = {name: Counter() for _, name in FIELDS.values()}
    for task in raw:
        qid = task["data"]["draft_question_id"]
        require(
            task["data"] == expected[qid] and task["project"] == project, "incorrect project or altered task"
        )
        (annotation,) = [a for a in task["annotations"] if not a.get("was_cancelled")]
        require(annotation["project"] == project and annotation["task"] == task["id"], "annotation drift")
        items = annotation["result"]
        values = {item["from_name"]: item["value"] for item in items}
        require(len(values) == len(items), "duplicate input field")
        row = by_id[qid]
        for key, (category, label) in FIELDS.items():
            entries = values[key]["text"]
            lines = [x.strip() for t in entries for x in t.splitlines() if x.strip()]
            require(row[category][label] == lines, "raw entry order or value lost")
            old = [x.strip() for x in entries[0].splitlines() if x.strip()]
            row[category][label] = old
            counts[label].update(
                legacy=len(old),
                recovered=len(lines),
                restored=len(lines) - len(old),
                explicit_none=lines.count("无"),
                affected_questions=int(lines != old),
            )
    require(projected == original, "other differences beyond first-entry truncation")
    return {
        "project": project,
        "raw_sha256": digest(raw_file),
        "blank_sha256": digest(blank),
        "legacy_sha256": digest(legacy),
        "recovered_sha256": digest(current),
        "provenance_sha256": digest(provenance),
        "matched_task_data_and_provenance": len(raw),
        "legacy_exactly_reproduced_by_first_entry": True,
        "affected_questions": sum(a != b for a, b in zip(original["rows"], recovered["rows"], strict=True)),
        "lists": counts,
    }


def verify(raw_a: Path, raw_b: Path) -> dict:
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        reports = {"A": check_package(raw_a, "A", 37, tmp), "B": check_package(raw_b, "B", 39, tmp)}
        with redirect_stdout(StringIO()):
            summary = aggregate(
                tmp / "review_package_A_annotated.json", tmp / "review_package_B_annotated.json", tmp, R2
            )
        for name in REPORTS:
            first, second = (read(p / f"{name}.json") for p in (tmp, RECOVERED))
            for item in (first, second):
                item.pop("generated_at")
            require(first == second, "aggregate report drift: " + name)
    all_counts = sum((Counter(vals) for rpt in reports.values() for vals in rpt["lists"].values()), Counter())
    return {
        "scope": "development_export_recovery_only",
        "packages": reports,
        "totals_including_explicit_none": {
            k: all_counts[k] for k in ("legacy", "recovered", "restored", "explicit_none")
        },
        "reproduced_reports_ignoring_timestamp": list(REPORTS),
        "summary": summary,
        "clinical_decisions_added": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-a", type=Path, required=True)
    parser.add_argument("--raw-b", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.raw_a, args.raw_b), ensure_ascii=False, indent=2, sort_keys=True))

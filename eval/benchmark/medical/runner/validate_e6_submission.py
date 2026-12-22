"""Validate submitted E6 reviewer files without fabricating missing labels."""

import argparse
from collections import Counter
import json
from pathlib import Path

from benchmark.medical.runner.human_e6_decisions import OUT, _id


def validate_lines(path: Path) -> dict:
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append({**json.loads(line), "_line": number})
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{number}: invalid JSON") from exc
    return {"rows": rows, "json_errors": 0}


def validate_submission(answerability: Path | None, citations: Path | None) -> dict:
    json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    inputs = {
        "answerability": list(OUT.glob("answerability.jsonl")),
        "answers": list(OUT.glob("answers.jsonl")),
    }
    if not all(inputs.values()):
        raise ValueError("Prepared review packet inputs are missing")
    expected = {}
    for task in ("answerability", "answers"):
        expected[task] = {}
        for line in (OUT / f"{task}.jsonl").read_text(encoding="utf-8").splitlines():
            item = json.loads(line)
            audit_id = item.pop("audit_id")
            if audit_id in expected[task] or _id(item) != audit_id:
                raise ValueError(f"Modified or duplicate audit input: {audit_id}")
            expected[task][audit_id] = item
    result: dict[str, object] = {"answerability": {}, "citations": {}}
    if answerability is not None:
        seen = Counter()
        errors = []
        for row in validate_lines(answerability)["rows"]:
            audit_id = row.get("audit_id")
            reviewer = row.get("reviewer_id")
            value = row.get("answerable")
            if audit_id not in expected["answerability"] or not isinstance(reviewer, str) or not reviewer.strip() or type(value) is not bool:
                errors.append(row["_line"])
            else:
                seen[audit_id, reviewer.strip()] += 1
        result["answerability"] = {"valid_ratings": sum(seen.values()), "duplicate_reviewers": sum(n > 1 for n in seen.values()),
                                   "invalid_rows": errors, "covered_distinct_inputs": len({x[0] for x in seen})}
    if citations is not None:
        seen = Counter()
        errors = []
        for row in validate_lines(citations)["rows"]:
            audit_id = row.get("audit_id")
            reviewer = row.get("reviewer_id")
            supports = row.get("supports")
            item = expected["answers"].get(audit_id)
            if item is None or not isinstance(reviewer, str) or not reviewer.strip() or not isinstance(supports, list) or not all(type(x) is bool for x in supports):
                errors.append(row["_line"])
                continue
            expected_length = len(item["citation_occurrences"])
            labels = {snippet["label"].casefold() for snippet in item["evidence"]}
            invalid_support = len(supports) == expected_length and any(
                value and cite["label"].strip("[] ").casefold() not in labels
                for value, cite in zip(supports, item["citation_occurrences"], strict=True)
            )
            if len(supports) != expected_length or invalid_support:
                errors.append(row["_line"])
            else:
                seen[audit_id, reviewer.strip()] += 1
        result["citations"] = {"valid_ratings": sum(seen.values()), "duplicate_reviewers": sum(n > 1 for n in seen.values()),
                               "invalid_rows": errors, "covered_distinct_inputs": len({x[0] for x in seen})}
    result["minimum_reviewers_for_scoring"] = 2
    result["human_labels_created"] = False
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answerability", type=Path)
    parser.add_argument("--citations", type=Path)
    args = parser.parse_args()
    if args.answerability is None and args.citations is None:
        parser.error("Supply at least one reviewer JSONL file")
    print(json.dumps(validate_submission(args.answerability, args.citations), indent=2))


if __name__ == "__main__":
    main()

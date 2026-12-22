"""Audit explicit citation positions in the matched historical MIRAGE panel."""

from collections import Counter, defaultdict
from dataclasses import asdict
import json
from statistics import mean

from benchmark.medical.data_ops.datasets import load_mirage
from benchmark.medical.evals.e6_reliability import _CITATION, _completed_output
from benchmark.medical.runner.harness import RESULTS
from benchmark.medical.runner.human_e6_decisions import REPEATS, SYSTEMS
from benchmark.medical.stats import mean_ci, paired_bootstrap

_SOURCE = "e1/e1_raw.jsonl"


def _positions(row: dict) -> tuple[int, int]:
    # Match the prompt's one-based, unpadded labels without converting untrusted digits.
    labels = {f"[E{i}]" for i in range(1, len(row["context_ids"]) + 1)}
    markers = 0
    in_range = 0
    for match in _CITATION.finditer(row["answer_text"]):
        markers += 1
        in_range += match.group().upper() in labels
    return markers, in_range


def audit() -> dict:
    questions = {(name, rec.qid) for name, records in load_mirage().items() for rec in records}
    groups = defaultdict(dict)
    expected = {(name, repeat) for name in SYSTEMS for repeat in REPEATS}
    dataset_totals = Counter(dataset for dataset, _ in questions)
    with (RESULTS / _SOURCE).open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            question = row["dataset"], row["qid"]
            attempt = row["system"], row["repeat"]
            if row["k"] != 5 or question not in questions or attempt not in expected or not _completed_output(row):
                continue
            if attempt in groups[question]:
                raise ValueError(f"Duplicate completed citation audit attempt: {question}/{attempt}")
            groups[question][attempt] = row

    matched = sorted(question for question, attempts in groups.items() if attempts.keys() == expected)
    if not matched:
        raise ValueError("No matched top-5 MIRAGE questions")
    matched_totals = Counter(dataset for dataset, _ in matched)
    counts = {name: Counter() for name in SYSTEMS}
    scores = {name: [] for name in SYSTEMS}
    for question in matched:
        attempts = groups[question]
        for name in SYSTEMS:
            qualified = []
            for repeat in REPEATS:
                row = attempts[name, repeat]
                markers, in_range = _positions(row)
                tally = counts[name]
                answered = not row["abstained"]
                tally["abstained_attempts"] += not answered
                tally["abstained_attempts_with_markers"] += not answered and markers > 0
                tally["answered_attempts"] += answered
                tally["answered_attempts_with_markers"] += answered and markers > 0
                tally["answered_attempts_with_out_of_range_markers"] += answered and markers > in_range
                tally["answered_marker_occurrences"] += markers if answered else 0
                tally["answered_in_range_marker_occurrences"] += in_range if answered else 0
                qualified.append(float(answered and markers > 0 and markers == in_range))
            scores[name].append(mean(qualified))

    return {
        "source": _SOURCE,
        "protocol": "Historical local-MedCPT generation; top-5 MIRAGE; three completed repeats per system and question",
        "markers": "Case-insensitive [E<digits>] occurrences; an in-range marker names an unpadded one-based position in the ordered logged context IDs.",
        "limitation": "Positions in logs, not verified prompt reconstruction or semantic citation support. Failures are excluded by matching, and abstentions do not qualify as cited answers.",
        "datasets": {name: {"total_questions": dataset_totals[name], "matched_questions": matched_totals[name]}
                     for name in sorted(dataset_totals)},
        "systems": {name: {**counts[name], "all_markers_in_range_answer_yield": asdict(mean_ci(scores[name]))}
                    for name in SYSTEMS},
        "paired_ours_minus_baseline_answer_yield": {
            name: paired_bootstrap(scores["ours"], scores[name]) for name in SYSTEMS if name != "ours"
        },
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))

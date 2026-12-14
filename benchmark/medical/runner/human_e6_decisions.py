"""Prepare and score two blinded E6 review packets; never generate reviewer labels."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_mirage
from benchmark.medical.evals.e6_reliability import _CITATION, _completed_output, _question_with_options
from benchmark.medical.runner.harness import RESULTS, load_results, save_results
from benchmark.medical.stats import mean_ci, paired_bootstrap

OUT = RESULTS / "e6" / "paired_review"
SYSTEMS = ("bm25", "dense", "medcpt", "hybrid", "medrag", "imedrag", "lightrag", "hipporag2", "bgrag", "ours")
REPEATS = range(3)
PER_STRATUM = 3


def _id(payload: dict) -> str:
    return sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def prepare() -> dict:
    """Select matched top-5 MIRAGE questions from the completed historical logs."""
    questions = {(dataset, r.qid): r for dataset, records in load_mirage().items() for r in records}
    groups = defaultdict(lambda: defaultdict(dict))
    with (RESULTS / "e1" / "e1_raw.jsonl").open(encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            key = row["dataset"], row["qid"]
            system, repeat = row["system"], row["repeat"]
            if (row["k"] != 5 or key not in questions or system not in SYSTEMS
                    or repeat not in REPEATS or not _completed_output(row)):
                continue
            if repeat in groups[key][system]:
                raise ValueError(f"Duplicate audit attempt: {key}/{system}/{repeat}")
            groups[key][system][repeat] = row
    strata = defaultdict(list)
    expected_repeats = set(REPEATS)
    for key, systems in groups.items():
        if all(systems.get(name, {}).keys() == expected_repeats for name in SYSTEMS):
            stratum = "any_ours_abstention" if any(row["abstained"] for row in systems["ours"].values()) else "ours_answered_all"
            strata[key[0], stratum].append(key)
    if not strata:
        raise ValueError("No matched complete MIRAGE questions for human review")

    evidence_by_id = {chunk.chunk_id: chunk.text for chunk in build_base_corpus()}
    blinded = {"answerability": {}, "answers": {}}
    attempts = []
    sampling = {}
    for (dataset, stratum), eligible in sorted(strata.items()):
        selected = sorted(eligible, key=lambda key: _id({"seed": 0, "question": key}))[:PER_STRATUM]
        sampling[f"{dataset}|{stratum}"] = {"eligible": len(eligible), "selected": len(selected)}
        for key in selected:
            question = _question_with_options(questions[key])
            for name in SYSTEMS:
                for repeat in REPEATS:
                    row = groups[key][name][repeat]
                    evidence = [{"label": f"E{i}", "text": evidence_by_id[chunk_id]}
                                for i, chunk_id in enumerate(row["context_ids"], 1)]
                    context = {"question": question, "evidence": evidence}
                    context_id = _id(context)
                    blinded["answerability"][context_id] = context
                    answer_id = None
                    if not row["abstained"]:
                        answer = row["answer_text"]
                        citations = [{"label": match.group(), "offset": match.start()} for match in _CITATION.finditer(answer)]
                        payload = {**context, "answer": answer, "citation_occurrences": citations}
                        answer_id = _id(payload)
                        blinded["answers"][answer_id] = payload
                    attempts.append({"dataset": dataset, "qid": key[1], "system": name, "repeat": repeat,
                                     "abstained": row["abstained"], "answerability_id": context_id, "answer_id": answer_id})
    for task, items in blinded.items():
        save_results([{"audit_id": key, **item} for key, item in sorted(items.items())], OUT / f"{task}.jsonl")
    save_results(attempts, OUT / "attempt_map.jsonl")
    summary = {"status": "awaiting_human_annotations", "scope": "top-5 MIRAGE; matched questions; all three repeats",
               "evidence_scope": "reconstructed full chunks in logged order, not the original packed prompts",
               "sampling": sampling, "n_questions": sum(row["selected"] for row in sampling.values()),
               "n_attempts": len(attempts), "n_abstained_attempts": sum(row["abstained"] for row in attempts),
               "items": {name: len(items) for name, items in blinded.items()}}
    (OUT / "manifest.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def _reviews(task: str, path: Path) -> tuple[dict, dict]:
    items = {}
    for row in load_results(OUT / f"{task}.jsonl"):
        audit_id = row.pop("audit_id")
        if _id(row) != audit_id or audit_id in items:
            raise ValueError(f"Modified or duplicate audit input: {audit_id}")
        items[audit_id] = row
    ratings = defaultdict(dict)
    for row in load_results(path):
        audit_id, reviewer = row["audit_id"], row["reviewer_id"]
        if audit_id not in items or not isinstance(reviewer, str) or not reviewer.strip():
            raise ValueError(f"Unknown audit ID or missing reviewer ID: {audit_id}")
        reviewer = reviewer.strip()
        if reviewer in ratings[audit_id]:
            raise ValueError(f"Duplicate rating for {audit_id}")
        if task == "answerability":
            values = [row["answerable"]]
        else:
            values = row["supports"]
            item = items[audit_id]
            occurrences = item["citation_occurrences"]
            if not isinstance(values, list) or len(values) != len(occurrences):
                raise ValueError(f"Expected one support judgment per citation occurrence: {audit_id}")
            labels = {snippet["label"].casefold() for snippet in item["evidence"]}
            if any(value is True and cite["label"].strip("[] ").casefold() not in labels
                   for value, cite in zip(values, occurrences, strict=True)):
                raise ValueError(f"A citation to a missing passage cannot support a claim: {audit_id}")
        if any(type(value) is not bool for value in values):
            raise ValueError(f"Review judgments must be booleans: {audit_id}")
        ratings[audit_id][reviewer] = values
    resolved = {}
    for audit_id, reviews in ratings.items():
        if len(reviews) < 2:
            continue
        votes = [mean(column) for column in zip(*reviews.values(), strict=True)]
        if all(vote != .5 for vote in votes):
            resolved[audit_id] = [vote > .5 for vote in votes]
    return items, resolved


def score(answerability: Path, citations: Path) -> dict:
    """Score two-or-more-reviewer consensus, leaving disagreements and missing labels out."""
    contexts, judgments = _reviews("answerability", answerability)
    answers, support = _reviews("answers", citations)
    if not judgments and not any(support.values()):
        raise ValueError("No resolved human judgments for answerability or citation support")
    groups = defaultdict(lambda: defaultdict(list))
    attempts = load_results(OUT / "attempt_map.jsonl")
    seen = set()
    for row in attempts:
        context_id, answer_id = row["answerability_id"], row["answer_id"]
        if context_id not in contexts or (answer_id is None) != row["abstained"] or (answer_id is not None and answer_id not in answers):
            raise ValueError("Invalid blinded attempt map")
        key = row["system"], (row["dataset"], row["qid"])
        attempt = (*key, row["repeat"])
        if attempt in seen:
            raise ValueError(f"Duplicate blinded attempt: {attempt}")
        seen.add(attempt)
        if answer_id is not None and any(answers[answer_id][field] != contexts[context_id][field]
                                         for field in ("question", "evidence")):
            raise ValueError("Blinded answer and answerability evidence do not match")
        a = judgments.get(context_id)
        groups["abstention_accuracy"][key].append(None if a is None else row["abstained"] == (not a[0]))
        if answer_id is not None:
            cited = answers[answer_id]["citation_occurrences"]
            values = support.get(answer_id)
            groups["semantic_citation_accuracy"][key].append(0.0 if not cited else (mean(values) if values else None))
    systems = {name: {} for name in sorted({r["system"] for r in attempts})}
    paired = {}
    for metric, rows in groups.items():
        scored = defaultdict(dict)
        expected = Counter()
        for (name, question), values in rows.items():
            expected[name] += 1
            if all(x is not None for x in values):
                scored[name][question] = mean(x for x in values if x is not None)
        for name, output in systems.items():
            values = scored[name]
            output[metric] = {"n_eligible_questions": expected[name], "n_reviewed_questions": len(values),
                              "estimate": asdict(mean_ci(list(values.values()))) if values else None}
            ours = scored["ours"]
            common = sorted(ours.keys() & values.keys())
            if name != "ours" and common:
                paired.setdefault(name, {})[metric] = paired_bootstrap([ours[q] for q in common], [values[q] for q in common])
    result = {"eval": "e6_human_decisions", "scope": "reviewed questions from the matched historical top-5 MIRAGE audit",
              "resolved_answerability_items": len(judgments), "total_answerability_items": len(contexts),
              "resolved_citation_items": sum(bool(values) for values in support.values()),
              "total_cited_answer_items": sum(bool(row["citation_occurrences"]) for row in answers.values()),
              "total_answer_items": len(answers),
              "citation_policy": "uncited answered attempts score zero; abstentions excluded",
              "partial_labels_policy": "a question is scored for a system only when all eligible repeats have a value",
              "systems": systems, "paired_ours_minus_baseline": paired}
    (OUT / "scores.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="task", required=True)
    commands.add_parser("prepare")
    review = commands.add_parser("score")
    review.add_argument("--answerability", type=Path, required=True)
    review.add_argument("--citations", type=Path, required=True)
    args = parser.parse_args()
    result = prepare() if args.task == "prepare" else score(args.answerability, args.citations)
    print(json.dumps(result, indent=2))

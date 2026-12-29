"""Disjoint follow-up to citation_trial. Offline only, additions only."""

import argparse
import json
import random
import time
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmark.medical.runner import citation_trial as trial

OUT = trial.RESULTS / "citation_simplification"
WORK = trial.CACHE_ROOT / "citation_simplification"
PLAN = json.loads((OUT / "plan.json").read_text())


def stem(q):
    return " ".join(q.question.casefold().split())


def sample():
    seen = {stem(q) for q in trial.sample().values()}
    rng = random.Random(PLAN["seed"])
    result = {}
    pools = {**trial.load_mirage(), "medhopqa": trial.load_medhopqa()}
    for name, pool in sorted(pools.items()):
        ordered = sorted(pool, key=lambda q: q.qid)
        count = 0
        for q in rng.sample(ordered, len(ordered)):
            if stem(q) in seen:
                continue
            result[name, q.qid] = q
            seen.add(stem(q))
            count += 1
            if count == PLAN["per_dataset"]:
                break
        if count != PLAN["per_dataset"]:
            raise ValueError("Incomplete stratum")
    if len({q.qid for q in result.values()}) != len(result):
        raise ValueError("Duplicate qid")
    return result


def prepare():
    questions = sample()
    cases = trial.bind_cases(questions)
    trial.save(
        OUT / "sample.json",
        dict(
            plan=trial.digest(PLAN),
            ids=list(questions),
            cases_sha256=trial.digest(cases),
            source=trial.checksum(trial.RAW),
        ),
    )
    trial.save(WORK / "cases.json", cases)
    trial.retrieve_books(cases)


def load_cases():
    cases = json.loads((WORK / "cases.json").read_text())
    meta = json.loads((OUT / "sample.json").read_text())
    if meta["plan"] != trial.digest(PLAN) or meta["cases_sha256"] != trial.digest(
        cases
    ):
        raise ValueError("Sample drift")
    return cases


def infer():
    cases = load_cases()
    spans = {
        qid: [s for s in items if s["eligible"]]
        for qid, items in trial.candidates(cases).items()
    }
    trial.score_candidates(cases, spans, WORK, OUT)


def timing():
    """Measure the local scoring stage alone, with no cached logits."""
    cases = load_cases()
    spans = json.loads((WORK / "spans.json").read_text())
    first = {k: [trial.select(v, "rules")] if v else [] for k, v in spans.items()}
    samples = {"verify_first": [], "hybrid": []}
    for arm in ("warmup", "verify_first", "hybrid", "hybrid", "verify_first"):
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            data = first if arm == "verify_first" else spans
            if arm == "warmup":
                data = dict([(k, v) for k, v in spans.items() if v][:4])
            start = time.perf_counter()
            trial.score_candidates(cases, data, work, work)
            elapsed = time.perf_counter() - start
            if arm != "warmup":
                samples[arm].append(elapsed)
    trial.save(
        OUT / "timings.json",
        dict(
            seconds=samples,
            scope=(
                "Local CPU, 8 threads, batch 8. Two fresh logits runs each in ABBA order after warm-up. "
                "Includes model/tokenizer loading, checksum and cache writes. Excludes retrieval, extraction and generation."
            ),
        ),
    )


def verify_first(spans, score_span):
    """No inference without eligible evidence. No second attempt after rejection."""
    winner = trial.select(spans, "rules")
    return winner if winner and score_span(winner) >= 0 else None


def choose(spans):
    return {
        "rules": trial.select(spans, "rules"),
        "verify_first": verify_first(spans, lambda span: span["gap"]),
        "hybrid": trial.select(spans, "hybrid"),
    }


def packet():
    cases = load_cases()
    spans = json.loads((WORK / "spans.json").read_text())
    info = json.loads((OUT / "inference.json").read_text())
    if info["cases_sha256"] != trial.digest(cases) or info[
        "rows_sha256"
    ] != trial.digest(spans):
        raise ValueError("Prediction drift")
    texts = {p.chunk_id: p.text for p in trial.qa_corpus(textbooks=True)}
    blind = {}
    records = []
    for c in cases:
        items = spans[c["qid"]] if c["native"] == "ExamChoice" else []
        refs = {}
        for arm, s in choose(items).items():
            if s is None:
                continue
            if texts[s["cid"]][s["start"] : s["end"]] != s["quote"]:
                raise ValueError("Citation drift")
            content = [c["question"], c["proposed"], [s["quote"]]]
            key = trial.digest(content)
            blind[key] = content
            refs[arm] = dict(key=key, cid=s["cid"], start=s["start"], end=s["end"])
        records.append(
            dict(
                qid=c["qid"],
                dataset=c["dataset"],
                native=c["native"],
                eligible=len(items),
                refs=refs,
            )
        )
    trial.save(WORK / "blind.json", dict(sorted(blind.items())))
    trial.save(OUT / "bindings.json", records)
    print(len(blind), "distinct additions")


def summarize(records, correct, reviews):
    needed = {ref["key"] for r in records for ref in r["refs"].values()}
    if set(reviews) != needed or set(reviews.values()) - {
        "support",
        "partial",
        "irrelevant",
        "contradict",
    }:
        raise ValueError("Review mismatch")
    if len(correct) != len(records) or set(correct) != {r["qid"] for r in records}:
        raise ValueError("Answer mismatch")
    arms, success, failures = {}, {}, {}
    for arm in PLAN["arms"]:
        labels = [
            reviews[r["refs"][arm]["key"]] if arm in r["refs"] else "" for r in records
        ]
        success[arm] = [
            int(correct[r["qid"]] and label == "support")
            for r, label in zip(records, labels, strict=True)
        ]
        failures[arm] = [int(label not in ("", "support")) for label in labels]
        count = sum(bool(label) for label in labels)
        pairs = {
            "rules": 0,
            "verify_first": sum(bool(r["eligible"]) for r in records),
            "hybrid": sum(r["eligible"] for r in records),
        }
        arms[arm] = dict(
            model_pairs=pairs[arm],
            added=count,
            supported_correct=sum(success[arm]),
            unsupported=sum(failures[arm]),
            labels=dict(Counter(label for label in labels if label)),
        )
    strata = [r["dataset"] for r in records]
    contrasts = {
        name: {
            arm: trial.paired(
                [
                    a - b
                    for a, b in zip(metric["verify_first"], metric[arm], strict=True)
                ],
                strata,
            )
            for arm in ("rules", "hybrid")
        }
        for name, metric in (("supported_correct", success), ("unsupported", failures))
    }
    return dict(
        n=len(records),
        native=dict(Counter(r["native"] for r in records)),
        arms=arms,
        verify_first_minus=contrasts,
    )


def score():
    questions = sample()
    cases = load_cases()
    records = json.loads((OUT / "bindings.json").read_text())
    manifest = json.loads((OUT / "sample.json").read_text())
    if manifest["source"] != trial.checksum(trial.RAW) or manifest["ids"] != [
        list(k) for k in questions
    ]:
        raise ValueError("Source or sample mismatch")
    correct = {}
    for (k, q), c, r in zip(questions.items(), cases, records, strict=True):
        if k != (c["dataset"], c["qid"]) or k != (r["dataset"], r["qid"]):
            raise ValueError("Unpaired case")
        correct[q.qid] = c["choice"] == q.answer
    reviews = json.loads((OUT / "reviews.json").read_text())
    summary = summarize(records, correct, reviews)
    trial.save(OUT / "correct.json", correct)
    trial.save(OUT / "summary.json", summary)


if __name__ == "__main__":
    stages = {
        "prepare": prepare,
        "infer": infer,
        "packet": packet,
        "score": score,
        "timing": timing,
    }
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=stages)
    stages[parser.parse_args().stage]()

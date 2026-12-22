"""Score controlled E7 cells from exact historical Full completions, offline."""

from collections import defaultdict
from dataclasses import asdict
from functools import lru_cache
from hashlib import sha256
import json
from math import ceil

import numpy as np

from benchmark.medical.evals import e4_update as e4, e5_conflict as e5
from benchmark.medical.infra import CACHE_ROOT, COMPLETION_MODEL, TOP_KS
from benchmark.medical.retrievers.base import INDEX_DIR, CorpusIndex, _medcpt_query_encoder
from benchmark.medical.runner.harness import RESULTS
from benchmark.medical.stats import mean_ci, paired_bootstrap
from benchmark.medical.stats.controlled import bootstrap_ci95, conflict_f1_bootstrap, paired_conflict_f1, question_scores
from benchmark.medical.systems.base import RAGSystem
from benchmark.medical.systems.ours import build_ablations

_SOURCES = {"e4": "e4/generation/items.jsonl", "e5": "e5/generation/e5_raw.jsonl"}
_FULL = "ours_full"


class _CacheMiss(Exception):
    pass


class _Replay(RAGSystem):
    def __init__(self, system: RAGSystem, kind: str, key_prefix: tuple):
        super().__init__(system.index)
        self.system = system
        self.kind = kind
        self.key_prefix = key_prefix
        self.used_completion = False

    def answer_question(self, record, k, generate):
        del generate  # The historical cache is the only completion source.

        def from_cache(messages):
            key = json.dumps((*self.key_prefix, messages), ensure_ascii=False)
            digest = sha256(key.encode()).hexdigest()
            path = CACHE_ROOT / self.kind / digest[:2] / f"{digest}.json"
            try:
                text = json.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError as exc:
                raise _CacheMiss from exc
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"Invalid historical completion for {self.kind}/{record.qid}")
            self.used_completion = True
            return text

        # Neither the default evaluator generator nor an API fallback is used.
        return self.system.answer_question(record, k, from_cache)


def _source(task: str) -> list[dict]:
    with (RESULTS / _SOURCES[task]).open(encoding="utf-8") as stream:
        rows = [row for row in map(json.loads, stream) if row["system"] == "ours"]
    if len(rows) != 270:
        raise ValueError(f"Expected all 270 historical Full attempts in {task}")
    return rows


def _cell(rows, sources, metrics, *, conflict: bool, positives_only: bool = False) -> tuple[dict, dict]:
    actual = set()
    estimates: dict = {}
    counts = defaultdict(int)
    for row, origin in rows:
        counts[origin] += 1
        actual.add((row["qid"], row["repeat"]))
    expected = {(row["qid"], row["repeat"]) for row in sources}
    assert actual <= expected and len(expected) == len(sources) and len(actual) == len(rows)
    data = {"scheduled_attempts": len(sources), "exact_prompt_hits": counts["cache"],
            "pre_generation_abstentions": counts["gate"], "cache_misses": len(expected - actual), "metrics": {}}
    if actual == expected:
        rows = [row for row, _ in rows]
        scored = [row for row in rows if row["is_conflict"]] if positives_only else rows
        for metric in metrics:
            estimates[metric] = values = question_scores(scored, metric)
            data["metrics"][metric] = asdict(mean_ci(list(values.values())))
        if conflict:
            f1 = conflict_f1_bootstrap(rows)
            assert f1 is not None
            estimates["conflict_detection_f1"] = f1
            data["metrics"]["conflict_detection_f1"] = {"mean": f1[0], "ci95": bootstrap_ci95(f1[1])}
    return data, estimates


def _contrast(full, variant, n) -> dict:
    result = {}
    for metric, baseline in variant.items():
        ours = full[metric]
        if metric == "conflict_detection_f1":
            result[metric] = paired_conflict_f1(ours, baseline, n)
        else:
            assert ours.keys() == baseline.keys()
            result[metric] = paired_bootstrap(list(ours.values()), [baseline[qid] for qid in ours])
    return result


def replay() -> dict:
    encoder = _medcpt_query_encoder()
    if encoder is None:
        raise RuntimeError("Replay requires the local MedCPT query encoder")
    encode = lru_cache(maxsize=None)(encoder)
    cells = {}
    paired = {}

    def evaluate(task, condition, chunks, tag, questions, source, score, metrics, *, conflict=False):
        index = CorpusIndex(chunks, cache_tag=tag)
        vectors = np.load(INDEX_DIR / f"emb-{tag}.npy", allow_pickle=False)
        if vectors.shape != (len(chunks), 768):
            raise ValueError(f"Replay requires the historical local MedCPT corpus index: {tag}")
        index._emb = vectors
        index.embed_query = encode
        for k in TOP_KS:
            scheduled = [row for row in source if row["k"] == k]
            assert scheduled and {row["repeat"] for row in scheduled} == {0, 1, 2}
            estimates = {}
            for name, system in build_ablations(index).items():
                rows = []
                for original in scheduled:
                    question = questions[original["qid"]]
                    try:
                        row, origin = score(system, question, original)
                    except _CacheMiss:
                        if name == _FULL:
                            raise
                        continue
                    row.pop("query_latency_seconds", None)
                    if name == _FULL and any(original[field] != value for field, value in json.loads(json.dumps(row)).items()):
                        raise ValueError(f"Historical Full output differs on {task}/{condition}/{original['qid']}/k{k}")
                    rows.append((row, origin))
                key = f"{task}|{condition}|k{k}|{name}"
                cells[key], estimates[name] = _cell(rows, scheduled, metrics, conflict=conflict, positives_only=task == "e5")
                if name != _FULL and estimates[name]:
                    paired[key] = _contrast(estimates[_FULL], estimates[name], len({r['qid'] for r in scheduled}))

    e4_corpus = e4.build_dynamic_corpus()
    e4_questions = {q["qid"]: q for q in e4.build_update_questions()}
    snapshots = defaultdict(list)
    for row in _source("e4"):
        snapshots[row["event_type"], row["ratio"]].append(row)
    for (kind, ratio), original_rows in snapshots.items():
        events = [event for event in e4_corpus["events"] if event["event_type"] == kind]
        chunks = e4.apply_events(e4_corpus["base_chunks"], events, ceil(len(events) * ratio))
        tag = e4._cache_tag("ours", chunks)
        questions = {}
        for row in original_rows:
            questions[row["qid"]] = {**e4_questions[row["qid"].removesuffix("-control")], **{
                key: row[key] for key in ("qid", "gold_after", "is_conflict", "snapshot_timestamp", "event_timestamp") if key in row
            }}

        def score4(system, question, original):
            k, repeat = original["k"], original["repeat"]
            wrapped = _Replay(system, "e4_gen", (COMPLETION_MODEL, (tag, ratio), question["qid"], k, repeat))
            row = e4._evaluate_question(wrapped, question, k=k, repeat=repeat, cache_scope=(tag, ratio))
            return row, "cache" if wrapped.used_completion else "gate"

        evaluate("e4", f"{kind}/{ratio}", chunks, tag, questions, original_rows, score4,
                 e4._METRICS[kind], conflict=kind == "conflict")

    e5_corpus = e5.build_conflict_corpus()
    fingerprint = sha256()
    for chunk in e5_corpus["chunks"]:
        fingerprint.update(chunk.chunk_id.encode())
        fingerprint.update(chunk.text.encode())
    snapshot = f"e5-gen-{fingerprint.hexdigest()}"

    def score5(system, question, original):
        k, repeat = original["k"], original["repeat"]
        wrapped = _Replay(system, "e5_gen", (COMPLETION_MODEL, snapshot, "ours", question["qid"], k, repeat))
        row = e5._answer("ours", wrapped, question, k=k, repeat=repeat, snapshot=snapshot)
        row["resolution_accuracy"] = row["resolution_correct"]
        row["version_accuracy"] = row["version_score"]
        return row, "cache" if wrapped.used_completion else "gate"

    # Retain the E5 historical field names for the Full equality check.
    e5_rows = _source("e5")
    for row in e5_rows:
        row["resolution_accuracy"] = row["resolution_correct"]
        row["version_accuracy"] = row["version_score"]
    evaluate("e5", "all", e5_corpus["chunks"], snapshot, {q["qid"]: q for q in e5_corpus["questions"]},
             e5_rows, score5, ("resolution_accuracy", "version_accuracy"), conflict=True)
    return {
        "sources": _SOURCES, "embedding": "historical local MedCPT", "generator": COMPLETION_MODEL,
        "scope": "Exact Full prompt and same question, snapshot, cutoff and repeat, or pre-generation gate. No new completions.",
        "limitations": "No scores for incomplete cells; replay is not independent generation or the shared embedding protocol.",
        "cells": cells, "paired_full_minus_ablation": paired,
    }


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))

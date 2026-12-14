"""E7 retrieval-only ablations on the controlled E4 and E5 snapshots."""

from collections import defaultdict
from dataclasses import asdict
from functools import lru_cache
import json
from math import ceil

from benchmark.medical.evals.e4_update import (
    _EVENT_TYPES, _snapshot_tag, apply_events, build_dynamic_corpus, build_update_questions,
)
from benchmark.medical.evals.e5_conflict import build_conflict_corpus
from benchmark.medical.infra import TOP_KS
from benchmark.medical.retrievers.base import CorpusIndex, _medcpt_query_encoder
from benchmark.medical.runner.harness import RESULTS, save_results
from benchmark.medical.stats import mean_ci, paired_bootstrap
from benchmark.medical.stats.controlled import bootstrap_ci95, conflict_f1_bootstrap, paired_conflict_f1, question_scores
from benchmark.medical.systems.ours import build_ablations

OUT = RESULTS / "e7" / "controlled_retrieval"
RATIOS = (0.01, 0.05, 0.10)


def _index(chunks, tag: str, encode_query) -> CorpusIndex:
    index = CorpusIndex(chunks, cache_tag=tag)
    if index.embeddings().shape != (len(chunks), 768):
        raise RuntimeError(f"Expected local MedCPT corpus embeddings for {tag}")
    index.embed_query = encode_query
    return index


def _score(question: dict, hits, task: str) -> dict:
    left_doc = question.get("relevant_old_doc")
    right_doc = question.get("relevant_new_doc")
    row = {"qid": question["qid"], "chunk_ids": [hit.chunk_id for hit in hits]}
    if task == "insert":
        row["new_knowledge_recall"] = any(hit.doc_id == right_doc and not hit.retracted for hit in hits)
    elif task == "update":
        live = [hit.version for hit in hits if hit.doc_id == right_doc and not hit.retracted]
        row["version_accuracy"] = bool(live and live[0] == 2)
        row["old_version_in_context"] = 1 in live
    elif task == "retract":
        row["stale_context_rate"] = any(hit.doc_id == left_doc for hit in hits)
    else:
        edges = {hit.chunk_id: set(partners) for hit in hits if (partners := getattr(hit, "conflict_partners", ()))}
        positive = question["is_conflict"]
        if task == "conflict":
            left = {hit.chunk_id for hit in hits if hit.doc_id == left_doc}
            right = {hit.chunk_id for hit in hits if hit.doc_id == right_doc}
        else:
            pair = question["conflict_pair"]
            left, right = ({pair[0]}, {pair[1]}) if pair else (set(), set())
            versions = [hit.version for hit in hits if hit.chunk_id in pair]
            if positive:
                row["version_accuracy"] = versions.count(2) / len(versions) if versions else 0.0
                row["both_pair_members_rate"] = len(versions) == 2
        row["is_conflict"] = positive
        row["conflict_signal"] = (any((uid in left and right & partners) or (uid in right and left & partners)
                                      for uid, partners in edges.items()) if positive else bool(edges))
    return row


_METRICS = {
    "insert": ("new_knowledge_recall",),
    "update": ("version_accuracy", "old_version_in_context"),
    "retract": ("stale_context_rate",),
    "conflict": (),
    "e5": ("version_accuracy", "both_pair_members_rate"),
}


def _summarize(rows: list[dict]) -> tuple[dict, dict]:
    groups = defaultdict(list)
    for row in rows:
        groups[row["task"], row["ratio"], row["k"], row["variant"]].append(row)
    cells = {}
    scores = {}
    f1_scores = {}
    for (task, ratio, k, variant), items in sorted(groups.items()):
        n = len(items)
        assert len({row["qid"] for row in items}) == n
        key = (task, ratio, k, variant)
        cell = {"task": task, "ratio": ratio, "k": k, "variant": variant, "n_questions": n,
                "n_controls": sum(row.get("is_conflict") is False for row in items),
                "generation_metrics": None}
        scores[key] = {metric: question_scores(items, metric) for metric in _METRICS[task]}
        cell["metrics"] = {metric: asdict(mean_ci(list(values.values()))) for metric, values in scores[key].items()}
        if task in ("conflict", "e5"):
            f1 = conflict_f1_bootstrap(items)
            assert f1 is not None
            f1_scores[key] = f1
            cell["metrics"]["target_pair_conflict_f1"] = {"mean": f1[0], "ci95": bootstrap_ci95(f1[1]), "n": n}
        cells["|".join(map(str, key))] = cell

    paired = {}
    for (task, ratio, k, variant), metrics in scores.items():
        if variant == "ours_full":
            continue
        key = (task, ratio, k, variant)
        full = (task, ratio, k, "ours_full")
        estimates = {}
        for metric, baseline in metrics.items():
            ours = scores[full][metric]
            assert ours.keys() == baseline.keys()
            estimates[metric] = paired_bootstrap(list(ours.values()), [baseline[qid] for qid in ours])
        if key in f1_scores:
            estimates["target_pair_conflict_f1"] = paired_conflict_f1(
                f1_scores[full], f1_scores[key], len(groups[key]),
            )
        paired["|".join(map(str, key))] = estimates
    return cells, paired


def run_controlled_retrieval_ablation() -> dict:
    encoder = _medcpt_query_encoder()
    if encoder is None:
        raise RuntimeError("The controlled historical ablation requires local MedCPT")
    encode_query = lru_cache(maxsize=None)(encoder)
    rows = []

    def evaluate(task, ratio, snapshot, chunks, questions, tag):
        systems = build_ablations(_index(chunks, tag, encode_query))
        for variant, system in systems.items():
            for k in TOP_KS:
                for question in questions:
                    hits = system.retrieve(question["question"], k)
                    rows.append({"task": task, "ratio": ratio, "snapshot": snapshot, "variant": variant, "k": k,
                                 **_score(question, hits, task)})

    e4 = build_dynamic_corpus()
    by_event = {question["qid"]: question for question in build_update_questions()}
    for task in _EVENT_TYPES:
        events = [event for event in e4["events"] if event["event_type"] == task]
        for ratio in RATIOS:
            count = ceil(len(events) * ratio)
            questions = [{**by_event[event["event_id"]], "is_conflict": task == "conflict"}
                         for event in events[:count]]
            if task == "conflict":
                questions.extend({**by_event[event["event_id"]], "qid": f"{event['event_id']}-control", "is_conflict": False}
                                 for event in events[count:2 * count])
            chunks = apply_events(e4["base_chunks"], events, count)
            evaluate(task, ratio, events[count - 1]["timestamp"], chunks, questions, _snapshot_tag(chunks))
    e5 = build_conflict_corpus()
    evaluate("e5", None, "e5conflict", e5["chunks"], e5["questions"], "e5conflict")
    cells, paired = _summarize(rows)
    summary = {"eval": "e7_controlled_retrieval", "embedding": "local MedCPT", "generator": None,
               "bootstrap_unit": "question (stratified by label for conflict F1)", "e4_ratios": RATIOS,
               "top_ks": TOP_KS, "n_observations": len(rows), "cells": cells, "paired_full_minus_ablation": paired}
    save_results(rows, OUT / "items.jsonl")
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    summary = run_controlled_retrieval_ablation()
    print(f"[e7-controlled] {len(summary['cells'])} cells, {summary['n_observations']} rows", flush=True)

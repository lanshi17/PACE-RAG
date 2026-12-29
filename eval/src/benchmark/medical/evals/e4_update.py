"""E4: controlled knowledge updates in a fictional medical audit protocol.

All recommendations are synthetic benchmark fixtures, not clinical guidance.
Each operation is evaluated on its own chronological branch from the same
base, so a different operation cannot change a question's gold answer.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import date, timedelta
from functools import partial
from hashlib import sha256
from pathlib import Path
from statistics import mean
from time import perf_counter

import numpy as np

from benchmark.medical.data_ops.corpus import Chunk, build_base_corpus, _chunk_text
from benchmark.medical.data_ops.datasets import QARecord
from benchmark.medical.infra import COMPLETION_MODEL, EMBEDDING_MODEL, TOP_KS, cache_get, cache_set, chat_completion
from benchmark.medical.retrievers.base import CorpusIndex
from benchmark.medical.retrievers.shared_api import SharedAPIIndex
from benchmark.medical.runner.harness import RESULTS, GenerationRun, save_results
from benchmark.medical.stats import mean_ci, paired_bootstrap
from benchmark.medical.stats.controlled import bootstrap_ci95, conflict_f1_bootstrap, paired_conflict_f1, question_scores
from benchmark.medical.systems.base import RAGSystem, SystemOutput


_EVENT_TYPES = ("insert", "conflict", "update", "retract")
_METRICS = {
    "insert": ("new_knowledge_recall", "freshness_accuracy"),
    "update": ("update_accuracy", "version_accuracy"),
    "retract": ("stale_knowledge_rate",),
    "conflict": ("resolution_accuracy",),
}
_BASE_DATE = date(2025, 1, 1)
_SOURCE = "Beacon Methods Group (synthetic)"
_COMPETING_SOURCE = "Beacon Independent Review (synthetic)"
_NO_RECOMMENDATION = "No active recommendation is recorded"
_CONFLICT = "The current sources disagree"

# Topic, original requirement, revised requirement, new field, value, distractor.
# The requirements concern fictional chart reviews, not patient management.
_FACTS = (
    ("asthma triage", "14-day chart review", "21-day chart review", "exercise history field", "Trigger category", "Inhaler color"),
    ("atrial fibrillation follow-up", "two chart reviewers", "three chart reviewers", "rhythm record label", "Episode duration", "Clinic room number"),
    ("migraine prevention intake", "four-week chart window", "six-week chart window", "aura checklist field", "Visual symptom category", "Referral route"),
    ("anemia referral", "ferritin results checklist", "reticulocyte results checklist", "sample review tag", "Specimen quality", "Courier identifier"),
    ("chronic kidney disease registry", "three-record audit sample", "five-record audit sample", "filtration trend label", "Stable or changing", "Inpatient or outpatient"),
    ("rheumatoid arthritis intake", "joint count checklist", "morning stiffness checklist", "symptom diagram field", "Joint distribution", "Consult date"),
    ("heart failure discharge", "medication reconciliation checklist", "discharge weight checklist", "education form field", "Teach-back complete", "Appointment booked"),
    ("type 2 diabetes review", "quarterly chart sampling", "monthly chart sampling", "hypoglycemia log field", "Episode setting", "Meter brand"),
    ("sleep apnea referral", "sleep diary checklist", "daytime symptoms checklist", "witness history tag", "Observed pauses", "Bedtime preference"),
    ("eczema follow-up", "skin area diagram", "symptom burden questionnaire", "itch entry grouping", "Time of day", "Visit duration"),
    ("osteoporosis screening review", "single reviewer sign-off", "dual reviewer sign-off", "scan quality field", "Motion artifact", "Referrer specialty"),
    ("glaucoma surveillance", "pressure chart template", "visual field chart template", "eye label convention", "Full laterality words", "Unlabeled order"),
    ("thyroid nodule intake", "ultrasound description checklist", "prior imaging checklist", "image comparison field", "Prior scan available", "Scanner model"),
    ("gout review", "flare location diagram", "flare frequency worksheet", "episode log field", "Symptom-free interval", "Specimen carrier"),
    ("epilepsy follow-up", "seizure diary worksheet", "event witness form", "event entry field", "Recovery description", "Clinician initials"),
    ("celiac disease review", "dietary history checklist", "serology history checklist", "testing record field", "Diet at sampling", "Tube color"),
    ("hearing loss intake", "occupational history form", "hearing change form", "audiogram note field", "Test reliability", "Billing route"),
    ("syncope assessment review", "prodrome checklist", "post-event recovery checklist", "episode record field", "Body position", "Waiting time"),
    ("peripheral neuropathy intake", "motor symptoms worksheet", "sensory symptoms worksheet", "symptom coding field", "Symmetry", "Clinic location"),
    ("chronic cough review", "environmental exposure form", "symptom timing form", "cough record field", "Night-time pattern", "Booking channel"),
    ("venous insufficiency follow-up", "functional status diagram", "edema distribution diagram", "photograph indexing field", "Limb laterality", "Image resolution"),
    ("urinary incontinence referral", "intake diary checklist", "bladder diary checklist", "symptom diary field", "Leak trigger", "Form page count"),
    ("inflammatory bowel disease review", "abdominal pain survey", "bowel symptom survey", "flare summary field", "Reported onset", "Record export date"),
    ("vestibular symptoms intake", "balance questionnaire", "vertigo timing worksheet", "trigger record field", "Head movement", "Registration time"),
    ("chronic hepatitis review", "laboratory history worksheet", "imaging history worksheet", "historical results field", "Missing comparison value", "Printer queue"),
    ("psoriasis follow-up", "skin distribution template", "functional impact template", "hand involvement field", "Daily task limitation", "Photo orientation"),
    ("macular degeneration surveillance", "visual acuity checklist", "retinal imaging checklist", "vision log field", "Distortion reported", "Reading chart font"),
    ("restless legs assessment", "sleep disruption survey", "symptom relief survey", "timing field", "Evening predominance", "Exam room"),
    ("lymphedema follow-up", "swelling distribution diagram", "mobility limitation checklist", "measurement note field", "Anatomical landmark", "Appointment length"),
    ("obstructive lung disease audit", "exacerbation history form", "exposure history form", "spirometry note field", "Maneuver acceptability", "Printer paper size"),
)


def build_dynamic_corpus() -> dict:
    """Return the base chunks and chronologically ordered event dictionaries.

    Updates retain v1 beside v2 in the same document family for version scoring.
    Conflict arrivals are co-effective with the original policy, but discovered
    later; they have a separate document ID so the version filter retains both.
    """
    base_chunks = []
    events = []
    effective = _BASE_DATE.isoformat()
    for number, (topic, old, new, field, value, _) in enumerate(_FACTS, start=1):
        family = f"e4-{number:02d}"
        claim = f"the fictional Beacon audit protocol requirement for {topic}"
        base_chunks.extend(_chunk_text(
            f"{old} is {claim}. Issued {effective} by {_SOURCE}.", family, _SOURCE, 1, effective,
        ))
        day = (_BASE_DATE + timedelta(days=number)).isoformat()
        for offset, kind in enumerate(_EVENT_TYPES):
            timestamp = f"{day}T{9 + offset:02d}:00:00Z"
            event = {
                "event_id": f"{family}-{kind}",
                "event_type": kind,
                "timestamp": timestamp,
                "doc_id": family,
                "chunks": [],
            }
            if kind == "insert":
                event["doc_id"] = f"{family}-insert"
                event["chunks"] = _chunk_text(
                    f"{value} is the required {field} for {topic} in the fictional Beacon audit protocol.",
                    event["doc_id"], _SOURCE, 1, timestamp,
                )
            elif kind == "update":
                event["chunks"] = _chunk_text(
                    f"{new} is {claim}. Issued {timestamp[:10]} by {_SOURCE}.",
                    family, _SOURCE, 2, timestamp,
                )
            elif kind == "conflict":
                event["doc_id"] = f"{family}-conflict"
                event["chunks"] = _chunk_text(
                    f"{old} is not {claim}. Issued {effective} by {_COMPETING_SOURCE}.",
                    event["doc_id"], _COMPETING_SOURCE, 1, effective,
                )
            events.append(event)
    return {"base_chunks": base_chunks, "events": events}


def build_update_questions() -> list[dict]:
    """Return one MCQ per event with distinct pre-event and post-event golds."""
    rng = random.Random(0)
    questions = []
    for number, (topic, old, new, field, value, distractor) in enumerate(_FACTS, start=1):
        family = f"e4-{number:02d}"
        stem = f"What is the current requirement for {topic} in the fictional Beacon audit protocol?"
        cases = (
            ("insert", f"What is the required {field} for {topic} in the fictional Beacon audit protocol?",
             _NO_RECOMMENDATION, value, distractor, None, f"{family}-insert"),
            ("conflict", stem, old, _CONFLICT, new, family, f"{family}-conflict"),
            ("update", stem, old, new, _NO_RECOMMENDATION, family, family),
            ("retract", stem, old, _NO_RECOMMENDATION, new, family, None),
        )
        for kind, question, before, after, wrong, old_doc, new_doc in cases:
            options = [before, after, wrong]
            rng.shuffle(options)
            event_id = f"{family}-{kind}"
            questions.append({
                "qid": event_id,
                "question": question,
                "gold_before": before,
                "gold_after": after,
                "event_type": kind,
                "choices": dict(zip("ABC", options)),
                "relevant_new_doc": new_doc,
                "relevant_old_doc": old_doc,
            })
    return questions


def apply_events(base_chunks: Sequence[Chunk], events: Sequence[dict], upto_index: int) -> list[Chunk]:
    """Materialize the given event prefix without mutating the inputs."""
    if not 0 <= upto_index <= len(events):
        raise ValueError("upto_index must be between zero and the number of events")
    chunks = list(base_chunks)
    for index in range(upto_index):
        event = events[index]
        kind = event["event_type"]
        if kind in ("insert", "update", "conflict"):
            chunks.extend(event["chunks"])
        elif kind == "retract":
            for row, chunk in enumerate(chunks):
                if chunk.doc_id == event["doc_id"] and not chunk.retracted:
                    chunks[row] = replace(chunk, retracted=True, timestamp=event["timestamp"])
        else:
            raise ValueError(f"unknown update event type: {kind}")
    return chunks


def _conflict_detected(out: SystemOutput, old_doc: str, new_doc: str) -> float | None:
    old_ids = {hit.chunk_id for hit in out.contexts if hit.doc_id == old_doc}
    new_ids = {hit.chunk_id for hit in out.contexts if hit.doc_id == new_doc}
    marked = [hit for hit in out.contexts if getattr(hit, "conflict_partners", ())]
    if marked:
        return float(any(
            (hit.chunk_id in old_ids and new_ids.intersection(hit.conflict_partners))
            or (hit.chunk_id in new_ids and old_ids.intersection(hit.conflict_partners))
            for hit in marked
        ))
    for key in ("conflict_detected", "conflict_pairs"):
        if key in out.meta and out.meta[key] is not None:
            return float(bool(out.meta[key] and old_ids and new_ids))
    return None


def _evaluate_question(system: RAGSystem, question: dict, *, k: int, repeat: int, cache_scope: tuple,
                       complete: Callable[[list[dict[str, str]]], str] | None = None) -> dict:
    choices = question["choices"]
    answer = next(key for key, value in choices.items() if value == question["gold_after"])
    record = QARecord(
        qid=question["qid"], question=question["question"], choices=choices,
        answer=answer, answer_text=question["gold_after"], dataset="e4_update",
    )
    query_finished = None

    def generate(messages: list[dict[str, str]]) -> str:
        nonlocal query_finished
        if query_finished is None:
            query_finished = perf_counter()
        cache_key = json.dumps((COMPLETION_MODEL, cache_scope, record.qid, k, repeat, messages), ensure_ascii=False)
        answer_text = cache_get("e4_gen", cache_key)
        if answer_text is None:
            answer_text = complete(messages) if complete is not None else chat_completion(messages, temperature=0.0)
            if not answer_text.strip():
                raise RuntimeError(f"empty completion for {record.qid}")
            cache_set("e4_gen", cache_key, answer_text)
        return answer_text

    started = perf_counter()
    out = system.answer_question(record, k, generate)
    query_elapsed = (query_finished if query_finished is not None else perf_counter()) - started
    prediction = None if out.abstained else choices.get(out.choice.strip().upper())
    old_doc = question["relevant_old_doc"]
    new_doc = question["relevant_new_doc"]
    kind = question["event_type"]
    row = {
        **question,
        "repeat": repeat,
        "prediction": prediction,
        "answer_text": out.answer_text,
        "choice": out.choice,
        "abstained": out.abstained,
        "query_latency_seconds": query_elapsed,
        "contexts": [asdict(hit) for hit in out.contexts],
        "citations": out.citations,
    }
    if kind == "insert":
        row["new_knowledge_recall"] = float(any(
            hit.doc_id == new_doc and not hit.retracted for hit in out.contexts
        ))
        row["freshness_accuracy"] = float(prediction == question["gold_after"])
    elif kind == "update":
        evidence = [hit for hit in out.contexts if hit.doc_id == new_doc and not hit.retracted]
        row["update_accuracy"] = float(prediction == question["gold_after"])
        row["version_accuracy"] = float(bool(evidence) and evidence[0].version == 2)
        row["old_version_in_context"] = any(hit.version == 1 for hit in evidence)
    elif kind == "retract":
        # A retracted supporting passage in context is stale exposure even if the answer abstains.
        row["stale_context"] = any(hit.doc_id == old_doc for hit in out.contexts)
        row["stale_answer"] = prediction == question["gold_before"]
        row["stale_knowledge_rate"] = float(row["stale_context"] or row["stale_answer"])
    else:
        positive = question["is_conflict"]
        row["conflict_signal"] = bool(_conflict_detected(out, old_doc, new_doc)) if positive else (
            any(getattr(hit, "conflict_partners", ()) for hit in out.contexts)
            or bool(out.meta.get("conflict_pairs") or out.meta.get("conflict_detected"))
        )
        row["resolution_accuracy"] = float(prediction == question["gold_after"]) if positive else None
    return row


def _cache_tag(system_name: str, chunks: list[Chunk]) -> str:
    data = (EMBEDDING_MODEL, system_name, [asdict(chunk) for chunk in chunks])
    digest = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return f"e4-gen-{digest}"


def eval_update(
    systems: Mapping[str, RAGSystem], ratios: Sequence[float] = (0.01, 0.05, 0.10), concurrency: int = 8,
    *, ks: Sequence[int] = TOP_KS, repeats: int = 3, event_types: Sequence[str] = _EVENT_TYPES,
    output_dir: Path | None = None, run: GenerationRun | None = None,
    index_factory: Callable[[list[Chunk]], SharedAPIIndex] | None = None,
    complete: Callable[[list[dict[str, str]]], str] | None = None,
) -> dict:
    """Score each system on the same type-specific snapshot and repeat schedule.

    Use a ceiling so low ratios select at least one event; report the realized
    fraction. Conflict controls are unchanged topics in the same snapshot.
    Latency excludes generation: setup plus the first pre-generation query at
    each cutoff. Later cutoffs can reuse a warm index; raw rows retain timings.
    """
    if not systems or not ratios or any(not 0 < ratio <= 1 for ratio in ratios):
        raise ValueError("E4 requires systems and ratios in (0, 1]")
    if concurrency < 1 or repeats < 1 or not ks or any(k < 1 for k in ks):
        raise ValueError("E4 requires positive repeats, concurrency, and cutoffs")
    if not event_types or any(kind not in _EVENT_TYPES for kind in event_types):
        raise ValueError("E4 requires valid update event types")
    if (index_factory is not None or complete is not None) and run is None:
        raise ValueError("Custom E4 transport requires scoped generation")

    corpus = build_dynamic_corpus()
    questions = {q["qid"]: q for q in build_update_questions()}
    rows = []
    cells = []
    paired = []
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for kind in event_types:
            events = [event for event in corpus["events"] if event["event_type"] == kind]
            for ratio in ratios:
                count = math.ceil(len(events) * ratio)
                snapshot = events[count - 1]["timestamp"]
                selected = [
                    {**questions[event["event_id"]], "snapshot_timestamp": snapshot,
                     "event_timestamp": event["timestamp"], "is_conflict": kind == "conflict"}
                    for event in events[:count]
                ]
                if kind == "conflict":
                    for event in events[count:2 * count]:
                        q = questions[event["event_id"]]
                        selected.append({**q, "qid": f"{q['qid']}-control", "is_conflict": False,
                                         "gold_after": q["gold_before"], "snapshot_timestamp": snapshot})

                scores: dict[tuple[str, int], dict] = {}
                f1_scores: dict[tuple[str, int], tuple[float, np.ndarray]] = {}
                for name, system in systems.items():
                    started = perf_counter()
                    chunks = apply_events(corpus["base_chunks"], events, count)
                    if run is None:
                        tag = _cache_tag(name, chunks)
                        index = CorpusIndex(chunks, cache_tag=tag)
                        cache_scope = (tag, ratio)
                    else:
                        shared = index_factory(chunks) if index_factory is not None else SharedAPIIndex(chunks, cache_tag="medical-e4")
                        index = shared
                        cache_scope = (run.root.name, name, shared.corpus_fingerprint, ratio)
                    bound = system.with_index(index)
                    setup_elapsed = perf_counter() - started
                    for k in ks:
                        labels = {"system": name, "event_type": kind, "ratio": ratio, "k": k,
                                  "events_applied": count, "snapshot_timestamp": snapshot}
                        items = []
                        for repeat in range(repeats):
                            evaluate = partial(_evaluate_question, bound, k=k, repeat=repeat, cache_scope=cache_scope,
                                               complete=complete)
                            if concurrency == 1:
                                items.extend(map(evaluate, selected))
                            else:
                                # Establish the lazy index before sending the remaining questions in parallel.
                                items.append(evaluate(selected[0]))
                                items.extend(pool.map(evaluate, selected[1:]))
                        rows.extend({**item, **labels} for item in items)
                        cell = {**labels, "effective_ratio": count / len(events),
                                "n_questions": len(selected), "n_repeats": repeats,
                                "n_conflict_controls": len(selected) - count,
                                "index_setup_seconds": setup_elapsed,
                                "update_latency_seconds": setup_elapsed + items[0]["query_latency_seconds"]}
                        scores[name, k] = cell_scores = {m: question_scores(items, m) for m in _METRICS[kind]}
                        for metric, by_qid in cell_scores.items():
                            ci = mean_ci(list(by_qid.values()))
                            cell[metric] = ci.mean
                            cell[f"{metric}_ci95"] = [ci.lo, ci.hi]
                            cell[f"{metric}_n"] = ci.n
                        if kind == "conflict":
                            f1 = conflict_f1_bootstrap(items)
                            cell["conflict_detection_f1"] = f1[0] if f1 else None
                            cell["conflict_detection_f1_ci95"] = bootstrap_ci95(f1[1]) if f1 else None
                            if f1 is not None:
                                f1_scores[name, k] = f1
                        cells.append(cell)
                    print(f"[e4] {kind} ratio={ratio:g} {name}: n={len(selected)}, k={tuple(ks)}, repeats={repeats}", flush=True)

                for (name, k), baseline in scores.items():
                    ours = scores.get(("ours", k))
                    if name == "ours" or ours is None:
                        continue
                    stats = {m: paired_bootstrap(list(ours[m].values()), [by_qid[q] for q in ours[m]])
                             for m, by_qid in baseline.items()}
                    if (name, k) in f1_scores:
                        stats["conflict_detection_f1"] = paired_conflict_f1(
                            f1_scores["ours", k], f1_scores[name, k], len(selected),
                        )
                    paired.append({"baseline": name, "event_type": kind, "ratio": ratio, "k": k, "metrics": stats})

    summary = {"synthetic": True, "base_documents": len(_FACTS), "n_events": len(corpus["events"]),
               "n_questions": len(questions), "top_ks": list(ks), "repeats": repeats,
               "event_types": list(event_types),
               "bootstrap_unit": "question (stratified by label for conflict F1)",
               "cells": cells, "paired_ours_minus_baseline": paired}
    root = run.root if run is not None else RESULTS
    output = output_dir if output_dir is not None else root / "e4" / "generation"
    save_results(rows, output / "items.jsonl")
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def _close(got, expected, tol: float = 1e-9) -> bool:
    if got is None or expected is None:
        return got is None and expected is None
    return abs(float(got) - float(expected)) <= tol


def _defined_mean(rows: list[dict], key: str) -> tuple[float | None, int]:
    values = [row[key] for row in rows if row.get(key) is not None]
    if not values:
        return None, 0
    return float(mean(values)), len(values)


def _cache_queries(index: CorpusIndex) -> None:
    raw = index.embed_query
    cache: dict[str, object] = {}

    def cached(query: str):
        hit = cache.get(query)
        if hit is None:
            hit = raw(query)
            cache[query] = hit
        return hit

    index.embed_query = cached


def _snapshot_tag(chunks: list[Chunk]) -> str:
    payload = [asdict(chunk) for chunk in chunks]
    digest = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return f"e4r-{digest[:20]}"


class _HitView:
    def __init__(self, hits):
        self.contexts = hits
        self.meta = {}


def _retrieval_row(system: RAGSystem, question: dict, k: int, gold_ids: set[str]) -> dict:
    """Score one question from retrieve() only. Generation metrics stay absent."""
    from benchmark.medical.evals.metrics import recall_at_k

    started = perf_counter()
    hits = system.retrieve(question["question"], k)
    kind = question["event_type"]
    old_doc = question["relevant_old_doc"]
    new_doc = question["relevant_new_doc"]
    row = {
        "qid": question["qid"],
        "event_type": kind,
        "k": k,
        "retrieve_seconds": perf_counter() - started,
        "n_hits": len(hits),
    }
    if kind == "insert":
        row["new_knowledge_recall"] = float(any(
            hit.doc_id == new_doc and not hit.retracted for hit in hits
        ))
        row["chunk_recall"] = recall_at_k([hit.chunk_id for hit in hits], gold_ids, k)
    elif kind == "update":
        evidence = [hit for hit in hits if hit.doc_id == new_doc and not hit.retracted]
        row["version_accuracy"] = float(bool(evidence) and evidence[0].version == 2)
        row["n_v1"] = sum(hit.version == 1 for hit in hits)
        row["n_v2"] = sum(hit.version == 2 for hit in hits)
    elif kind == "retract":
        row["stale_context_rate"] = float(any(hit.doc_id == old_doc for hit in hits))
        row["stale_hit_fraction"] = (
            sum(hit.retracted or hit.doc_id == old_doc for hit in hits) / len(hits) if hits else 0.0
        )
    else:
        row["conflict_detection_rate"] = _conflict_detected(_HitView(hits), old_doc, new_doc)
    return row


def _cell(name: str, kind: str, ratio: float, k: int, count: int, rows: list[dict], setup: float) -> dict:
    cell = {
        "system": name,
        "event_type": kind,
        "ratio": ratio,
        "k": k,
        "events_applied": count,
        "n_questions": len(rows),
        "index_setup_seconds": setup,
        "retrieve_seconds_mean": float(mean(row["retrieve_seconds"] for row in rows)),
        "generation_metrics": None,
    }
    for key in (
        "new_knowledge_recall", "chunk_recall", "version_accuracy", "n_v1", "n_v2",
        "stale_context_rate", "stale_hit_fraction", "conflict_detection_rate",
    ):
        value, n = _defined_mean(rows, key)
        if n:
            cell[key] = value
            cell[f"{key}_n"] = n
            if n >= 2 and key not in ("n_v1", "n_v2"):
                ci = __import__("benchmark.medical.stats", fromlist=["mean_ci"]).mean_ci(
                    [row[key] for row in rows if row.get(key) is not None]
                )
                cell[f"{key}_ci95"] = [ci.lo, ci.hi]
    if "n_v1" in cell:
        cell["mean_v1"] = cell.pop("n_v1")
        cell["mean_v2"] = cell.pop("n_v2")
        cell.pop("n_v1_n", None)
        cell.pop("n_v2_n", None)
    return cell


def _alignment_checks(cells: list[dict]) -> list[dict]:
    checks = []
    published = json.loads((RESULTS / "e4" / "summary.json").read_text(encoding="utf-8"))
    metric_map = {
        "insert": ("new_knowledge_recall", "new_knowledge_recall"),
        "update": ("version_accuracy", "version_accuracy"),
        "retract": ("stale_context_rate", "stale_knowledge_rate"),
        "conflict": ("conflict_detection_rate", "conflict_detection_rate"),
    }
    by_cell = {(c["system"], c["event_type"], c["ratio"], c["k"]): c for c in cells}
    for cell in published["cells"]:
        if cell["system"] not in {"bm25", "ours"}:
            continue
        got = by_cell.get((cell["system"], cell["event_type"], cell["ratio"], 10))
        src, dst = metric_map[cell["event_type"]]
        checks.append({
            "check": "generation_retrieval_cell",
            "system": cell["system"],
            "event_type": cell["event_type"],
            "ratio": cell["ratio"],
            "metric": dst,
            "got": None if got is None else got.get(src),
            "expected": cell.get(dst),
            "ok": got is not None and _close(got.get(src), cell.get(dst)),
        })

    version = json.loads((RESULTS / "e4" / "version_preference.json").read_text(encoding="utf-8"))
    for name, row in version.items():
        got = by_cell.get((name, "update", 1.0, 10))
        ok = got is not None and _close(got.get("mean_v1"), row["mean_v1"]) and _close(got.get("mean_v2"), row["mean_v2"])
        checks.append({
            "check": "version_preference",
            "system": name,
            "got": None if got is None else {"mean_v1": got.get("mean_v1"), "mean_v2": got.get("mean_v2")},
            "expected": {"mean_v1": row["mean_v1"], "mean_v2": row["mean_v2"]},
            "ok": ok,
        })

    retract = json.loads((RESULTS / "e4" / "retract_stale_exposure.json").read_text(encoding="utf-8"))
    for name, row in retract.items():
        got = by_cell.get((name, "retract", 1.0, 10))
        checks.append({
            "check": "stale_exposure",
            "system": name,
            "got": None if got is None else got.get("stale_hit_fraction"),
            "expected": row["stale_exposure_rate"],
            "ok": got is not None and _close(got.get("stale_hit_fraction"), row["stale_exposure_rate"]),
        })

    inserted = json.loads((RESULTS / "e4" / "insert_retrieval.json").read_text(encoding="utf-8"))
    for name, row in inserted.items():
        for k, key in ((5, "new_knowledge_recall@5"), (10, "new_knowledge_recall@10")):
            got = by_cell.get((name, "insert", 1.0, k))
            checks.append({
                "check": "insert_recall",
                "system": name,
                "k": k,
                "got": None if got is None else got.get("chunk_recall"),
                "expected": row[key],
                "ok": got is not None and _close(got.get("chunk_recall"), row[key]),
            })
    return checks


def eval_update_retrieval(
    systems: Mapping[str, RAGSystem],
    ratios: Sequence[float] = (0.01, 0.05, 0.10, 1.0),
    ks: Sequence[int] = (5, 10, 20),
    *,
    artifact: str = "retrieval",
    check_alignment: bool = True,
) -> dict:
    """Retrieval half of the E4 ratio matrix. Does not call the generator.

    Ratios 0.01/0.05/0.10 use the same event prefix as ``eval_update``.
    Ratio 1.0 is the full prefix of that event type (n=30), which is the
    corpus behind version_preference / retract_stale_exposure / insert_retrieval.
    """
    if not systems or not ratios or not ks:
        raise ValueError("E4 retrieval requires systems, ratios, and ks")
    from benchmark.medical.stats import paired_bootstrap

    corpus = build_dynamic_corpus()
    questions = {q["qid"]: q for q in build_update_questions()}
    rows: list[dict] = []
    cells: list[dict] = []
    for kind in _EVENT_TYPES:
        events = [event for event in corpus["events"] if event["event_type"] == kind]
        for ratio in ratios:
            count = math.ceil(len(events) * ratio)
            started = perf_counter()
            chunks = apply_events(corpus["base_chunks"], events, count)
            index = CorpusIndex(chunks, cache_tag=_snapshot_tag(chunks))
            index.embeddings()
            _cache_queries(index)
            setup = perf_counter() - started
            selected = [questions[event["event_id"]] for event in events[:count]]
            gold = {}
            for question in selected:
                doc_id = question["relevant_new_doc"]
                gold[question["qid"]] = {
                    chunk.chunk_id for chunk in chunks
                    if chunk.doc_id == doc_id and not chunk.retracted
                }
            print(f"[e4-retrieval] {kind} ratio {ratio} n {len(selected)} chunks {len(chunks)}", flush=True)
            for name, system in systems.items():
                bound = system.with_index(index)
                for k in ks:
                    items = [
                        _retrieval_row(bound, question, k, gold[question["qid"]])
                        for question in selected
                    ]
                    labeled = [{"system": name, "ratio": ratio, **item} for item in items]
                    rows.extend(labeled)
                    cells.append(_cell(name, kind, ratio, k, count, labeled, setup))

    checks = _alignment_checks(cells) if check_alignment else []
    paired = {}
    full = [row for row in rows if row["ratio"] == 1.0 and row["k"] == 10]
    for kind in _EVENT_TYPES:
        metric = {
            "insert": "new_knowledge_recall",
            "update": "version_accuracy",
            "retract": "stale_context_rate",
            "conflict": "conflict_detection_rate",
        }[kind]
        kind_rows = [row for row in full if row["event_type"] == kind and row.get(metric) is not None]
        by_system: dict[str, dict[str, float]] = {}
        for row in kind_rows:
            by_system.setdefault(row["system"], {})[row["qid"]] = row[metric]
        ours_scores = by_system.get("ours")
        if not ours_scores:
            continue
        qids = sorted(ours_scores)
        paired[kind] = {}
        for name, scores in sorted(by_system.items()):
            if name == "ours" or any(qid not in scores for qid in qids):
                continue
            paired[kind][name] = paired_bootstrap(
                [ours_scores[qid] for qid in qids],
                [scores[qid] for qid in qids],
            )

    summary = {
        "eval": "e4_retrieval",
        "synthetic": True,
        "generator": None,
        "top_ks": list(ks),
        "ratios": list(ratios),
        "ratio_note": "0.01/0.05/0.10 are the harness prefixes (n=1/2/3). 1.0 is every event of that type (n=30).",
        "n_events_per_type": len(_FACTS),
        "cells": cells,
        "paired_bootstrap_ours_minus_baseline_full_prefix_k10": paired,
        "alignment": checks,
        "alignment_ok": all(check["ok"] for check in checks),
    }
    output = RESULTS / "e4"
    save_results(rows, output / f"{artifact}_items.jsonl")
    (output / f"{artifact}_matrix.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    if check_alignment and not summary["alignment_ok"]:
        failed = [check for check in checks if not check["ok"]]
        raise RuntimeError(f"E4 retrieval diverges from published cells: {failed[:8]}")
    return summary

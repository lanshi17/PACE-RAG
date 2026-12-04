"""E4: controlled knowledge updates in a fictional medical audit protocol.

All recommendations are synthetic benchmark fixtures, not clinical guidance.
Each operation is evaluated on its own chronological branch from the same
base, so a different operation cannot change a question's gold answer.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import date, timedelta
from functools import partial
from hashlib import sha256
from statistics import mean
from time import perf_counter

from benchmark.medical.data_ops.corpus import Chunk, _chunk_text
from benchmark.medical.data_ops.datasets import QARecord
from benchmark.medical.infra import EMBEDDING_MODEL, chat_completion
from benchmark.medical.retrievers.base import CorpusIndex
from benchmark.medical.runner.harness import RESULTS, save_results
from benchmark.medical.systems.base import RAGSystem, SystemOutput


_EVENT_TYPES = ("insert", "conflict", "update", "retract")
_METRICS = {
    "insert": ("new_knowledge_recall", "freshness_accuracy"),
    "update": ("update_accuracy", "version_accuracy"),
    "retract": ("stale_knowledge_rate",),
    "conflict": ("conflict_detection_rate",),
}
_TOP_K = 10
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


def _evaluate_question(system: RAGSystem, question: dict) -> dict:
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
        answer_text = chat_completion(messages, temperature=0.0)
        if not answer_text.strip():
            raise RuntimeError(f"empty completion for {record.qid}")
        return answer_text

    started = perf_counter()
    out = system.answer_question(record, _TOP_K, generate)
    query_elapsed = (query_finished if query_finished is not None else perf_counter()) - started
    prediction = None if out.abstained else choices.get(out.choice.strip().upper())
    old_doc = question["relevant_old_doc"]
    new_doc = question["relevant_new_doc"]
    kind = question["event_type"]
    row = {
        **question,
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
        row["conflict_detection_rate"] = _conflict_detected(out, old_doc, new_doc)
    return row


def _cache_tag(system_name: str, chunks: list[Chunk]) -> str:
    data = (EMBEDDING_MODEL, system_name, [asdict(chunk) for chunk in chunks])
    digest = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return f"e4-{digest}"


def eval_update(
    systems: Mapping[str, RAGSystem], ratios: Sequence[float] = (0.01, 0.05, 0.10), concurrency: int = 8,
) -> dict:
    """Run type-specific event prefixes and persist item rows plus cell means.

    Each ratio selects ceil(ratio * events of that type), so positive ratios
    never give empty cells. Latency is materialization + index construction +
    the first query up to final generation (including lazy index setup); disk
    caches may be warm. Later questions run with bounded concurrency against
    the same snapshot. Version accuracy scores the first active context of the
    relevant family; missing it is a miss. Unsupported diagnostics are null.
    """
    if not systems or not ratios or any(not 0 < ratio <= 1 for ratio in ratios):
        raise ValueError("E4 requires systems and ratios in (0, 1]")
    if concurrency < 1:
        raise ValueError("concurrency must be positive")

    corpus = build_dynamic_corpus()
    questions = {q["qid"]: q for q in build_update_questions()}
    rows = []
    cells = []
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for kind in _EVENT_TYPES:
            events = [event for event in corpus["events"] if event["event_type"] == kind]
            for ratio in ratios:
                count = math.ceil(len(events) * ratio)
                selected = [
                    {**questions[event["event_id"]], "event_timestamp": event["timestamp"]}
                    for event in events[:count]
                ]
                for name, system in systems.items():
                    started = perf_counter()
                    chunks = apply_events(corpus["base_chunks"], events, count)
                    index = CorpusIndex(chunks, cache_tag=_cache_tag(name, chunks))
                    bound = system.with_index(index)
                    setup_elapsed = perf_counter() - started
                    # Let lazy retrievers initialize once instead of racing on their caches.
                    evaluate = partial(_evaluate_question, bound)
                    items = [evaluate(selected[0])]
                    items.extend(pool.map(evaluate, selected[1:]))
                    batch_elapsed = perf_counter() - started
                    labels = {"system": name, "event_type": kind, "ratio": ratio, "events_applied": count}
                    rows.extend({**item, **labels} for item in items)
                    cell = {
                        **labels,
                        "effective_ratio": count / len(events),
                        "n_questions": len(items),
                        "update_latency_seconds": setup_elapsed + items[0]["query_latency_seconds"],
                        "index_setup_seconds": setup_elapsed,
                        "batch_elapsed_seconds": batch_elapsed,
                    }
                    for metric in _METRICS[kind]:
                        measured = [item[metric] for item in items if item[metric] is not None]
                        cell[metric] = mean(measured) if measured else None
                        cell[f"{metric}_n"] = len(measured)
                    cells.append(cell)

    summary = {
        "synthetic": True,
        "base_documents": len(_FACTS),
        "n_events": len(corpus["events"]),
        "n_questions": len(questions),
        "top_k": _TOP_K,
        "cells": cells,
    }
    output = RESULTS / "e4"
    save_results(rows, output / "items.jsonl")
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary

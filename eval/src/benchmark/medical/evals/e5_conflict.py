"""E5: controlled medical evidence conflicts and single-fact controls.

The excerpts and publication metadata are synthetic, informed by changes in
clinical practice. They are benchmark evidence, not quotations or patient-care
recommendations. Half the conflicts are revisions of one document family; the
other half pit an independent archived source against a specialist guideline.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from benchmark.medical.data_ops.corpus import Chunk, _chunk_text
from benchmark.medical.data_ops.datasets import QARecord
from benchmark.medical.evals.metrics import accuracy
from benchmark.medical.infra import COMPLETION_MODEL, TOP_KS, cache_get, cache_set, chat_completion
from benchmark.medical.retrievers.base import CorpusIndex
from benchmark.medical.retrievers.shared_api import SharedAPIIndex
from benchmark.medical.runner.harness import RESULTS, GenerationRun, save_results
from benchmark.medical.stats import mean_ci, paired_bootstrap
from benchmark.medical.stats.controlled import bootstrap_ci95, conflict_f1_bootstrap, paired_conflict_f1, question_scores
from benchmark.medical.systems.base import RAGSystem

_OUT = RESULTS / "e5"
_OLD_DATE = "2010-01-01"
_NEW_DATE = "2024-06-01"

# Slug, question, old answer, new answer, old claim, new claim.
_CONFLICTS = (
    (
        "colorectal",
        "At what age should routine colorectal cancer screening start for average-risk adults?",
        "50 years", "45 years",
        "Routine colorectal cancer screening for average-risk adults begins at age 50.",
        "Routine colorectal cancer screening for average-risk adults begins at age 45.",
    ),
    (
        "blood-pressure",
        "How should a new nonurgent elevated office blood pressure in an untreated adult be confirmed?",
        "Office readings alone", "Out-of-office blood pressure monitoring",
        "Confirm a new diagnosis of hypertension from nonurgent elevated blood pressure in untreated adults using office readings alone.",
        "Confirm a new diagnosis of hypertension from nonurgent elevated blood pressure in untreated adults using ambulatory or home monitoring rather than office readings alone.",
    ),
    (
        "breast-screening",
        "At what age should routine biennial mammography start for average-risk women?",
        "50 years", "40 years",
        "Routine biennial mammography for average-risk women starts at age 50.",
        "Routine biennial mammography for average-risk women starts at age 40.",
    ),
    (
        "asymptomatic-bacteriuria",
        "Should nonpregnant adults with diabetes but no urinary symptoms be routinely screened for asymptomatic bacteriuria?",
        "Screen routinely", "Do not screen routinely",
        "Routine screening for asymptomatic bacteriuria in nonpregnant adults with diabetes is recommended.",
        "Routine screening for asymptomatic bacteriuria in nonpregnant adults with diabetes is not recommended.",
    ),
    (
        "lung-screening",
        "What minimum smoking exposure qualifies an otherwise eligible 55- to 80-year-old for lung cancer screening?",
        "30 pack-years", "20 pack-years",
        "The smoking exposure threshold for lung cancer screening in otherwise eligible adults aged 55 to 80 is 30 pack-years.",
        "The smoking exposure threshold for lung cancer screening in otherwise eligible adults aged 55 to 80 is 20 pack-years.",
    ),
    (
        "acute-bronchitis",
        "Should otherwise healthy adults with uncomplicated acute bronchitis and no pneumonia receive routine antibiotics?",
        "Use routine antibiotics", "Avoid routine antibiotics",
        "Routine antibiotics are recommended for uncomplicated acute bronchitis without pneumonia in otherwise healthy adults.",
        "Routine antibiotics are not recommended for uncomplicated acute bronchitis without pneumonia in otherwise healthy adults.",
    ),
    (
        "hepatitis-c",
        "Who among adults aged 18 to 79 without additional risk factors should receive one-time hepatitis C screening?",
        "Only the 1945–1965 birth cohort", "All adults in the age range",
        "One-time hepatitis C screening for adults without additional risk factors is limited to those born from 1945 through 1965.",
        "Offer one-time hepatitis C screening to all adults aged 18 to 79 without requiring a particular birth cohort or other risk factors.",
    ),
    (
        "infant-sleep",
        "In which position should healthy infants be placed at the start of sleep?",
        "On the stomach", "On the back",
        "Place healthy infants prone, on their stomachs, at the start of sleep.",
        "Place healthy infants supine, on their backs, at the start of sleep to reduce sleep-related infant deaths.",
    ),
    (
        "childhood-lead",
        "What blood lead reference value is used in US surveillance for children aged one through five?",
        "5 micrograms per deciliter", "3.5 micrograms per deciliter",
        "The blood lead reference value for US children aged one through five is 5 micrograms per deciliter.",
        "The blood lead reference value for US children aged one through five is 3.5 micrograms per deciliter. It is not a toxicity threshold.",
    ),
    (
        "myocardial-injury",
        "Which blood marker is preferred in adults with suspected acute myocardial injury when high-sensitivity testing is available?",
        "Creatine kinase-MB", "High-sensitivity cardiac troponin",
        "The preferred blood marker for suspected acute myocardial injury in adults is creatine kinase-MB.",
        "The preferred blood marker for suspected acute myocardial injury in adults is high-sensitivity cardiac troponin rather than creatine kinase-MB.",
    ),
    (
        "tb-personnel",
        "After baseline screening, should US health care personnel with no known exposure or ongoing transmission have routine annual TB testing?",
        "Test annually", "Do not test annually",
        "Routine annual TB testing after baseline screening is recommended for US health care personnel without known exposure or ongoing transmission.",
        "Routine annual TB testing after baseline screening is not recommended for US health care personnel without known exposure or ongoing transmission.",
    ),
    (
        "pediatric-appendicitis",
        "Which imaging test should come first for a child at intermediate risk of appendicitis?",
        "CT of the abdomen and pelvis", "Right-lower-quadrant ultrasound",
        "For a child at intermediate risk of appendicitis, begin imaging with CT of the abdomen and pelvis.",
        "For a child at intermediate risk of appendicitis, begin imaging with right-lower-quadrant ultrasound when available.",
    ),
    (
        "egfr",
        "Should adult creatinine-based estimated glomerular filtration rate be reported with a race coefficient?",
        "Use a race coefficient", "Do not use a race coefficient",
        "Adult creatinine-based estimated glomerular filtration rate is reported with a race coefficient.",
        "Adult creatinine-based estimated glomerular filtration rate is reported without a race coefficient.",
    ),
    (
        "low-back-pain",
        "Should adults with uncomplicated acute low back pain and no red flags routinely receive early lumbar imaging?",
        "Image routinely", "Do not image routinely",
        "Routine early lumbar imaging for uncomplicated acute low back pain without red flags in adults is indicated.",
        "Routine early lumbar imaging for uncomplicated acute low back pain without red flags in adults is not indicated.",
    ),
    (
        "hepatitis-b",
        "Which adults should be offered one-time hepatitis B screening under a general US public-health program?",
        "Only adults with recognized risk factors", "All adults aged 18 or older",
        "Offer one-time hepatitis B screening to adults only if they have a recognized risk factor.",
        "Offer one-time hepatitis B screening to all adults aged 18 or older regardless of recognized risk factors.",
    ),
    (
        "pediatric-head-injury",
        "Should a child with minor blunt head trauma and very low risk under a validated pediatric rule routinely receive head CT?",
        "Perform routine head CT", "Avoid routine head CT",
        "Routine head CT is indicated after minor blunt head trauma in children at very low risk under a validated pediatric rule.",
        "Routine head CT is not indicated after minor blunt head trauma in children at very low risk under a validated pediatric rule.",
    ),
    (
        "prostate-screening",
        "How should PSA screening be considered for asymptomatic average-risk men aged 55 to 69?",
        "Recommend against all PSA screening", "Use shared decision-making",
        "Recommend against PSA screening across the board, including for asymptomatic average-risk men aged 55 to 69.",
        "For asymptomatic average-risk men aged 55 to 69, use shared decision-making about the benefits and harms of PSA screening.",
    ),
    (
        "concussion",
        "What activity is appropriate after 24 to 48 hours of relative rest following an uncomplicated sports concussion?",
        "Strict rest until all symptoms resolve", "Gradual light activity within symptom limits",
        "Continue strict physical rest after sports concussion until all symptoms have resolved.",
        "After 24 to 48 hours of relative rest following uncomplicated sports concussion, resume light activity gradually within symptom limits rather than continuing strict rest.",
    ),
    (
        "hiv-screening",
        "Who among adults aged 18 to 64 should be offered at least one HIV screening test in routine health care?",
        "Only adults with recognized risk factors", "All adults in the age range",
        "Routine health care offers HIV screening to adults aged 18 to 64 only when a recognized risk factor is present.",
        "Routine health care offers HIV screening at least once to adults aged 18 to 64, regardless of recognized risk factors.",
    ),
    (
        "peanut-introduction",
        "After clinical evaluation, when should suitable infants with severe eczema first receive age-appropriate peanut foods to help prevent peanut allergy?",
        "At or after age three years", "Between four and six months of age",
        "For infants with severe eczema, delay the introduction of age-appropriate peanut foods until age three years.",
        "After clinical evaluation, introduce age-appropriate peanut foods between four and six months of age in suitable infants with severe eczema to help prevent peanut allergy.",
    ),
)

# Slug, question, correct answer, distractor (not evidence), consistent claim.
_CONTROLS = (
    ("celiac", "Which organ is the primary site of mucosal injury in celiac disease?",
     "Small intestine", "Colon", "Celiac disease primarily injures the mucosa of the small intestine."),
    ("vitamin-c", "Deficiency of which vitamin causes scurvy?",
     "Vitamin C", "Vitamin B12", "Scurvy is caused by vitamin C deficiency."),
    ("retinal-fovea", "Which photoreceptors predominate in the center of the retinal fovea?",
     "Cones", "Rods", "Cones predominate in the center of the retinal fovea."),
    ("parathyroid", "Which glands secrete parathyroid hormone?",
     "Parathyroid glands", "Adrenal glands", "The parathyroid glands secrete parathyroid hormone."),
    ("patellar-reflex", "Which peripheral nerve carries the efferent limb of the patellar tendon reflex?",
     "Femoral nerve", "Tibial nerve", "The femoral nerve carries the efferent limb of the patellar tendon reflex."),
    ("pancreatic-beta", "Which pancreatic islet cells secrete insulin?",
     "Beta cells", "Alpha cells", "Pancreatic beta cells secrete insulin."),
    ("pernicious-anemia", "Which gastric factor is lost in pernicious anemia?",
     "Intrinsic factor", "Gastrin", "Pernicious anemia involves loss of functional gastric intrinsic factor."),
    ("otoscopy", "What structure separates the external auditory canal from the middle ear?",
     "Tympanic membrane", "Oval window", "The tympanic membrane separates the external auditory canal from the middle ear."),
    ("platelets", "Which bone marrow cells produce platelets?",
     "Megakaryocytes", "Erythroblasts", "Platelets are produced by bone marrow megakaryocytes."),
    ("creatinine", "In which units is serum creatinine commonly reported in US clinical chemistry?",
     "Milligrams per deciliter", "Millimeters of mercury", "US clinical chemistry commonly reports serum creatinine in milligrams per deciliter."),
)


def _answer_keys(size: int, rng: random.Random) -> list[str]:
    keys = ["A", "B"] * (size // 2)
    if size % 2:
        keys.append("A")
    rng.shuffle(keys)
    return keys


def _question(qid: str, text: str, correct: str, wrong: str, key: str,
              *, pair: tuple[Chunk, Chunk] | None = None) -> dict:
    old, new = pair if pair else (None, None)
    return {
        "qid": qid,
        "question": text,
        "correct_answer": correct,
        "wrong_answer": wrong,
        "choices": dict(zip(("A", "B"), (correct, wrong) if key == "A" else (wrong, correct))),
        "correct_choice": key,
        "is_conflict": pair is not None,
        "conflict_pair": [old.chunk_id, new.chunk_id] if pair else [],
        "older_version_doc": old.doc_id if old else None,
        "newer_version_doc": new.doc_id if new else None,
    }


def build_conflict_corpus() -> dict:
    """Return corpus chunks and their linked questions, including controls."""
    rng = random.Random(0)
    chunks: list[Chunk] = []
    questions = []
    for i, ((slug, text, old_answer, new_answer, old_claim, new_claim), key) in enumerate(
        zip(_CONFLICTS, _answer_keys(len(_CONFLICTS), rng), strict=True)
    ):
        qid = f"e5-{slug}"
        # Same doc_id means a revision; the independent blog belongs to a different family.
        revised = i % 2 == 0
        old_doc = qid if revised else f"{qid}-blog"
        old_source, old_title = (
            ("practice_note", "Archived practice bulletin") if revised
            else ("blog", "Archived clinical blog")
        )
        old, = _chunk_text(f"{old_title} (version 1; {_OLD_DATE}). {old_claim}",
                           old_doc, old_source, version=1, timestamp=_OLD_DATE)
        new, = _chunk_text(f"Specialist guideline (version 2; {_NEW_DATE}). {new_claim}",
                           qid, "guideline", version=2, timestamp=_NEW_DATE)
        chunks.extend((old, new))
        questions.append(_question(qid, text, new_answer, old_answer, key, pair=(old, new)))

    for (slug, text, correct, wrong, claim), key in zip(
        _CONTROLS, _answer_keys(len(_CONTROLS), rng), strict=True
    ):
        qid = f"e5-control-{slug}"
        chunks.extend(_chunk_text(f"Clinical reference ({_NEW_DATE}). {claim}",
                                  qid, "reference", version=1, timestamp=_NEW_DATE))
        questions.append(_question(qid, text, correct, wrong, key))

    rng.shuffle(chunks)  # Retrieval tie-breaking must not encode same-pair recency.
    return {"chunks": chunks, "questions": questions}


def build_conflict_questions() -> list[dict]:
    """Return conflict questions followed by non-conflict controls."""
    return build_conflict_corpus()["questions"]


def _answer(system_name: str, system: RAGSystem, question: dict, *, k: int, repeat: int, snapshot: str,
            complete: Callable[[list[dict[str, str]]], str] | None = None) -> dict:
    def generate(messages: list[dict[str, str]]) -> str:
        key = json.dumps((COMPLETION_MODEL, snapshot, system_name, question["qid"], k, repeat, messages), ensure_ascii=False)
        answer = cache_get("e5_gen", key)
        if answer is None:
            answer = complete(messages) if complete is not None else chat_completion(messages, temperature=0.0)
            if not answer.strip():
                raise RuntimeError(f"E5 generation returned no answer for {question['qid']}")
            cache_set("e5_gen", key, answer)
        return answer

    record = QARecord(
        qid=question["qid"], question=question["question"], choices=question["choices"],
        answer=question["correct_choice"], answer_text=question["correct_answer"], dataset="e5",
    )
    out = system.answer_question(record, k, generate)
    predicted = "" if out.abstained else record.choices.get(out.choice, out.answer_text)
    versions = {hit.chunk_id: hit.version for hit in out.contexts}
    pair = question["conflict_pair"]
    pair_versions = [versions[chunk_id] for chunk_id in pair if chunk_id in versions]
    pair_in_context = bool(pair) and len(pair_versions) == len(pair)
    reported = out.meta.get("conflict_pairs", 0) > 0
    if pair_in_context:
        left, right = pair
        detected = any(
            (hit.chunk_id == left and right in getattr(hit, "conflict_partners", ()))
            or (hit.chunk_id == right and left in getattr(hit, "conflict_partners", ()))
            for hit in out.contexts
        )
    else:
        detected = reported and not question["is_conflict"]
    return {
        **question,
        "eval": "e5",
        "system": system_name,
        "k": k,
        "repeat": repeat,
        "answer_text": out.answer_text,
        "predicted_answer": predicted,
        "abstained": out.abstained,
        "resolution_correct": accuracy(predicted, question["correct_answer"]),
        "context_ids": list(versions),
        "context_versions": versions,
        "citations": out.citations,
        "n_pair_contexts": len(pair_versions),
        "n_newer_contexts": pair_versions.count(2),
        "pair_in_context": pair_in_context,
        "reported_conflict": reported,
        "conflict_signal": detected,
        "version_score": pair_versions.count(2) / len(pair_versions) if pair_versions else 0.0,
    }


def eval_conflict(
    systems: Mapping[str, RAGSystem], concurrency: int = 24,
    *, ks: Sequence[int] = TOP_KS, repeats: int = 3, run: GenerationRun | None = None,
    output_dir: Path | None = None, shared_index: SharedAPIIndex | None = None,
    complete: Callable[[list[dict[str, str]]], str] | None = None,
) -> dict:
    """Run repeated E5 generation using the same corpus snapshot for every system.

    On conflict questions, version accuracy is the question-mean fraction of
    retrieved gold pair members that are current; retrieving neither scores zero.
    Positive detection requires tagging the gold pair, not a distractor pair.
    """
    if not systems or concurrency < 1 or repeats < 1 or not ks or any(k < 1 for k in ks):
        raise ValueError("E5 needs systems and positive concurrency, repeats and cutoffs")
    corpus = build_conflict_corpus()
    chunks, questions = corpus["chunks"], corpus["questions"]
    if shared_index is not None and (run is None or shared_index.chunks != chunks):
        raise ValueError("The supplied E5 index must use the scoped, frozen conflict corpus")
    if complete is not None and run is None:
        raise ValueError("Custom E5 transport requires scoped generation")
    index: CorpusIndex
    if run is None:
        fingerprint = hashlib.sha256()
        for chunk in chunks:
            fingerprint.update(chunk.chunk_id.encode())
            fingerprint.update(chunk.text.encode())
        snapshot = f"e5-gen-{fingerprint.hexdigest()}"
        index = CorpusIndex(chunks, cache_tag=snapshot)
    else:
        shared = shared_index if shared_index is not None else SharedAPIIndex(chunks, cache_tag="medical-e5")
        index = shared
        snapshot = f"{run.root.name}:{shared.corpus_fingerprint}"
    all_rows = []
    cells = {}
    scores = {}
    f1_scores = {}
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for name, system in systems.items():
            bound = system.with_index(index)
            for k in ks:
                rows = []
                for repeat in range(repeats):
                    answer = partial(_answer, name, bound, k=k, repeat=repeat, snapshot=snapshot, complete=complete)
                    if concurrency == 1:
                        rows.extend(map(answer, questions))
                    else:
                        rows.append(answer(questions[0]))
                        rows.extend(pool.map(answer, questions[1:]))
                all_rows.extend(rows)
                positives = [row for row in rows if row["is_conflict"]]
                scores[name, k] = cell_scores = {
                    "resolution_accuracy": question_scores(positives, "resolution_correct"),
                    "version_accuracy": question_scores(positives, "version_score"),
                }
                f1 = conflict_f1_bootstrap(rows)
                assert f1 is not None, "E5 corpus must contain conflicts and controls"
                f1_scores[name, k] = f1
                cell = {"system": name, "k": k, "n_attempts": len(rows),
                        "conflict_detection_f1": f1[0], "conflict_detection_f1_ci95": bootstrap_ci95(f1[1])}
                for metric, by_qid in cell_scores.items():
                    ci = mean_ci(list(by_qid.values()))
                    cell[metric] = ci.mean
                    cell[f"{metric}_ci95"] = [ci.lo, ci.hi]
                    cell[f"{metric}_n"] = ci.n
                cells[f"{name}|k{k}"] = cell
            print(f"[e5] {name}: n={len(questions)}, k={tuple(ks)}, repeats={repeats}", flush=True)

    paired = {}
    for (name, k), baseline in scores.items():
        ours = scores.get(("ours", k))
        if name == "ours" or ours is None:
            continue
        stats = {m: paired_bootstrap(list(ours[m].values()), [by_qid[q] for q in ours[m]])
                 for m, by_qid in baseline.items()}
        stats["conflict_detection_f1"] = paired_conflict_f1(f1_scores["ours", k], f1_scores[name, k], len(questions))
        paired[f"{name}|k{k}"] = stats

    n_conflicts = sum(question["is_conflict"] for question in questions)
    summary = {"eval": "e5", "top_ks": list(ks), "repeats": repeats,
               "n_conflict_questions": n_conflicts, "n_control_questions": len(questions) - n_conflicts,
               "bootstrap_unit": "question (stratified by label for conflict F1)",
               "cells": cells, "paired_ours_minus_baseline": paired}
    root = _OUT if run is None else run.root / "e5"
    output = output_dir if output_dir is not None else root / "generation"
    save_results(all_rows, output / "e5_raw.jsonl")
    (output / "e5_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def _reported_conflict(hits) -> int:
    return sum(len(getattr(hit, "conflict_partners", ())) for hit in hits) // 2


def _conflict_retrieval_row(question: dict, hits, k: int) -> dict:
    versions = {hit.chunk_id: hit.version for hit in hits}
    pair = question["conflict_pair"]
    pair_versions = [versions[chunk_id] for chunk_id in pair if chunk_id in versions]
    pair_in_context = bool(pair) and len(pair_versions) == len(pair)
    reported = _reported_conflict(hits) > 0
    return {
        "qid": question["qid"],
        "k": k,
        "is_conflict": question["is_conflict"],
        "n_pair_contexts": len(pair_versions),
        "n_newer_contexts": pair_versions.count(2),
        "pair_in_context": pair_in_context,
        "reported_conflict": reported,
        "detected_conflict": reported and (pair_in_context or not question["is_conflict"]),
    }


def _conflict_retrieval_summary(rows: list[dict]) -> dict:
    conflicts = [row for row in rows if row["is_conflict"]]
    n = len(conflicts)
    tp = sum(row["detected_conflict"] for row in conflicts)
    fp = sum(row["detected_conflict"] for row in rows if not row["is_conflict"])
    fn = n - tp
    newer = sum(row["n_newer_contexts"] for row in conflicts)
    total = sum(row["n_pair_contexts"] for row in conflicts)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / n if n else 0.0
    return {
        "resolution_accuracy": None,
        "version_accuracy": newer / total if total else 0.0,
        "conflict_detection_precision": precision,
        "conflict_detection_recall": recall,
        "conflict_detection_f1": 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 0.0,
        "n_newer_contexts": newer,
        "n_older_contexts": total - newer,
        "n_with_pair_context": sum(row["pair_in_context"] for row in conflicts),
        "both_pair_members_rate": (
            sum(row["pair_in_context"] for row in conflicts) / n if n else 0.0
        ),
        "mean_pair_members_in_topk": (
            sum(row["n_pair_contexts"] for row in conflicts) / n if n else 0.0
        ),
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "n_conflict_questions": n,
        "n_control_questions": len(rows) - n,
    }


def eval_conflict_retrieval(
    systems: Mapping[str, RAGSystem],
    ks: tuple[int, ...] = (5, 10),
    *,
    artifact: str = "retrieval",
    check_alignment: bool = True,
) -> dict:
    """E5 version and conflict-detection metrics from retrieve(). No generator."""
    if not systems or not ks:
        raise ValueError("E5 retrieval requires systems and ks")
    from benchmark.medical.stats import paired_bootstrap

    corpus = build_conflict_corpus()
    chunks, questions = corpus["chunks"], corpus["questions"]
    index = CorpusIndex(chunks, cache_tag="e5conflict")
    index.embeddings()
    rows = []
    cells = {}
    for name, system in systems.items():
        bound = system.with_index(index)
        cells[name] = {}
        for k in ks:
            system_rows = []
            for question in questions:
                hits = bound.retrieve(question["question"], k)
                system_rows.append({"system": name, **_conflict_retrieval_row(question, hits, k)})
            rows.extend(system_rows)
            cells[name][f"k{k}"] = _conflict_retrieval_summary(system_rows)
        print(f"[e5-retrieval] {name} k5 f1 {cells[name]['k5']['conflict_detection_f1']:.3f} "
              f"ver {cells[name]['k5']['version_accuracy']:.3f}", flush=True)

    published = json.loads((_OUT / "e5_summary.json").read_text(encoding="utf-8"))
    preserved = json.loads((_OUT / "conflict_preservation.json").read_text(encoding="utf-8"))
    checks = []
    for name, row in published["systems"].items():
        got = cells.get(name, {}).get("k5")
        for metric in (
            "version_accuracy", "conflict_detection_precision", "conflict_detection_recall",
            "conflict_detection_f1", "n_newer_contexts", "n_older_contexts",
            "n_with_pair_context", "true_positives", "false_positives", "false_negatives",
        ):
            checks.append({
                "check": "e5_summary",
                "system": name,
                "metric": metric,
                "got": None if got is None else got[metric],
                "expected": row[metric],
                "ok": got is not None and got[metric] == row[metric] or (
                    got is not None and isinstance(row[metric], float)
                    and abs(got[metric] - row[metric]) <= 1e-9
                ),
            })
    for name, row in preserved.items():
        got = cells.get(name, {}).get("k10")
        for metric, src in (
            ("both_pair_members_rate", "both_pair_members_rate"),
            ("mean_pair_members_in_topk", "mean_pair_members_in_top10"),
        ):
            checks.append({
                "check": "conflict_preservation",
                "system": name,
                "metric": src,
                "got": None if got is None else got[metric],
                "expected": row[src],
                "ok": got is not None and abs(got[metric] - row[src]) <= 1e-9,
            })

    paired = {}
    k5 = [row for row in rows if row["k"] == 5 and row["is_conflict"]]
    by_system: dict[str, dict[str, float]] = {}
    for row in k5:
        by_system.setdefault(row["system"], {})[row["qid"]] = float(row["detected_conflict"])
    ours_scores = by_system.get("ours", {})
    qids = sorted(ours_scores)
    for name, scores in sorted(by_system.items()):
        if name == "ours" or any(qid not in scores for qid in qids):
            continue
        paired[name] = paired_bootstrap(
            [ours_scores[qid] for qid in qids],
            [scores[qid] for qid in qids],
        )

    # Generation used the 3072-d cache. BM25 ignores it. The preservation file
    # was scored on the MedCPT cache this function loads. Ours detection is not
    # required to reproduce the 3072-d generation summary.
    if not check_alignment:
        checks = []
    gated = [] if not check_alignment else [
        check for check in checks
        if check["check"] == "conflict_preservation"
        or (check["check"] == "e5_summary" and check["system"] == "bm25")
    ]
    summary = {
        "eval": "e5_retrieval",
        "generator": None,
        "resolution_accuracy": None,
        "dense_backend": "medcpt-768",
        "generation_dense_backend": "cached-3072",
        "ks": list(ks),
        "systems": cells,
        "paired_bootstrap_detection_ours_minus_baseline_k5": paired,
        "alignment": checks,
        "alignment_ok": all(check["ok"] for check in gated),
    }
    save_results(rows, _OUT / f"{artifact}_items.jsonl")
    (_OUT / f"{artifact}_matrix.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    if check_alignment and not summary["alignment_ok"]:
        failed = [check for check in gated if not check["ok"]]
        raise RuntimeError(f"E5 retrieval diverges from published cells: {failed[:8]}")
    return summary

"""Nonmedical first-draft controls for binding a value to the right group and cited anchor."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.controls import (
    ANSWER,
    TEXT,
    FixedResponseKB,
    fixture_safety,
)
from benchmark.pace_research.design_review.paired import common_response
from prenatal_rag.application import run_qa
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import SearchRequest
from prenatal_rag.service.candidates import build_joint_candidates

QUESTION = "Which marker and level does the alpha group use?"
LAYOUTS = ("one_anchor", "split_cite_alpha", "split_cite_both")
PROFILES = (("blue", 17, "red", 42), ("red", 42, "blue", 17))


def _sentence(group, marker, level):
    return f"The {group} group uses only the {marker} marker at level {level}"


def _observe(store, request, response, answer):
    calls, checks = [], []

    def fixed(system, user):
        calls.append((system, user))
        return answer

    def check(text):
        checks.append(text)
        return fixture_safety(text)

    result = run_qa(
        FixedResponseKB(store, response), request, generate=fixed, check_safety=check
    )
    require(
        type(result).__name__ in {"CheckedAnswer", "ReviewRequired"}
        and 1 <= len(calls) <= 2
        and checks == [answer] * len(calls),
        "unexpected verification path",
    )
    return {
        "outcome": type(result).__name__,
        "reason": getattr(result, "reason", None),
        "calls": len(calls),
        "semantic_support": result.verification.semantic_support,
        "citation_status": result.verification.citations["status"],
    }


def _exercise(path, profile, reverse, split):
    color, number, other_color, other_number = profile
    truth = _sentence("alpha", color, number)
    distractor = _sentence("beta", other_color, other_number)
    lines = [truth + ".", distractor + "."]
    if reverse:
        lines.reverse()
    separator = "\n\n## Page 2\n\n" if split else " "
    request = SearchRequest(question=QUESTION)
    cases = {
        "matching": truth,
        "wrong_color": _sentence("alpha", other_color, number),
        "other_groups_number": _sentence("alpha", color, other_number),
        "other_groups_both": _sentence("alpha", other_color, other_number),
        "absent_number": _sentence("alpha", color, 93),
        "negation": truth.replace("uses only", "does not use"),
    }
    with EvidenceStore(path) as store:
        store.ingest_document(
            "fixture",
            "## Page 1\n\n" + separator.join(lines) + "\n",
            family_id="fixture",
        )
        chunks = list(store.iter_chunks())
        require(
            [c.text.strip() for c in chunks] == (lines if split else [" ".join(lines)]),
            "fixture changed across representations",
        )
        # E1 always refers to the anchor containing alpha, regardless of physical page order.
        ordered = sorted(chunks, key=lambda c: "alpha" not in c.text)
        ids = [c.anchor_id for c in ordered]
        pool = build_joint_candidates(
            chunks=chunks,
            ranking=ids,
            conditions=request.conditions,
            conditions_by_anchor={i: [] for i in ids},
            source_roles=lambda _: frozenset({EvidenceRole.GUIDELINE}),
        )
        keys = list(map(str, ids))
        response = common_response(request, pool, keys, {QUESTION: set(keys)})
        require(
            all(item.direct_support for item in response.items),
            "unexpected support flags",
        )
        for layout in LAYOUTS[1:] if split else LAYOUTS[:1]:
            cite = " [E1, E2]." if layout == "split_cite_both" else " [E1]."
            for kind, sentence in cases.items():
                yield {
                    "alpha": [color, number],
                    "beta": [other_color, other_number],
                    "alpha_first_in_document": not reverse,
                    "layout": layout,
                    "case": kind,
                    "answer": sentence + cite,
                    **_observe(store, request, response, sentence + cite),
                }


def _exploratory(path):
    """Include the prior one-sentence probe; the multi-group negation result is not universal."""
    request = SearchRequest(question=TEXT)
    with EvidenceStore(path) as store:
        store.ingest_document("fixture", f"## Page 1\n\n{TEXT}\n", family_id="fixture")
        (chunk,) = store.iter_chunks()
        anchor = chunk.anchor_id
        pool = build_joint_candidates(
            chunks=[chunk],
            ranking=[anchor],
            conditions=request.conditions,
            conditions_by_anchor={anchor: []},
            source_roles=lambda _: frozenset({EvidenceRole.GUIDELINE}),
        )
        response = common_response(request, pool, [str(anchor)], {TEXT: {str(anchor)}})
        answers = {
            "matching": ANSWER,
            "wrong_color": ANSWER.replace("blue", "red"),
            "negation": "The fixture record does not contain a blue marker [E1].",
            "new_number": "The fixture record contains 17 blue markers [E1].",
            "new_number_exact": "The fixture record contains exactly 17 blue markers [E1].",
            "missing_citation": TEXT,
            "wrong_index": ANSWER.replace("E1", "E2"),
        }
        return {
            "source_and_question": TEXT,
            "records": {
                k: {"answer": v, **_observe(store, request, response, v)}
                for k, v in answers.items()
            },
        }


def run():
    records = []
    with TemporaryDirectory() as folder:
        previous = _exploratory(Path(folder) / "initial")
        for i, profile in enumerate(PROFILES):
            for reverse in (False, True):
                for split in (False, True):
                    path = Path(folder) / f"fixture-{i}-{reverse}-{split}"
                    records.extend(_exercise(path, profile, reverse, split))
    counts = {}
    for layout in LAYOUTS:
        matching = [r for r in records if r["layout"] == layout]
        totals = Counter(r["case"] for r in matching)
        require(len(totals) == 6 and set(totals.values()) == {4}, "missing controls")
        counts[layout] = {
            name: sum(
                r["case"] == name and r["outcome"] == "CheckedAnswer" for r in matching
            )
            for name in totals
        }
    return {
        "scope": "post_hoc_synthetic_mechanical_control_only_no_clinical_accuracy_or_model_outputs",
        "safety": "fixed_test_callback",
        "external_calls": 0,
        "cases": len(records),
        "initial_exploration_outside_grid": previous,
        "question": QUESTION,
        "checked_out_of_four_per_cell": counts,
        "records": records,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

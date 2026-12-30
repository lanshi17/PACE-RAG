"""Tests for the E7 M4 split parser and prompt isolation."""

from __future__ import annotations

from types import SimpleNamespace

from benchmark.medical.runner.m4_split import (
    CITATION_SYSTEM,
    citation_prompt_messages,
    extract_citation_ids,
    gate_outcome,
    parse_fields,
)


def _record():
    return SimpleNamespace(
        qid="medqa-0", question="Which option?", choices={"A": "alpha", "B": "beta"}, answer="B"
    )


def test_citation_prompt_contains_citation_instruction_without_abstention_wording():
    assert "[E1]" in CITATION_SYSTEM
    assert "Answer: X" in CITATION_SYSTEM
    assert "insufficient" not in CITATION_SYSTEM.lower()
    messages = citation_prompt_messages(_record(), "[E1] evidence")
    assert "[E1] evidence" in messages[1]["content"]
    assert messages[0]["role"] == "system"


def test_parse_fields_requires_exact_final_format_and_valid_labels():
    record = _record()
    raw = "The evidence supports beta [E2] and ignores [E9].\n\nAnswer: B."
    parsed = parse_fields(raw, record, ["c1", "c2"], exact=True)
    assert parsed["choice"] == "B"
    assert parsed["citations"] == [2]
    assert parsed["model_abstention_text"] is False
    relaxed = parse_fields("The answer is B [E1]", record, ["c1"], exact=False)
    assert relaxed["choice"] == "B"
    exact = parse_fields("The answer is B [E1]", record, ["c1"], exact=True)
    assert exact["choice"] == ""
    cannot = parse_fields("Evidence is unrelated [E1].\n\nAnswer: Cannot be determined.", record, ["c1"], exact=False)
    assert cannot["choice"] == ""
    lead = parse_fields("B. beta is supported [E1]", record, ["c1"], exact=False)
    assert lead["choice"] == "B"


def test_gate_requires_citation_and_rejects_model_abstention():
    record = _record()
    answered = gate_outcome("Beta is supported [E2].\n\nAnswer: B.", record, ["c1", "c2"])
    assert answered["answered"] is True
    assert answered["correct"] == 1
    assert answered["reason"] == "answered"

    uncited = gate_outcome("B", record, ["c1"])
    assert uncited["answered"] is False
    assert uncited["reason"] == "missing_citation"

    abstained = gate_outcome("Evidence is weak [E1].\n\nAnswer: Insufficient evidence.", record, ["c1"])
    assert abstained["answered"] is False
    assert abstained["reason"] == "model_abstention"
    assert extract_citation_ids("See [E1] and [E1] plus [E0]", ["c1"]) == [1]

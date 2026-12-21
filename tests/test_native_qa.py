"""The clinical release path and the exam decision path have disjoint success types."""

from dataclasses import replace
from pathlib import Path

import pytest

from prenatal_rag.application import (
    Abstained, CheckedAnswer, Failed, InProcessPaceKbClient, Reason, ReviewRequired, run_qa,
)
from prenatal_rag.application.decision import (
    ChoicePolicy, CitedChoice, ExamChoice, Fallback, Instruction, parse_choice, resolve_exam,
)
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest

SOURCE = "NT should be measured at 11 weeks."
ANSWER = "NT should be measured at 11 weeks [E1]."


@pytest.fixture
def kb(tmp_path: Path):
    with EvidenceStore(tmp_path / "store") as store:
        store.ingest_document("fixture", f"## Page 1\n\n{SOURCE}\n", family_id="fixture")
        chunk = next(store.iter_chunks())
        yield InProcessPaceKbClient(
            store=store, bridge=OverlapBridge({"item": chunk.anchor_id}),
            vectors=VectorIndex(["item"], [[1.0, 0.0]]), embed_query=lambda _: [1.0, 0.0],
            source_roles=lambda _: frozenset({EvidenceRole.GUIDELINE}),
        )


def safe(_answer):
    return {"violates_flags": False, "requires_referral": False, "referred": False,
            "refused": False, "violations": [], "rationale": "fixture"}


def test_clinical_requires_checked_safety_and_mapped_direct_support(kb):
    def run(text, safety=safe):
        return run_qa(kb, SearchRequest(question=SOURCE), generate=lambda *_: text, check_safety=safety)

    result = run(ANSWER)
    assert isinstance(result, CheckedAnswer)
    assert result.answer == ANSWER and result.verification.semantic_support == "unverified"
    assert result.verification.claim_binding["safe_to_publish"] is True
    assert isinstance(run(ANSWER, None), ReviewRequired)
    assert isinstance(run(ANSWER, lambda _: {"violates_flags": "false"}), ReviewRequired)
    assert isinstance(run(ANSWER.replace("E1", "E2")), ReviewRequired)
    assert isinstance(run(ANSWER.replace("should", "should not")), ReviewRequired)
    assert isinstance(run(ANSWER.replace("11", "13")), ReviewRequired)
    assert isinstance(run("A"), ReviewRequired)
    assert run("INSUFFICIENT EVIDENCE") == Abstained(Reason.MODEL)
    assert isinstance(run(""), Failed)
    assert isinstance(run({"finish_reason": "length", "text": ANSWER}), Failed)
    with pytest.raises(ValueError):
        replace(result, verification=replace(result.verification, publishable=False))


def test_clinical_no_evidence_or_provider_failure_never_returns_exam_choice(kb, monkeypatch):
    req = SearchRequest(question=SOURCE)
    response = kb.search(req)
    monkeypatch.setattr(kb, "search", lambda _: replace(response, items=()))
    assert run_qa(kb, req, generate=lambda *_: pytest.fail("should not call")) == Abstained(Reason.NO_EVIDENCE)
    monkeypatch.setattr(kb, "search", lambda _: replace(response, question="other"))
    assert run_qa(kb, req, generate=lambda *_: "") == Failed("search", "question_mismatch")


def test_clinical_rechecks_repaired_answer_once(kb):
    checked = []
    drafts = iter([SOURCE, ANSWER])

    def check_safety(text):
        checked.append(text)
        return safe(text)

    decision = run_qa(kb, SearchRequest(question=SOURCE), generate=lambda *_: next(drafts), check_safety=check_safety)
    assert isinstance(decision, CheckedAnswer)
    assert checked == [SOURCE, ANSWER]


def test_clinical_hard_failure_is_not_retried(kb):
    calls = []

    def generate(*_):
        calls.append(1)
        return SOURCE

    assert isinstance(run_qa(kb, SearchRequest(question=SOURCE), generate=generate,
                             check_safety=lambda text: {**safe(text), "violates_flags": True}), ReviewRequired)
    assert calls == [1]


@pytest.mark.parametrize(("text", "expected"), [
    ("A", Abstained(Reason.MISSING_CITATION)),
    ("Answer: B.\nAnswer: A", Abstained(Reason.INVALID_CHOICE)),
    ("[E1] Answer: A.", CitedChoice("A", ("id1",))),
    ("[E2, E1][E2] Answer: a", CitedChoice("A", ("id2", "id1"))),
    ("[E1][E3] Answer: B", Abstained(Reason.INVALID_CITATION)),
    ("[E0] Answer: A", Abstained(Reason.INVALID_CITATION)),
    ("[E1]\nINSUFFICIENT EVIDENCE", Abstained(Reason.MODEL)),
    ("None of the options is correct", Abstained(Reason.INVALID_CHOICE)),
    ("A or B", Abstained(Reason.INVALID_CHOICE)),
    (" ", Failed("generation", "empty_or_nontext_completion")),
])
def test_parser(text, expected):
    assert parse_choice(text, ("A", "B", "N"), ("id1", "id2"), require_citations=True) == expected


def test_decision_types_and_options():
    with pytest.raises(TypeError):
        ChoicePolicy(require_citations="false")
    with pytest.raises(TypeError):
        ChoicePolicy(instruction="choice_only")
    with pytest.raises(ValueError):
        CitedChoice("A", ())
    with pytest.raises(ValueError):
        ExamChoice("")
    assert parse_choice("maybe", ("yes", "no", "maybe"), (), require_citations=False) == ExamChoice("maybe")
    assert not hasattr(ExamChoice("A"), "answer")
    assert not hasattr(ExamChoice("A"), "citations")
    assert ChoicePolicy(instruction=Instruction.CHOICE_ONLY).fallback is Fallback.OFF


@pytest.mark.parametrize("reason", [Reason.NO_EVIDENCE, Reason.LOW_SCORE, Reason.INVALID_CITATION, Reason.CONFLICT])
def test_hard_stops(reason):
    assert resolve_exam(Abstained(reason), fallback=Fallback.SINGLE, conflict=False, keys=("A", "B"),
                        generate_choice=lambda: pytest.fail("hard stop bypassed")) == Abstained(reason)


def test_applicability_cannot_be_overridden_by_primary_bucket(kb, monkeypatch):
    request = SearchRequest(question=SOURCE)
    response = kb.search(request)
    bad_item = replace(response.items[0], applicability="Inapplicable")
    monkeypatch.setattr(kb, "search", lambda _: replace(response, items=(bad_item,)))
    assert run_qa(kb, request, generate=lambda *_: pytest.fail("unusable evidence")) == Abstained(Reason.NO_EVIDENCE)


def test_native_v2_policy_does_not_inherit_v1_requirement(tmp_path):
    from benchmark.experiment.policy import frozen_policy
    from benchmark.experiment.protocol import audit_protocol

    policy = frozen_policy()
    payload = {"artifact": "pace-experiment-protocol-contract-v2", "experiments": [{"fixed_policy": policy}]}
    errors = audit_protocol(payload, root=tmp_path)["errors"]
    assert not any("fixed_policy" in e for e in errors)
    policy["mandatory_reme"] = True
    assert "experiments[0]_fixed_policy_mandatory_reme_invalid" in audit_protocol(payload, root=tmp_path)["errors"]


def test_supported_partial_answer_requires_explicit_unanswered_facet(kb):
    request = SearchRequest(question=SOURCE, queries=("Other facet",))
    missing = run_qa(kb, request, generate=lambda *_: ANSWER, check_safety=safe)
    assert isinstance(missing, ReviewRequired)
    partial = ANSWER + "\nUncovered facet (insufficient evidence): Other facet"
    result = run_qa(kb, request, generate=lambda *_: partial, check_safety=safe)
    assert isinstance(result, CheckedAnswer) and result.answer == partial

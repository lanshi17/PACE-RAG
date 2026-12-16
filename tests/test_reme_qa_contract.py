import asyncio
from typing import Any

import pytest
from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence.selection import EvidenceBucket
from prenatal_rag.service.contracts import Coverage, SearchRequest, SearchResponse, VerifyResponse
from reme_pace_adapter import qa


def test_default_entrypoint_requires_reme_and_legacy_factory_fails_closed(monkeypatch) -> None:
    assert qa.run_qa.__name__ == "run_qa"
    assert qa.run_qa.__doc__ and "real ReMe" in qa.run_qa.__doc__
    with pytest.raises(RuntimeError, match="does not invoke ReMe"):
        qa.create_answer_workflow(object())

    def unavailable(**kwargs):
        raise ImportError("ReMe SDK unavailable")

    monkeypatch.setattr(qa, "create_reme_compaction_step", unavailable)

    async def generate(_messages):
        raise AssertionError("generation must not run without ReMe")

    with pytest.raises(ImportError, match="ReMe SDK unavailable"):
        asyncio.run(qa.run_qa(
            object(), SearchRequest(question="Question?"), history=(), source_refs={}, recover_source=lambda ref: "",
            eligible_tool_names=(), decision_model=object(), token_counter=lambda messages: 1,
            max_input_tokens=100, generate=generate,
        ))


class _Client:
    def __init__(self) -> None:
        self.item = EvidencePackageItem(
            index=1,
            anchor_id="1",
            source_id="Guide-A",
            bucket=EvidenceBucket.PRIMARY_SUPPORT.value,
            role_status="reviewed_verified",
            applicability=Applicability.APPLICABLE.value,
            roles=("guideline",),
            version_status="current_verified",
            version_basis="fixture",
            comparison_group=None,
            comparison_side=None,
            supersedes=None,
            clause_id=None,
            selection_step=1,
            text="CRL should be 45-84 mm.",
            text_sha256="fixture",
            line="[E1] CRL should be 45-84 mm.",
            line_tokens=8,
            evidence_level="level_1",
        )

    def search(self, request: SearchRequest) -> SearchResponse:
        return SearchResponse(
            question=request.question,
            items=(self.item,),
            coverage=Coverage(facets=("CRL range",)),
            budget={"k": 1, "token_budget": 8192},
            trace=({"stage": "facet_evidence_attribution", "facet_evidence_indices": {"CRL range": [1]}},),
            fingerprint="fixture",
            evidence_block=self.item.line,
        )

    def verify(self, request: Any) -> VerifyResponse:
        return VerifyResponse(
            citations={"status": "mapped"},
            version={"status": "no_superseded_citations"},
            safety={"status": "safety_checked", "safety_passed": True, "review_required": False},
            publishable=True,
            claim_binding={"safe_to_publish": True},
        )


def test_run_qa_with_reme_uses_compacted_messages_and_pace_gate(monkeypatch) -> None:
    async def fake_compact_history(**kwargs):
        return [{"role": "system", "content": [{"type": "text", "text": "system"}]}]

    monkeypatch.setattr(qa, "create_reme_compaction_step", lambda **kwargs: object())
    monkeypatch.setattr(qa, "compact_history", fake_compact_history)

    async def generate(messages):
        assert messages[-1]["id"] == "pace-protected-current-evidence"
        assert "[E1] CRL should be 45-84 mm." in messages[-1]["content"][0]["text"]
        return {"text": "The CRL range is 45-84 mm [E1].", "finish_reason": "stop", "status": "completed"}

    result = asyncio.run(
        qa.run_qa_with_reme(
            _Client(),
            SearchRequest(question="What is the CRL range?", k=1),
            history=(),
            source_refs={},
            recover_source=lambda ref: "",
            eligible_tool_names=(),
            decision_model=object(),
            token_counter=lambda messages: 1,
            max_input_tokens=100,
            generate=generate,
        )
    )
    assert result.published is True
    serialized = result.as_dict()
    assert serialized["gate"]["reason"] == "pace_gates_passed"
    assert serialized["gate"]["verify"]["semantic_support"] == "unverified"
    assert serialized["search"]["items"][0]["anchor_id"] == "1"
    assert serialized["messages"][-1]["id"] == "pace-protected-current-evidence"
    serialized["messages"][-1]["content"][0]["text"] = "mutated copy"
    assert result.messages[-1]["content"][0]["text"] != "mutated copy"
    assert serialized["compaction"] == {}


def test_mutating_generation_input_stops_before_verification(monkeypatch) -> None:
    async def fake_compact_history(**kwargs):
        return kwargs["history"]

    monkeypatch.setattr(qa, "create_reme_compaction_step", lambda **kwargs: object())
    monkeypatch.setattr(qa, "compact_history", fake_compact_history)
    client = _Client()
    monkeypatch.setattr(client, "verify", lambda request: pytest.fail("must not verify altered messages"))

    async def generate(messages):
        messages[-1]["content"][0]["text"] = "altered evidence"
        return "The CRL range is 45-84 mm [E1]."

    with pytest.raises(ValueError, match="generation input was modified"):
        asyncio.run(qa.run_qa(
            client, SearchRequest(question="What is the CRL range?", k=1),
            history=(), source_refs={}, recover_source=lambda ref: "", eligible_tool_names=(),
            decision_model=object(), token_counter=lambda messages: 1, max_input_tokens=100,
            generate=generate,
        ))


@pytest.mark.parametrize("invalid_answer", [{"unexpected": "value"}, ["partial"], 42, True])
def test_nontext_generation_never_reaches_verify(monkeypatch, invalid_answer) -> None:
    async def compact(**kwargs):
        return kwargs["history"]

    monkeypatch.setattr(qa, "create_reme_compaction_step", lambda **kwargs: object())
    monkeypatch.setattr(qa, "compact_history", compact)
    client = _Client()
    monkeypatch.setattr(client, "verify", lambda request: pytest.fail("nontext output reached verify"))

    async def generate(messages):
        return {"text": invalid_answer, "status": "completed"}

    with pytest.raises(ValueError, match="answer must be text"):
        asyncio.run(qa.run_qa(
            client, SearchRequest(question="What is the CRL range?", k=1),
            history=(), source_refs={}, recover_source=lambda ref: "", eligible_tool_names=(),
            decision_model=object(), token_counter=lambda messages: 1, max_input_tokens=100,
            generate=generate,
        ))


@pytest.mark.parametrize("outcome", [
    {"text": "Partial [E1]", "finish_reason": "length"},
    {"text": "Partial [E1]", "finish_reason": "max_output_tokens"},
    {"text": "Partial [E1]", "status": "incomplete"},
    {"text": "Partial [E1]", "finish_reason": None},
])
def test_incomplete_generation_never_reaches_verify(monkeypatch, outcome) -> None:
    async def compact(**kwargs):
        return kwargs["history"]

    monkeypatch.setattr(qa, "create_reme_compaction_step", lambda **kwargs: object())
    monkeypatch.setattr(qa, "compact_history", compact)
    client = _Client()
    monkeypatch.setattr(client, "verify", lambda request: pytest.fail("incomplete output reached verify"))

    async def generate(messages):
        return outcome

    with pytest.raises(ValueError, match="generation.*incomplete"):
        asyncio.run(qa.run_qa(
            client, SearchRequest(question="What is the CRL range?", k=1),
            history=(), source_refs={}, recover_source=lambda ref: "", eligible_tool_names=(),
            decision_model=object(), token_counter=lambda messages: 1, max_input_tokens=100,
            generate=generate,
        ))

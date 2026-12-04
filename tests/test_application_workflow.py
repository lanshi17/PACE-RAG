import pytest

from prenatal_rag.application.answer import AnswerWorkflow
from prenatal_rag.service.contracts import SearchRequest, SearchResponse, VerifyResponse, Coverage


class FakeKb:
    def __init__(self):
        self.verified_items = None

    def search(self, request):
        return SearchResponse(
            question=request.question,
            items=(),
            coverage=Coverage(facets=(request.question,)),
            budget={}, trace=(), fingerprint="fp",
        )

    def verify(self, request):
        self.verified_items = request.items
        return VerifyResponse(
            citations={"status": "mapped"}, version={"status": "no_superseded_citations"},
            safety={"status": "safety_checked", "safety_passed": True, "review_required": False}, publishable=True,
            claim_binding={"safe_to_publish": True},
        )

    def read(self, anchor_id):
        raise AssertionError("not used")


def test_application_workflow_keeps_retrieval_and_generation_separate():
    kb = FakeKb()
    optimized_responses = []

    def optimize_context(response):
        optimized_responses.append(response)
        return response

    workflow = AnswerWorkflow(
        kb,
        optimize_context=optimize_context,
        render_prompt=lambda response: ("sys", response.question),
        publication_check=lambda _answer, _response: None,
    )
    result = workflow.run(SearchRequest(question="What is NT?"), generate=lambda s, u: "NT answer")
    assert result.answer == "NT answer"
    assert result.published is True
    assert kb.verified_items is optimized_responses[0].items


def test_application_workflow_rejects_truthy_non_boolean_verdicts():
    kb = FakeKb()
    workflow = AnswerWorkflow(
        kb, optimize_context=lambda response: response,
        render_prompt=lambda response: ("sys", response.question),
        publication_check=lambda _answer, _response: None,
    )
    for publishable, safe in (("false", True), (True, "false"), (1, True), (True, 1)):
        kb.verify = lambda request: VerifyResponse(
            citations={}, version={}, safety={}, publishable=publishable,
            claim_binding={"safe_to_publish": safe},
        )
        result = workflow.run(SearchRequest(question="What is NT?"), generate=lambda s, u: "answer")
        assert result.published is False


@pytest.mark.parametrize("generation", [
    {"text": "partial", "finish_reason": "length"},
    {"text": "partial", "status": "incomplete"},
    {"text": {"unexpected": "value"}, "status": "completed"},
])
def test_application_workflow_rejects_invalid_generation_before_verify(generation):
    kb = FakeKb()
    workflow = AnswerWorkflow(
        kb, optimize_context=lambda response: response,
        render_prompt=lambda response: ("sys", response.question),
        publication_check=lambda _answer, _response: None,
    )
    with pytest.raises(ValueError):
        workflow.run(SearchRequest(question="What is NT?"), generate=lambda s, u: generation)
    assert kb.verified_items is None

"""Offline integration check of polarity triage at the PACE publication gate."""

from pathlib import Path

import pytest

from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest
from reme_pace_adapter.client import InProcessPaceKbClient
from reme_pace_adapter.gate import verify_and_decide


@pytest.mark.parametrize(
    ("source", "answer", "expected_published"),
    [
        ("NT should be measured at 11 weeks.", "NT should not be measured at 11 weeks [E1].", False),
        ("NT should not be measured at 11 weeks.", "NT should be measured at 11 weeks [E1].", False),
        ("NT should be measured but not at 11 weeks.", "NT should be measured at 11 weeks [E1].", False),
        ("NT should be measured at 11 weeks.", "NT should be measured but not at 11 weeks [E1].", False),
        ("NT应在11周测量。", "NT应测量，但不在11周进行 [E1]。", False),
        ("NT应测量，但不在11周进行。", "NT应在11周测量 [E1]。", False),
        ("NT should be measured during week 11.", "NT should be measured, but not during week 11 [E1].", False),
        ("NT should be measured, but not during week 11.", "NT should be measured during week 11 [E1].", False),
        ("NT should be measured in the 11th week.", "NT should not be measured in the 11th week [E1].", False),
        ("NT应在第11周测量。", "NT应测量，但不在第11周进行 [E1]。", False),
        ("NT应测量，但不在第11周进行。", "NT应在第11周测量 [E1]。", False),
        ("NT should be measured at 11+0 weeks.", "NT should be measured, but not at 11+0 weeks [E1].", False),
        ("NT should be measured, but not at 11+0 weeks.", "NT should be measured at 11+0 weeks [E1].", False),
        ("NT should be measured at 11 weeks.", "NT should be measured at 11 weeks [E1].", True),
        ("NT should not be measured at 11 weeks.", "NT should not be measured at 11 weeks [E1].", True),
        ("NT should be measured but not at 11 weeks.", "NT should be measured but not at 11 weeks [E1].", True),
        (
            "AC测量时肾脏不可见，脊柱优选在3点或9点钟位置。",
            "AC测量时肾脏不可见，脊柱优选在3点或9点钟位置 [E1]。",
            True,
        ),
        ("NT应测量，但不在第11周进行。", "NT应测量，但不在第11周进行 [E1]。", True),
        ("NT should not be measured until 11 weeks.", "NT should not be measured until 11 weeks [E1].", True),
    ],
)
def test_polarity_passes_through_real_verification_and_gate(
    tmp_path: Path, source: str, answer: str, expected_published: bool
) -> None:
    with EvidenceStore(tmp_path / "store") as store:
        store.ingest_document("fixture", f"## Page 1\n\n{source}\n", family_id="fixture")
        chunk = next(store.iter_chunks())
        client = InProcessPaceKbClient(
            store=store,
            bridge=OverlapBridge({"projection": chunk.anchor_id}).bind(store),
            vectors=VectorIndex(["projection"], [[1.0, 0.0]]),
            embed_query=lambda _: [1.0, 0.0],
            source_roles=lambda _: frozenset({EvidenceRole.GUIDELINE}),
        )
        response = client.search(SearchRequest(question=source, k=1))
        decision = verify_and_decide(client, answer=answer, search_response=response, safety_required=False)

        assert decision.verdict.citations["status"] == "mapped"
        assert decision.verdict.semantic_support == "unverified"
        assert decision.published is expected_published
        assert decision.verdict.claim_binding["summary"]["n_possible_polarity_conflicts"] == (
            0 if expected_published else 1
        )
        if not expected_published:
            assert decision.reason == "claim_binding:review_required"

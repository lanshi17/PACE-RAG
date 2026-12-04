"""Run with a local ReMe SDK environment; no provider or network access."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from reme.components.as_decision_model import BaseAsDecisionModel
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.retrieval import OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest
from reme_pace_adapter.client import InProcessPaceKbClient
from reme_pace_adapter.history_archive import SQLiteHistoryArchive
from reme_pace_adapter.history_compaction import ReMeCompactionError, compact_history, create_reme_compaction_step
from reme_pace_adapter.qa import run_qa


class LocalDecisionModel(BaseAsDecisionModel):
    async def __call__(self, state, questions):
        return SimpleNamespace(
            content={key: SimpleNamespace(type="binary_answer", probability=0.01) for key in questions},
            usage=None,
        )


def count(messages):
    return len(json.dumps(messages, ensure_ascii=False))


async def main():
    history = [
        {"role": "user", "content": [{"type": "text", "text": "Prior task"}]},
        {"role": "assistant", "content": [
            {"type": "tool_call", "id": "old", "name": "read_file", "input": "{}", "state": "finished"},
            {"type": "tool_result", "id": "old", "name": "read_file", "output": "HEAD" + "x" * 3000 + "TAIL", "state": "success"},
        ]},
        *[{"role": "user", "content": [{"type": "text", "text": f"Recent {i}"}]} for i in range(7)],
    ]
    original = deepcopy(history)
    step = create_reme_compaction_step(decision_model=LocalDecisionModel(), token_counter=count)
    output = await compact_history(
        step=step, history=history, question="What does the evidence say?",
        evidence_block="[E1] Exact clinical evidence.", source_refs={"old": "archive/old"},
        recover_source=lambda ref: original[1]["content"][1]["output"] if ref == "archive/old" else None,
        eligible_tool_names=["read_file"], max_output_tokens=1800, token_counter=count, preview_chars=80,
    )
    assert history == original
    assert output[1]["content"][1]["output"].startswith("HEAD")
    assert "TAIL" in output[1]["content"][1]["output"]
    assert "archive/old" in output[1]["content"][1]["output"]
    assert output[0] == original[0] and output[2:] == original[2:]
    print("Real ReMe CompactContextStep: offline recoverable preview passed")

    with TemporaryDirectory() as directory:
        store = EvidenceStore(Path(directory) / "store")
        archive_path = Path(directory) / "history.sqlite3"
        with SQLiteHistoryArchive(archive_path) as writer:
            reference = writer.store(original[1]["content"][1]["output"])
        archive = SQLiteHistoryArchive(archive_path)
        try:
            store.ingest_document(
                "Guide-A",
                "## Page 1\n\nFor standardized NT screening the crown-rump length should be 45-84 mm.\n",
                family_id="Guide-A",
                page1_doi="10.0000/guide-a",
            )
            chunks = tuple(store.iter_chunks())
            keys = tuple(f"projection-{chunk.anchor_id}" for chunk in chunks)
            inner = InProcessPaceKbClient(
                store=store,
                bridge=OverlapBridge({key: chunk.anchor_id for key, chunk in zip(keys, chunks, strict=True)}),
                vectors=VectorIndex(keys, [[1.0, 0.0] for _ in chunks]),
                embed_query=lambda _query: [1.0, 0.0],
                source_roles=lambda _source: frozenset({EvidenceRole.GUIDELINE}),
            )

            class RecordingClient:
                def search(self, request):
                    return inner.search(request)

                def verify(self, request):
                    self.verified_items = tuple(request.items)
                    return inner.verify(request)

            client = RecordingClient()
            generated = []

            async def generate(messages):
                generated.append(deepcopy(messages))
                return "The CRL range is 45-84 mm [E1]."

            result = await run_qa(
                client, SearchRequest(question="What is the CRL range for NT screening?", k=1, token_budget=2048),
                history=history, source_refs={"old": reference}, eligible_tool_names=["read_file"],
                recover_source=archive.recover,
                decision_model=LocalDecisionModel(), token_counter=count, max_input_tokens=2500,
                generate=generate, safety_required=False,
            )
            assert result.published, result.decision
            assert result.compaction["schema_version"] == 2
            assert result.compaction["budget_met"] is True
            assert isinstance(result.compaction["decisions"], list)
            assert result.messages == generated[0]
            assert count(result.messages) <= 2500
            assert "45-84 mm" in result.messages[-1]["content"][0]["text"]
            assert client.verified_items == result.search.items
            assert f"Recover from: {reference}" in result.messages[2]["content"][1]["output"]
            assert archive.recover(reference) == original[1]["content"][1]["output"]
            assert history == original

            async def generate_wrong(_messages):
                return "The CRL range is 99 mm [E1]."

            incorrect = await run_qa(
                client, SearchRequest(question="What is the CRL range for NT screening?", k=1, token_budget=2048),
                history=history, source_refs={"old": reference}, eligible_tool_names=["read_file"],
                recover_source=archive.recover,
                decision_model=LocalDecisionModel(), token_counter=count, max_input_tokens=2500,
                generate=generate_wrong, safety_required=False,
            )
            assert not incorrect.published
            assert incorrect.decision.reason == "claim_binding:numeric_or_boundary_support_gap"

            async def forbidden_generate(_messages):
                raise AssertionError("generation must not run if the input budget cannot be met")

            try:
                await run_qa(
                    client, SearchRequest(question="What is the CRL range for NT screening?", k=1, token_budget=2048),
                    history=history, source_refs={"old": reference}, eligible_tool_names=["read_file"],
                    recover_source=lambda ref: "wrong content",
                    decision_model=LocalDecisionModel(), token_counter=count, max_input_tokens=2500,
                    generate=forbidden_generate, safety_required=False,
                )
            except ReMeCompactionError as exc:
                assert "differs from original" in str(exc)
            else:
                raise AssertionError("invalid recovery must stop before generation")

            try:
                await run_qa(
                    client, SearchRequest(question="What is the CRL range for NT screening?", k=1, token_budget=2048),
                    history=history, source_refs={"old": reference}, eligible_tool_names=["read_file"],
                    recover_source=archive.recover,
                    decision_model=LocalDecisionModel(), token_counter=count, max_input_tokens=1,
                    generate=forbidden_generate, safety_required=False,
                )
            except ReMeCompactionError:
                pass
            else:
                raise AssertionError("budget failure must stop before generation")
            print("Real ReMe + in-process PACE QA and citation verification: passed")
        finally:
            archive.close()
            store.close()


if __name__ == "__main__":
    asyncio.run(main())

from __future__ import annotations

from pathlib import Path

from prenatal_rag.evidence_store.store import EvidenceStore


def _store(tmp_path: Path, body: str) -> EvidenceStore:
    store = EvidenceStore(tmp_path / "store")
    store.ingest_document(
        "Fragment-Guide",
        f"## Page 1\n\n{body}\n",
        family_id="Fragment-Guide",
        page1_doi="10.0000/fragment-guide",
    )
    return store


def test_fragment_offsets_map_exactly_to_truth_store_source(tmp_path: Path) -> None:
    from prenatal_rag.evidence.fragmentation import fragment_anchor

    store = _store(
        tmp_path,
        "The first sentence describes a detailed fetal examination. "
        "A second sentence explains how the image is assessed.\n\n"
        "A separate paragraph gives the follow-up recommendation.",
    )
    chunk = next(store.iter_chunks())
    source_text = store.load_text(chunk.source_id)

    fragments = fragment_anchor(chunk, max_tokens=10)

    assert len(fragments) > 1
    for index, fragment in enumerate(fragments):
        assert fragment["fragment_id"] == f"{chunk.anchor_id}:{index}"
        assert fragment["anchor_id"] == chunk.anchor_id
        assert fragment["source_id"] == chunk.source_id
        assert chunk.char_start <= fragment["char_start"] < fragment["char_end"] <= chunk.char_end
        assert source_text[fragment["char_start"] : fragment["char_end"]] == fragment["text"]


def test_fragmenter_keeps_oversized_single_sentence_intact(tmp_path: Path) -> None:
    from prenatal_rag.evidence.fragmentation import fragment_anchor

    body = "This unusually long sentence contains many words and cannot be split without changing its original wording or citation span."
    store = _store(tmp_path, body)
    chunk = next(store.iter_chunks())

    fragments = fragment_anchor(chunk, max_tokens=3)

    assert len(fragments) == 1
    assert fragments[0]["text"].strip() == chunk.text.strip()

"""Read one truth-store anchor through the KB service boundary."""

from __future__ import annotations

from prenatal_rag.evidence_store.store import EvidenceStore
from prenatal_rag.service.contracts import ReadResponse

__all__ = ["read_anchor"]


def read_anchor(store: EvidenceStore, anchor_id: int) -> ReadResponse:
    """Return the authoritative chunk text and its citation coordinates."""
    conn = store._conn  # noqa: SLF001 - read-only service view
    if conn is None:
        raise RuntimeError("evidence store is closed")
    row = conn.execute(
        "SELECT a.anchor_id, a.source_id, a.page_start, a.page_end,"
        " a.char_start, a.char_end, a.text_sha256, t.text"
        " FROM evidence_anchors a JOIN chunk_texts t ON t.anchor_id = a.anchor_id"
        " WHERE a.anchor_id = ? AND a.kind = 'chunk'",
        (int(anchor_id),),
    ).fetchone()
    if row is None:
        raise KeyError(f"unknown chunk anchor: {anchor_id}")
    return ReadResponse(
        anchor_id=int(row["anchor_id"]),
        source_id=str(row["source_id"]),
        page_start=int(row["page_start"]),
        page_end=int(row["page_end"]),
        char_start=int(row["char_start"]),
        char_end=int(row["char_end"]),
        text_sha256=str(row["text_sha256"]),
        text=str(row["text"]),
    )

"""Sentence-aware evidence fragments with exact truth-store source offsets."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from prenatal_rag.evidence.joint_selection import count_text_tokens
from prenatal_rag.evidence_store.store import Chunk

__all__ = ["fragment_anchor"]

_PARAGRAPH_SEPARATOR_RE = re.compile(r"\n\s*\n")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


def _sentence_ranges(text: str) -> Iterator[tuple[int, int]]:
    """Yield nonempty sentence-like source ranges in original text order."""

    paragraph_ranges: list[tuple[int, int]] = []
    cursor = 0
    for separator in _PARAGRAPH_SEPARATOR_RE.finditer(text):
        paragraph_ranges.append((cursor, separator.start()))
        cursor = separator.end()
    paragraph_ranges.append((cursor, len(text)))

    for paragraph_start, paragraph_end in paragraph_ranges:
        start, end = paragraph_start, paragraph_end
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if start >= end:
            continue
        cursor = start
        for boundary in _SENTENCE_RE.finditer(text, start, end):
            if cursor < boundary.start():
                yield cursor, boundary.start()
            cursor = boundary.end()
        if cursor < end:
            yield cursor, end


def fragment_anchor(chunk: Chunk, *, max_tokens: int = 900) -> list[dict[str, Any]]:
    """Split a truth-store chunk while retaining exact source character spans.

    Sentence boundaries are preferred. A single sentence longer than the cap
    remains intact, so the fragmenter never truncates evidence. Every returned
    ``text`` is byte-for-byte the corresponding slice of the normalized source
    document identified by ``char_start`` and ``char_end``.
    """

    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    text = str(chunk.text)
    ranges = list(_sentence_ranges(text))
    if not ranges and text:
        ranges = [(0, len(text))]

    grouped: list[tuple[int, int]] = []
    current_start: int | None = None
    current_end: int | None = None
    for start, end in ranges:
        if current_start is None or current_end is None:
            current_start, current_end = start, end
            continue
        combined_end = end
        if count_text_tokens(text[current_start:combined_end]) > max_tokens:
            grouped.append((current_start, current_end))
            current_start, current_end = start, end
        else:
            current_end = combined_end
    if current_start is not None and current_end is not None:
        grouped.append((current_start, current_end))

    fragments: list[dict[str, Any]] = []
    for index, (start, end) in enumerate(grouped):
        body = text[start:end]
        if not body.strip():
            continue
        fragments.append(
            {
                "fragment_id": f"{chunk.anchor_id}:{index}",
                "fragment_index": index,
                "anchor_id": int(chunk.anchor_id),
                "source_id": str(chunk.source_id),
                "page_start": int(chunk.page_start),
                "page_end": int(chunk.page_end),
                "char_start": int(chunk.char_start) + start,
                "char_end": int(chunk.char_start) + end,
                "text": body,
            }
        )
    return fragments

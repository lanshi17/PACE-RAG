"""Deterministic sentence-aware fragmentation for long evidence chunks.

The fragmenter preserves source identity and source order while making long
retrieval chunks packable under a shared evidence budget. It does not inspect
gold fields or query terms.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from benchmark.pace_research.evidence_budget import evidence_cost

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


def split_evidence_text(text: str, source_id: str, *, max_tokens: int = 1200) -> list[str]:
    """Split paragraphs into deterministic sentence groups under a token cap.

    A single sentence longer than the cap is retained intact so evidence is
    never silently truncated. Empty groups are omitted; original order is
    preserved.
    """
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    units: list[str] = []
    for paragraph in re.split(r"\n\s*\n", str(text)):
        paragraph = paragraph.strip()
        if paragraph:
            units.extend(part.strip() for part in _SENTENCE_RE.split(paragraph) if part.strip())

    fragments: list[str] = []
    current: list[str] = []
    current_cost = 0
    for unit in units:
        cost = evidence_cost(unit, source_id)
        if current and current_cost + cost > max_tokens:
            fragments.append("\n\n".join(current))
            current = []
            current_cost = 0
        current.append(unit)
        current_cost += cost
    if current:
        fragments.append("\n\n".join(current))
    return fragments


def fragment_rows(rows: Sequence[dict], *, max_tokens: int = 1200) -> list[dict]:
    """Expand anchor rows into ordered fragments while retaining provenance."""
    expanded: list[dict] = []
    for row in rows:
        anchor_id = int(row["anchor_id"])
        source_id = str(row["source_id"])
        fragments = split_evidence_text(str(row["text"]), source_id, max_tokens=max_tokens)
        for fragment_index, text in enumerate(fragments):
            expanded.append(
                {
                    **row,
                    "anchor_id": anchor_id,
                    "fragment_id": f"{anchor_id}:{fragment_index}",
                    "fragment_index": fragment_index,
                    "text": text,
                }
            )
    return expanded

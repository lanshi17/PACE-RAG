"""Gold-blind text heuristics for identifying non-evidentiary anchor shapes."""

from __future__ import annotations

import re

__all__ = ["REFERENCE_ONLY_POLICY_VERSION", "is_reference_only_anchor"]

REFERENCE_ONLY_POLICY_VERSION = "pace-anchor-quality-20261127-v2"

_CITATION_LINE = re.compile(r"(?:^|\s)\d+\.\s+[A-ZÀ-ÖØ-Þ][^\n]{8,}")


def is_reference_only_anchor(text: str) -> bool:
    """Return whether an anchor has the shape of a pure bibliography page.

    The rule requires numbered citations within the first three nonempty lines,
    at least 20 numbered entries, and numbered entries on at least 22% of
    nonempty lines.
    It is a conservative text-shape heuristic, not reviewed section metadata
    and not a judgment about the validity of any cited source.
    """

    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    if not lines:
        return False
    body = lines[1:] if lines[0].startswith("# Evidence") else lines
    first_window = " ".join(body[:3])
    first_marker = bool(_CITATION_LINE.search(first_window))
    citation_lines = sum(1 for line in lines if re.match(r"^\d+\.\s+", line))
    if not first_marker or citation_lines < 20:
        return False
    return citation_lines / max(1, len(lines)) >= 0.22

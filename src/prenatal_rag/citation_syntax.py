"""Shared parsing of answer evidence labels."""

import re

CITATION_RE = re.compile(
    r"(?:\[\s*E\s*\d+(?:\s*[,;，、；]\s*(?:E\s*)?\d+)*\s*\]"
    r"|【\s*E\s*\d+(?:\s*[,;，、；]\s*(?:E\s*)?\d+)*\s*】"
    r"|(?<![A-Za-z])E\s*\d+\b)",
    re.IGNORECASE,
)


def extract_citations(answer: str) -> tuple[int, ...]:
    """Return every cited index, including abbreviated labels such as [E1,2]."""
    indices: dict[int, None] = {}
    for match in CITATION_RE.finditer(str(answer or "")):
        for value in re.findall(r"\d+", match.group()):
            indices.setdefault(int(value), None)
    return tuple(indices)

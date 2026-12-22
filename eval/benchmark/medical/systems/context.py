"""Tokenizer-bounded evidence packing for the shared-embedding QA protocol."""

from collections.abc import Callable
from dataclasses import replace
from functools import cache

import tiktoken

from benchmark.medical.retrievers.base import RetrievalHit

EVIDENCE_ENCODING = "o200k_base"


@cache
def evidence_encoder() -> tiktoken.Encoding:
    return tiktoken.get_encoding(EVIDENCE_ENCODING)


def pack_numbered_evidence(
    hits: list[RetrievalHit], budget: int, *, tag: Callable[[RetrievalHit], str] | None = None,
) -> tuple[str, list[RetrievalHit]]:
    """Cap the full rendered block, including numbering, tags and separators."""
    if not hits or budget <= 0:
        return "", []
    lines = []
    spans = []
    end = 0
    for hit in hits:
        if not hit.text.strip():
            continue
        label = f"[E{len(lines) + 1}] "
        if tag is not None:
            label += tag(hit)
        start = end + (2 if lines else 0) + len(label)
        end = start + len(hit.text)
        lines.append(label + hit.text)
        spans.append((start, end, hit))
    if not lines:
        return "", []
    text = "\n\n".join(lines)
    encoding = evidence_encoder()
    tokens = encoding.encode_ordinary(text)
    if len(tokens) <= budget:
        return text, hits if len(spans) == len(hits) else [hit for _, _, hit in spans]

    while True:
        prefix = encoding.decode(tokens[:budget], errors="ignore")
        included = []
        used = 0
        for start, end, hit in spans:
            if end <= len(prefix):
                included.append(hit)
                used = end
                continue
            if (snippet := prefix[start:]).strip():
                included.append(replace(hit, text=snippet))
                used = len(prefix)
            break
        block = prefix[:used]
        # Removing an unfinished label or a partial UTF-8 character can change
        # tokenization at the new end. Check the exact string we will send.
        tokens = encoding.encode_ordinary(block)
        if len(tokens) <= budget:
            return block, included

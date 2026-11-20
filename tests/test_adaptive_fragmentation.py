from __future__ import annotations

from benchmark.pace_research.adaptive_fragmentation import fragment_rows, split_evidence_text


def test_split_preserves_order_and_source_text_without_truncation() -> None:
    text = "First sentence. Second sentence.\n\nThird sentence."

    fragments = split_evidence_text(text, "guide", max_tokens=20)

    assert "First sentence." in fragments[0]
    assert "Third sentence." in fragments[-1]
    assert " ".join(" ".join(fragments).split()) == " ".join(text.split())


def test_fragment_rows_keeps_anchor_and_fragment_provenance() -> None:
    rows = [{"anchor_id": 7, "source_id": "guide", "text": "One. Two. Three."}]

    expanded = fragment_rows(rows, max_tokens=20)

    assert [row["fragment_id"] for row in expanded] == [f"7:{i}" for i in range(len(expanded))]
    assert all(row["anchor_id"] == 7 for row in expanded)
    assert all(row["source_id"] == "guide" for row in expanded)


def test_long_sentence_is_retained_even_when_over_cap() -> None:
    text = "A very long sentence " + ("word " * 2000) + "."

    fragments = split_evidence_text(text, "guide", max_tokens=10)

    assert len(fragments) == 1
    assert fragments[0].startswith("A very long sentence")

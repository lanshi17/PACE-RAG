"""多片段向量政策的映射核验与池构造行为测试（零 API）。"""

from __future__ import annotations

import math
import random
from difflib import SequenceMatcher

import pytest

from benchmark.pace_research.vector_policy import (
    PREFIX_ONLY_CHARS,
    _build_overlap_index,
    _longest_block,
    aggregate_units,
    build_anchor_vectors,
    verify_mapping,
)


def _seg(start: int, n: int) -> str:
    """按全局下标生成确定性字符串:同一下标处字符相同,重叠区间可精确控制。"""
    return "".join(chr(0x4E00 + (k * 97) % 20000) for k in range(start, start + n))


def _check(body: str, anchor: str, *, others: list[tuple[int, str]] | None = None):
    return verify_mapping(
        row_key="r",
        row_sid="doc",
        body=body,
        mapped_anchor=1,
        meta={"anchor": 1, "bridge": "ok", "match_chars": 0},
        anchor_sid="doc",
        same_source=[(1, anchor), *(others or [])],
    )


def test_full_containment_is_verified_with_anchor_span():
    anchor = _seg(0, 300)
    rec = _check(_seg(1000, 50) + anchor, anchor)
    assert rec["status"] == "verified"
    assert rec["match"]["match_type"] == "anchor_in_row"
    assert rec["match"]["anchor_span"] == [0, 300]


def test_partial_overlap_stays_unresolved_but_is_recorded_as_candidate():
    """长共享前缀、后文不同:两侧均未完整覆盖,只能算候选命中,不得核实。"""
    anchor = _seg(0, 600)
    rec = _check(_seg(300, 600), anchor)
    assert rec["status"] == "unresolved"
    assert rec["reason"] == "partial_overlap_unverified"
    assert rec["candidates"][0]["match_type"] == "partial_overlap"
    assert rec["candidates"][0]["anchor_span"] == [300, 600]
    assert rec["candidates"][0]["row_span"] == [0, 300]


@pytest.mark.parametrize(
    ("overlap", "expected"),
    [
        (PREFIX_ONLY_CHARS, "short_partial_overlap"),
        (PREFIX_ONLY_CHARS + 1, "partial_overlap_unverified"),
    ],
)
def test_partial_overlap_threshold_only_limits_candidate_discovery(overlap, expected):
    """PREFIX_ONLY_CHARS 只是候选发现下限;超过它也不再升级为 verified。"""
    anchor = _seg(0, 600)
    rec = _check(_seg(600 - overlap, 600), anchor)
    assert rec["status"] == "unresolved"
    assert rec["reason"] == expected


def test_partial_prefix_then_divergent_remainder_not_verified():
    """反例:行正文为锚点长前缀 + 锚点中没有的后文,保持 unresolved。"""
    anchor = _seg(0, 400)
    row = anchor[:300] + _seg(9000, 100)
    rec = _check(row, anchor)
    assert rec["status"] == "unresolved"
    assert rec["reason"] == "partial_overlap_unverified"


def test_partial_overlap_can_be_verified_by_unique_source_coordinates():
    anchor = _seg(0, 600)
    source = "SOURCE HEADER\n" + _seg(0, 900) + "\nEND"
    start = len("SOURCE HEADER\n")
    row = _seg(300, 600)
    rec = verify_mapping(
        row_key="r",
        row_sid="doc",
        body=row,
        mapped_anchor=1,
        meta={"anchor": 1, "bridge": "ok", "match_chars": 0},
        anchor_sid="doc",
        same_source=[(1, anchor)],
        source_text=source,
        anchor_spans={1: (start, start + len(anchor))},
    )
    assert rec["status"] == "verified"
    assert rec["reason"] == "source_coordinates_verified"
    assert rec["match"]["match_type"] == "partial_overlap_source_coordinate"
    assert rec["match"]["source_span"] == [start + 300, start + 600]


def test_partial_overlap_source_coordinates_reject_wrong_span_and_ambiguous_anchor():
    anchor = _seg(0, 600)
    row = _seg(300, 600)
    wrong_span = verify_mapping(
        row_key="r",
        row_sid="doc",
        body=row,
        mapped_anchor=1,
        meta={"anchor": 1, "bridge": "ok", "match_chars": 0},
        anchor_sid="doc",
        same_source=[(1, anchor)],
        source_text="unrelated source" + anchor,
        anchor_spans={1: (0, len(anchor))},
    )
    assert wrong_span["status"] == "unresolved"
    assert wrong_span["reason"] == "source_coordinates_unverified"

    source = "HEADER\n" + _seg(0, 900) + "\nEND"
    start = len("HEADER\n")
    ambiguous = verify_mapping(
        row_key="r",
        row_sid="doc",
        body=row,
        mapped_anchor=1,
        meta={"anchor": 1, "bridge": "ok", "match_chars": 0},
        anchor_sid="doc",
        same_source=[(1, anchor), (2, anchor)],
        source_text=source,
        anchor_spans={1: (start, start + len(anchor)), 2: (start, start + len(anchor))},
    )
    assert ambiguous["status"] == "unresolved"
    assert ambiguous["reason"] == "source_coordinate_ambiguous"


def test_partial_overlap_source_coordinates_require_half_anchor_and_row_coverage():
    anchor = _seg(0, 600)
    source = "HEADER\n" + _seg(0, 901) + "\nEND"
    start = len("HEADER\n")
    row = _seg(301, 600)  # 299/600 anchor and row coverage.
    rec = verify_mapping(
        row_key="r",
        row_sid="doc",
        body=row,
        mapped_anchor=1,
        meta={"anchor": 1, "bridge": "ok", "match_chars": 0},
        anchor_sid="doc",
        same_source=[(1, anchor)],
        source_text=source,
        anchor_spans={1: (start, start + len(anchor))},
    )
    assert rec["status"] == "unresolved"
    assert rec["reason"] == "source_overlap_below_half"


def test_source_coordinates_reject_long_shared_prefix_with_altered_row_suffix():
    anchor = _seg(0, 600)
    source = "HEADER\n" + _seg(0, 900) + "\nEND"
    start = len("HEADER\n")
    row = _seg(300, 300) + _seg(9000, 300)
    rec = verify_mapping(
        row_key="r", row_sid="doc", body=row, mapped_anchor=1,
        meta={"anchor": 1, "bridge": "ok"}, anchor_sid="doc",
        same_source=[(1, anchor)], source_text=source,
        anchor_spans={1: (start, start + len(anchor))},
    )
    assert rec["status"] == "unresolved"
    assert rec["reason"] == "source_coordinates_unverified"


def test_cross_page_source_coordinates_tolerate_page_header_normalization():
    anchor = _seg(0, 600)
    source = "HEADER\n" + _seg(0, 600) + "\n## Page 2\n" + _seg(600, 300) + "\nEND"
    start = len("HEADER\n")
    row = _seg(300, 600)
    rec = verify_mapping(
        row_key="r",
        row_sid="doc",
        body=row,
        mapped_anchor=1,
        meta={"anchor": 1, "bridge": "ok", "match_chars": 0},
        anchor_sid="doc",
        same_source=[(1, anchor)],
        source_text=source,
        anchor_spans={1: (start, start + len(anchor))},
    )
    assert rec["status"] == "verified"
    assert rec["match"]["source_row_similarity"] > 0.95


def test_high_anchor_coverage_exception_accepts_merged_page_row():
    previous = _seg(9_000, 1_000)
    anchor = _seg(0, 600)
    separator = _seg(15_000, 100)
    # The mapped row merges the tail of one anchor, intervening source text,
    # and most of the next anchor. Their unique source spans jointly explain
    # over 90% of the row, while each individual row coverage is below 50%.
    source = "HEADER\n" + previous + separator + anchor + "TAIL"
    prefix_len = len("HEADER\n")
    spans = {
        1: (prefix_len, prefix_len + len(previous)),
        2: (
            prefix_len + len(previous) + len(separator),
            prefix_len + len(previous) + len(separator) + len(anchor),
        ),
    }
    row = previous[480:] + separator + anchor[:580]
    rec = verify_mapping(
        row_key="r",
        row_sid="doc",
        body=row,
        mapped_anchor=2,
        meta={"anchor": 2, "bridge": "ok", "match_chars": 0},
        anchor_sid="doc",
        same_source=[(1, previous), (2, anchor)],
        source_text=source,
        anchor_spans=spans,
    )
    assert rec["status"] == "verified"
    assert rec["match"]["anchor_coverage"] > 0.9
    assert rec["match"]["row_coverage"] < 0.5


@pytest.mark.parametrize("offset", range(16))
def test_sparse_overlap_index_matches_exhaustive_candidate_discovery(offset: int):
    anchor = _seg(0, 700)
    body = _seg(240 + offset, 300) + _seg(12_000 + offset, 300)
    source_anchors = [(1, anchor), (2, _seg(3_000, 700))]
    common = {
        "row_key": "r",
        "row_sid": "doc",
        "body": body,
        "mapped_anchor": 1,
        "meta": {"anchor": 1, "bridge": "ok", "match_chars": 0},
        "anchor_sid": "doc",
        "same_source": source_anchors,
    }
    exhaustive = verify_mapping(**common)
    indexed = verify_mapping(
        **common,
        overlap_index=_build_overlap_index(source_anchors),
    )
    assert indexed["status"] == exhaustive["status"] == "unresolved"
    assert indexed["reason"] == exhaustive["reason"] == "partial_overlap_unverified"
    assert [c["anchor_id"] for c in indexed["candidates"]] == [
        c["anchor_id"] for c in exhaustive["candidates"]
    ]


def test_suffix_automaton_matches_exhaustive_longest_block_ties():
    rng = random.Random(20261113)
    cases = [("ababa", "babab"), ("aaaaabaaaa", "aaaacaaaa")]
    for _ in range(500):
        alphabet = "abcde" if rng.random() < 0.5 else "ab"
        left = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 120)))
        right = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 120)))
        cases.append((left, right))
    for left, right in cases:
        match = SequenceMatcher(None, left, right, autojunk=False).find_longest_match(
            0, len(left), 0, len(right)
        )
        expected = (match.a, match.a + match.size, match.b, match.b + match.size)
        assert _longest_block(left, right) == expected


def test_full_row_inside_anchor_still_verified():
    """正例:行正文完整包含于锚点(多片段聚合场景),仍可核实。"""
    anchor = _seg(0, 600)
    rec = _check(_seg(100, 200), anchor)
    assert rec["status"] == "verified"
    assert rec["match"]["match_type"] == "row_in_anchor"


def test_mapped_anchor_tied_with_another_same_source_anchor_is_ambiguous():
    a1 = _seg(0, 300)
    a2 = _seg(300, 300)
    rec = _check(_seg(0, 600), a1, others=[(2, a2)])
    assert rec["status"] == "unresolved"
    assert rec["reason"] == "ambiguous_candidates"


def test_repeated_block_in_row_is_ambiguous_position():
    anchor = _seg(0, 300)
    rec = _check(anchor + _seg(5000, 10) + anchor, anchor)
    assert rec["status"] == "unresolved"
    assert rec["reason"] == "ambiguous_position"


def test_row_from_other_source_is_unresolved():
    anchor = _seg(0, 300)
    rec = verify_mapping(
        row_key="r",
        row_sid="other",
        body=anchor,
        mapped_anchor=1,
        meta={"anchor": 1, "bridge": "ok", "match_chars": 0},
        anchor_sid="doc",
        same_source=[(1, anchor)],
    )
    assert rec["status"] == "unresolved"
    assert rec["reason"] == "source_mismatch"


def _pool(
    rows: dict[str, str],
    vectors: dict[str, list[float]],
    anchor: str,
    *,
    source_text: str | None = None,
    anchor_span: tuple[int, int] | None = None,
):
    records = {k: {"content": body, "full_doc_id": "doc"} for k, body in rows.items()}
    meta = {k: {"anchor": 1, "bridge": "ok", "match_chars": 0} for k in rows}
    return build_anchor_vectors(
        key_to_anchor={k: 1 for k in rows},
        meta=meta,
        records=records,
        vector_of=lambda k: vectors[k],
        anchors=[(1, "doc", anchor)],
        sids={"doc"},
        source_texts={"doc": source_text} if source_text is not None else None,
        anchor_spans={1: anchor_span} if anchor_span is not None else None,
        use_source_coordinates=source_text is not None,
    )


def test_low_pairwise_cosine_keeps_anchor_in_new_pool_but_not_legacy():
    anchor = _seg(0, 300)
    rows = {"r1": anchor + "tail-a", "r2": "head-b" + anchor}
    vectors = {"r1": [1.0, 0.0], "r2": [0.5, math.sqrt(3) / 2]}
    new, legacy, report = _pool(rows, vectors, anchor)
    assert 1 in new
    assert 1 not in legacy
    assert report["anchors"]["1"]["diagnostic_min_pairwise_cos"] == pytest.approx(0.5, abs=1e-4)
    assert report["pool_change"]["added"] == [1]


def test_identical_normalized_rows_are_deduplicated_keeping_smallest_key():
    anchor = _seg(0, 300)
    rows = {"r1": anchor + "tail-a", "r2": anchor + "tail-a", "r3": "head-b" + anchor}
    vectors = {"r1": [1.0, 0.0], "r2": [0.0, 1.0], "r3": [1.0, 0.0]}
    _, _, report = _pool(rows, vectors, anchor)
    entry = report["anchors"]["1"]
    assert entry["dedup_of"] == {"r2": "r1"}
    assert entry["members"] == ["r1", "r3"]


def test_unverified_row_does_not_contribute_to_aggregate():
    anchor = _seg(0, 300)
    rows = {"r1": anchor + "tail-a", "r2": "zzz unrelated text"}
    vectors = {"r1": [1.0, 0.0], "r2": [0.0, 1.0]}
    new, _, report = _pool(rows, vectors, anchor)
    assert new[1] == pytest.approx([1.0, 0.0])
    assert report["anchors"]["1"]["members"] == ["r1"]
    assert report["unresolved_reason_counts"] == {"no_overlap": 1}


def test_source_coordinate_verified_partial_row_contributes_to_new_pool():
    anchor = _seg(0, 600)
    row = _seg(300, 600)
    source = "HEADER\n" + _seg(0, 900) + "\nEND"
    start = len("HEADER\n")
    new, _, report = _pool(
        {"r1": row},
        {"r1": [1.0, 0.0]},
        anchor,
        source_text=source,
        anchor_span=(start, start + len(anchor)),
    )
    assert new[1] == pytest.approx([1.0, 0.0])
    assert report["anchors"]["1"]["members"] == ["r1"]
    assert report["anchors"]["1"]["rows"][0]["reason"] == "source_coordinates_verified"


def test_cancelling_units_raise_with_anchor_id():
    with pytest.raises(ValueError, match="anchor 7"):
        aggregate_units([[1.0, 0.0], [-1.0, 0.0]], anchor_id=7)

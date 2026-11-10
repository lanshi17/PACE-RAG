"""多片段向量政策的映射核验与池构造行为测试（零 API）。"""

from __future__ import annotations

import math

import pytest

from benchmark.pace_research.vector_policy import (
    PREFIX_ONLY_CHARS,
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


def _pool(rows: dict[str, str], vectors: dict[str, list[float]], anchor: str):
    records = {k: {"content": body, "full_doc_id": "doc"} for k, body in rows.items()}
    meta = {k: {"anchor": 1, "bridge": "ok", "match_chars": 0} for k in rows}
    return build_anchor_vectors(
        key_to_anchor={k: 1 for k in rows},
        meta=meta,
        records=records,
        vector_of=lambda k: vectors[k],
        anchors=[(1, "doc", anchor)],
        sids={"doc"},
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


def test_cancelling_units_raise_with_anchor_id():
    with pytest.raises(ValueError, match="anchor 7"):
        aggregate_units([[1.0, 0.0], [-1.0, 0.0]], anchor_id=7)

from __future__ import annotations

import pytest

from benchmark.pace_research.pace_reme_shared_pool_selection import (
    _group_reme_candidates,
    _pack_common_budget,
    _parse_reme_hit,
    run,
)


def _hit(anchor_id: int, body: str, *, start: int, part: str = "") -> dict:
    suffix = f"\n\n[Part {part}]" if part else ""
    return {
        "path": f"digest/anchors/{anchor_id}.md",
        "start_line": start,
        "end_line": start + 5,
        "text": f"# Evidence {anchor_id}\n{suffix}\n\n{body}",
    }


def test_parse_hit_checks_path_header_and_removes_transport_labels() -> None:
    manifest = {11: {"source_id": "guide-a"}}
    parsed = _parse_reme_hit(_hit(11, "direct evidence", start=2, part="1/2"), manifest)

    assert parsed["anchor_id"] == 11
    assert parsed["source_id"] == "guide-a"
    assert parsed["text"] == "direct evidence"
    assert parsed["part"] == (1, 2)

    with pytest.raises(ValueError, match="header disagrees"):
        _parse_reme_hit(
            {"path": "digest/anchors/11.md", "text": "# Evidence 12\nwrong"},
            manifest,
        )


def test_group_reme_fragments_once_and_orders_parts_by_source_position() -> None:
    manifest = {11: {"source_id": "guide-a"}, 12: {"source_id": "guide-b"}}
    hits = [
        _hit(11, "second section", start=100, part="2/2"),
        _hit(12, "another source", start=1),
        _hit(11, "first section", start=10, part="1/2"),
    ]

    grouped = _group_reme_candidates(hits, manifest)

    assert [item["anchor_id"] for item in grouped] == [11, 12]
    assert grouped[0]["text"] == "first section\n\nsecond section"
    assert grouped[0]["retrieval_rank"] == 1
    assert grouped[0]["n_returned_fragments"] == 2
    assert grouped[1]["text"] == "another source"


def test_common_pack_skips_over_budget_hit_and_keeps_later_fitting_hit() -> None:
    packed = _pack_common_budget(
        [
            {"anchor_id": 1, "source_id": "guide-a", "text": "oversized " * 20000},
            {"anchor_id": 2, "source_id": "guide-b", "text": "small evidence"},
        ]
    )

    assert [item["anchor_id"] for item in packed["selected"]] == [2]
    assert packed["skipped"][0]["anchor_id"] == 1
    assert packed["within_budget"] is True


def test_frozen_experiment_runs_on_matching_50_question_set() -> None:
    result = run()

    assert result["question_count"] == 50
    assert set(result["summary"]) == {"ReMe_ordered_pack", "PACE_selector_on_ReMe_pool"}
    assert all(row["systems"]["PACE_selector_on_ReMe_pool"]["within_budget"] for row in result["records"])
    assert result["selection_gold_isolation"]["selector_fields"] == ["question", "question_type"]
    assert all(
        len(row["pace_selector"]["selected_candidates"]) == row["pace_selector"]["n_selected"]
        for row in result["records"]
    )

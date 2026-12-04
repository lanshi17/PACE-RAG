from __future__ import annotations

from pathlib import Path

from benchmark.pace_research.transventricular_evidence_context import (
    DEFAULT_COMPARISON,
    DEFAULT_DATASET,
    DEFAULT_STORE,
    _contains_atrial_threshold,
    build_variant,
)


def test_atrial_threshold_indicator_rejects_unrelated_ten_mm() -> None:
    assert not _contains_atrial_threshold("The cisterna magna should not exceed 10 mm.")
    assert _contains_atrial_threshold("An atrial width ≥ 10 mm should be considered enlarged.")


def test_transventricular_probe_selects_atrial_threshold_under_budget(tmp_path: Path) -> None:
    result = build_variant(
        comparison_path=DEFAULT_COMPARISON,
        dataset_path=DEFAULT_DATASET,
        store_path=DEFAULT_STORE,
        out_path=tmp_path / "comparison.json",
    )

    assert result["external_requests"] == 0
    assert "gold was read after selection" in result["selection_gold_isolation"]
    audit = result["specialized_selection_audit"]["PU-L1-003"]
    assert 513 in audit["added_anchor_ids"]
    assert audit["selected_contains_atrial_threshold"] is False
    assert audit["within_budget"] is True
    assert audit["selector_tokens"] <= 8192

    record = next(row for row in result["records"] if row["question_id"] == "PU-L1-003")
    assert not any(
        _contains_atrial_threshold(item["text"])
        for item in record["pace_selector"]["selected_fragments"]
    )
    assert record["systems"]["PACE_fragmented_expanded_BM25"]["claim_lexical_overlap"] == [1.0] * 5


def test_probe_head_bonus_is_an_offline_experiment(tmp_path: Path) -> None:
    result = build_variant(out_path=tmp_path / "variant.json", probe_head_bonus=0.25)
    audit = result["specialized_selection_audit"]["PU-L1-003"]
    record = next(row for row in result["records"] if row["question_id"] == "PU-L1-003")
    assert audit["selected_contains_atrial_threshold"] is True
    assert any(
        item["anchor_id"] == 513 and _contains_atrial_threshold(item["text"])
        for item in record["pace_selector"]["selected_fragments"]
    )
    assert audit["within_budget"]
    assert record["pace_selector"]["specialized_retrieval"]["probe_head_bonus"] == 0.25
    assert result["external_requests"] == 0

from __future__ import annotations

from benchmark.pace_research.source_alignment_review import build_review


def test_source_alignment_review_confirms_missing_china_source_without_inference_changes():
    result = build_review()

    assert result["status"] == "completed_offline_source_gap_confirmed"
    assert result["external_requests"] == 0
    assert result["inference_inputs_modified"] is False
    assert result["dataset_gold_modified"] is False
    assert result["gold_source_ids"] == ["ISUOG-11-14w-2023"]
    assert result["missing_source"]["source_id"] == "China-screening-2022"
    assert result["missing_source"]["registry_status"] == "unknown"
    assert result["missing_source"]["original_obtained"] is False
    assert result["missing_source"]["present_in_frozen_anchor_inventory"] is False
    assert result["judge_verdict_for_gold_item"]["PACE"]["verdict"] == "expressed_unsupported"
    assert result["judge_verdict_for_gold_item"]["ReMe"]["verdict"] == "wording_difference"

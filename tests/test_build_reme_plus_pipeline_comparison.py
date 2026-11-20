from __future__ import annotations

import json

from benchmark.pace_research.build_reme_plus_pipeline_comparison import build


def test_pipeline_comparison_builder_is_gold_blind_and_preserves_budget(tmp_path) -> None:
    output = tmp_path / "comparison.json"
    payload = build(out_path=output)

    assert payload["status"] == "validated_offline_gold_blind_context_transform"
    assert payload["external_requests"] == 0
    assert payload["question_count"] == 50
    assert output.exists()
    record = next(row for row in payload["records"] if row["question_id"] == "PU-L3-024")
    selector = record["pace_selector"]
    assert selector["budget"]["within_budget"] is True
    assert selector["budget"]["native_preserved"] is True
    assert selector["budget"]["native_anchor_count"] >= 1
    def has_gold_key(value):
        if isinstance(value, dict):
            return any(
                "gold" in str(key).casefold() or has_gold_key(child)
                for key, child in value.items()
            )
        if isinstance(value, list):
            return any(has_gold_key(child) for child in value)
        return False

    assert all(not has_gold_key(row) for row in payload["records"])

from __future__ import annotations

from benchmark.pace_research.reme_plus_current_runtime_replay import replay


def test_current_runtime_replay_preserves_frozen_reme_set_and_order() -> None:
    result = replay()

    assert result["status"] == "passed"
    assert result["question_count"] == 50
    assert result["native_preservation_failure_count"] == 0
    assert result["order_mismatch_count"] == 0
    assert result["fingerprint_mismatch_count"] == 0
    assert result["external_requests"] == 0

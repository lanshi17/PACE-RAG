from __future__ import annotations

from pathlib import Path

from benchmark.pace_research.fragment_rerank_audit import audit


def test_fragment_rerank_audit_replays_frozen_selection_and_makes_no_requests():
    result = audit()
    assert result["status"] == "completed_offline_no_model_requests"
    assert result["external_requests"] == 0
    assert result["question_count"] == 50
    assert result["must_have_count"] == 180
    assert result["changed_question_count"] > 0
    assert result["positive_delta_facets"] > 0
    assert result["overall_mean_facet_coverage_delta"] > 0


def test_fragment_rerank_audit_replays_actual_pace_control_run():
    run = Path(
        "eval/src/benchmark/results/pace_research/paired_framework/"
        "20261115-pace-fragment-rerank-gpt41-control-diagnostic-v5"
    )
    result = audit(run_dir=run)

    assert result["status"] == "completed_offline_no_model_requests"
    assert result["external_requests"] == 0
    assert result["comparison_design"] == "reranked PACE against original PACE control"
    assert result["question_count"] == 3
    assert result["changed_question_count"] == 3

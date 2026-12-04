from __future__ import annotations

from pathlib import Path

from benchmark.pace_research.partial_metric_frontier import build_report


ROOT = Path(__file__).resolve().parents[1]


def test_partial_metric_frontier_records_one_proxy_win_without_sota_overclaim() -> None:
    report = build_report(root=ROOT)
    assert report["status"] == "completed_local_offline_exploration"
    assert report["external_requests"] == 0
    assert report["cross_framework_sota_claim"] is False
    assert report["comparisons"]["gold_source_recall"]["exceeds_reference"] is True
    assert report["comparisons"]["macro_claim_lexical_coverage"]["exceeds_reference"] is False
    assert report["decision"]["production_promotion"] is False

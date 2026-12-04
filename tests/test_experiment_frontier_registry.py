from __future__ import annotations

from benchmark.pace_research.experiment_frontier_registry import build_registry


def test_frontier_registry_keeps_proxy_wins_and_production_closed() -> None:
    registry = build_registry()
    assert registry["status"] == "completed_local_offline_registry"
    assert registry["external_requests"] == 0
    assert registry["frontier"]["cross_framework_exact_source_recall"]["candidate_mean"] == 0.99
    assert registry["decisions"]["retain_rrf_k"] == 60
    assert registry["decisions"]["retain_candidate_limit"] == 8
    assert registry["decisions"]["mandatory_reme"] is True
    assert registry["decisions"]["all_proxy_promotions_blocked"] is True
    assert registry["decisions"]["production_ready"] is False
    assert registry["decisions"]["answer_level_qa_complete"] is False
    assert registry["readiness"]["independent_question_set"]["status"] == "blocked"
    assert registry["readiness"]["protocol_lock"]["status"] == "blocked"
    assert registry["readiness"]["scoring_and_safety_review"]["status"] == "required_pending"
    assert registry["decisions"]["real_reme_sdk_verified"] is False
    assert registry["reme_sdk_runtime"]["reason"] == "reme_sdk_missing_from_local_environment"
    assert registry["decisions"]["independent_holdout_candidate_available"] is False


def test_frontier_registry_retains_depth_eight_after_uncertain_sweep() -> None:
    registry = build_registry()
    depth = registry["rejected_or_retained_variants"]["candidate_depth"]
    assert depth["default_candidate_limit"] == 8
    assert depth["promotion_allowed"] is False
    assert depth["depth16_ci"][0] < 0 < depth["depth16_ci"][1]

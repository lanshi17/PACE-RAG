from __future__ import annotations

from benchmark.pace_research.reme_sdk_runtime_probe import probe


def test_reme_sdk_probe_is_explicit_about_local_availability() -> None:
    result = probe()
    assert result["external_requests"] == 0
    assert result["declared_requirement"] == "reme-ai[decision]==0.4.2.3"
    expected_ready = bool(
        result["installed_distribution_version"] and result["module_importable"]
    )
    assert result["real_reme_integration_executable"] is expected_ready
    assert result["status"] == (
        "passed_local_offline" if expected_ready else "blocked_local_offline"
    )
    assert result["reason"] == (
        None if expected_ready else "reme_sdk_missing_from_local_environment"
    )
    assert result["offline_cache"]["dependency_resolution_complete"] is False
    assert result["offline_cache"]["blocker"] == "cached_dependency_not_installable_offline"

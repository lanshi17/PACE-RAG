from benchmark.pace_research.version_mixed_comparison_probe import run


def test_mixed_comparison_probe_blocks_old_and_mixed_answers() -> None:
    result = run()
    assert result["status"] == "completed_local_offline"
    assert result["external_requests"] == 0
    rows = {row["case"]: row for row in result["rows"]}
    assert rows["old_only"]["version_status"] == "stale_only"
    assert rows["old_only"]["publication_block_reason"] == "version:stale_only"
    for name in ("mixed_old_conclusion", "mixed_explicit_comparison"):
        assert rows[name]["version_status"] == "mixed_comparison"
        assert rows[name]["service_publishable"] is False
        assert rows[name]["publication_block_reason"] == "version:mixed_comparison"

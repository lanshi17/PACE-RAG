from benchmark.pace_research.publication_gate_matrix import run


def test_publication_gate_matrix_has_no_contract_mismatches() -> None:
    result = run()
    assert result["status"] == "passed_local_offline"
    assert result["case_count"] == 100
    assert result["mismatch_count"] == 0
    assert result["by_version"]["unknown_relations"]["published"] > 0
    assert result["by_version"]["mixed_comparison"]["published"] == 0
    assert result["by_version"]["stale_only"]["published"] == 0
    assert result["by_version"]["current_unavailable"]["published"] == 0
    mixed_rows = [
        row for row in result["rows"]
        if row["version"] == "mixed_comparison" and row["citation"] == "mapped" and row["claim_binding_safe"]
    ]
    assert all(row["reason"] == "version:mixed_comparison" for row in mixed_rows)

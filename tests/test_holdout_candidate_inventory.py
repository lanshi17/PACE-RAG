from benchmark.pace_research.holdout_candidate_inventory import build_inventory


def test_inventory_rejects_all_local_candidates_without_promoting_them() -> None:
    result = build_inventory()
    assert result["status"] == "completed_local_offline_inventory"
    assert result["external_requests"] == 0
    assert result["independent_candidate_available"] is False
    by_path = {row["path"]: row for row in result["candidates"]}
    assert "sample_size_below_minimum" in by_path["eval/src/benchmark/qa/dataset/condition_pairs.json"]["errors"]
    assert "variant_groups_present" in by_path["eval/src/benchmark/qa/dataset/condition_pairs.json"]["errors"]
    assert "question_ids_reused" in by_path["eval/src/benchmark/qa/dataset/preclinical_challenge_draft.json"]["errors"]

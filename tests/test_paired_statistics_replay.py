import json

from benchmark.pace_research.paired_framework_run import summarize_paired_answers
from benchmark.pace_research.paired_statistics_replay import replay


def test_replay_finds_modified_statistic_and_excludes_partial_runs(tmp_path):
    scores = {field: 0.5 for field in ("faithfulness", "answer_relevance", "completeness", "answer_correctness")}
    judge = {"status": "scored", "score": {"scores": scores, "claim_assessments": []}}
    records = [{"question_id": "q1", "PACE": {"judge": judge}, "ReMe": {"judge": judge}}]
    metrics = summarize_paired_answers(records)
    metrics["metrics"]["faithfulness"]["paired_wins"] = 1
    for name, status in (("complete", "completed"), ("partial", "aborted_on_request_error")):
        directory = tmp_path / name
        directory.mkdir()
        (directory / "paired-results.json").write_text(json.dumps({"status": status, "paired_metrics": metrics, "results": records}))
    output = replay(tmp_path, expected_questions=1)
    assert output["replayed"] == 1
    assert output["skipped_noncompleted_or_partial"] == 1
    assert output["runs"][0]["differences"] == ["faithfulness.paired_wins"]
    assert output["runs"][0]["promotion_status"] == "promotion_rejected"

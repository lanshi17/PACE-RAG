import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICE_REPLAY = ROOT / "docs/archive/2026-12-03/pace-service-facet-replay-current-v4.json"
CHANNEL_REPORT = ROOT / "docs/archive/2026-12-03/pace-service-facet-channel-comparison-v2.json"


def test_rrf_arm_matches_frozen_real_service_replay_for_all_questions():
    replay = json.loads(SERVICE_REPLAY.read_text())
    report = json.loads(CHANNEL_REPORT.read_text())
    replay_rows = {row["question_id"]: row for row in replay["rows"]}
    report_rows = {row["question_id"]: row for row in report["rows"]}
    assert report["question_count"] == len(replay_rows) == 50
    assert report_rows.keys() == replay_rows.keys()
    for question_id, source in replay_rows.items():
        result = report_rows[question_id]
        actual_pool = next(
            step["candidate_ids"]
            for step in source["trace"]
            if step.get("stage") == "query_rrf"
        )
        assert result["candidate_pools"]["rrf"] == actual_pool
        assert result["selected_anchor_ids"]["rrf"] == source["anchor_ids"]
        assert result["metrics"]["rrf"]["selected"]["macro_claim_overlap"] == round(source["macro_claim_overlap"], 4)
        assert result["metrics"]["rrf"]["selected"]["gold_source_recall"] == source["gold_source_recall"]

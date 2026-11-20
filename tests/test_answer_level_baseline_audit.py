from __future__ import annotations

import json

from benchmark.pace_research.answer_level_baseline_audit import run


def test_audit_reports_duplicate_batches_and_blocks_reme_claim(tmp_path) -> None:
    payload = {
        "Q|P|0": {
            "unit_key": "Q|P|0",
            "answer_sha256": "same",
            "judge_scores": {
                "answer_correctness": 1.0,
                "faithfulness": 0.9,
                "answer_relevance": 1.0,
                "completeness": 0.8,
            },
            "judge_generation_score": 0.925,
        }
    }
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    first.write_text(json.dumps(payload), encoding="utf-8")
    second.write_text(json.dumps(payload), encoding="utf-8")

    result = run(inputs=(first, second))

    assert result["unique_question_count"] == 1
    assert result["answer_hash_drift_across_batches"] == {}
    assert result["combined_p_arm_metrics"]["n_rows"] == 2
    assert result["comparability"]["reme_answer_artifacts_present"] is False
    assert result["comparability"]["answer_level_pace_vs_reme_claim_authorized"] is False

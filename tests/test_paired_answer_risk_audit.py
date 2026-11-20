from __future__ import annotations

import json

from benchmark.pace_research.paired_answer_risk_audit import audit


def test_audit_flags_numbers_absent_from_context(tmp_path) -> None:
    (tmp_path / "cases.jsonl").write_text(json.dumps({
        "question_id": "Q1", "systems": {"PACE": [{"text": "Threshold is 45 mm.", "source_id": "s"}]}
    }) + "\n")
    (tmp_path / "generation.jsonl").write_text(json.dumps({
        "question_id": "Q1", "system": "PACE", "answer_status": "completed", "text": "Threshold is 99.7%."
    }) + "\n")
    (tmp_path / "judge.jsonl").write_text(json.dumps({"question_id": "Q1", "system": "PACE", "status": "scored"}) + "\n")
    result = audit(tmp_path)
    assert result["summary"]["n_with_numbers_absent_from_context"] == 1
    assert result["rows"][0]["numbers_absent_from_context"] == ["99.7%"]

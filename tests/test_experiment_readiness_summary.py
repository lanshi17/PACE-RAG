from __future__ import annotations

from pathlib import Path
import re

from benchmark.pace_research.experiment_readiness_summary import summarize


ROOT = Path(__file__).resolve().parents[1]


def test_readiness_summary_reports_fail_closed_next_action() -> None:
    state = (ROOT / "docs/archive/2026-12-02/pace-current-experiment-state.md").read_text(encoding="utf-8")
    version = re.search(r"pace-current-experiment-index-v(\d+)\.json", state).group(1)
    result = summarize(ROOT / f"docs/archive/2026-12-02/pace-current-experiment-index-v{version}.json", root=ROOT)
    assert result["status"] == "passed_local_offline"
    assert result["ready_for_execution"] is False
    assert result["ready_for_promotion"] is False
    assert "independent_candidate_not_ready" in result["blockers"]
    assert "current_index_audit_failed" not in result["blockers"]
    assert result["blocker_details"]["candidate_preflight_errors"]
    assert result["blocker_details"]["candidate_preflight_error_counts"]["split_not_independent"] == 50
    assert result["blocker_details"]["candidate_preflight_error_counts"]["candidate_path_reused"] == 1
    assert "execution_not_ready" in result["blocker_details"]["execution_gate_reasons"]
    required = {item["id"]: item for item in result["required_inputs"]}
    assert required["independent_question_set"]["required_when"] is True
    assert "no normalized/NFKC question text reuse" in required["independent_question_set"]["requirements"]
    assert required["scoring_and_safety_review"]["required_when"] is True
    assert result["checks"]["mutation_resistance"] is True
    assert result["external_requests"] == 0


from __future__ import annotations

import json

from benchmark.pace_research.build_fragment_rerank_comparison import build


def test_build_fragment_rerank_comparison_is_frozen_and_zero_request(tmp_path):
    out = tmp_path / "comparison.json"
    result = build(out=out)
    assert result["question_count"] == 50
    assert result["changed_question_count"] > 0
    payload = json.loads(out.read_text())
    assert payload["external_requests"] == 0
    assert payload["counterfactual"]["changed_question_count"] == result["changed_question_count"]

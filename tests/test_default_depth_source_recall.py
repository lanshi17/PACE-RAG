import json

import pytest

from benchmark.pace_research.default_depth_source_recall import SOURCE, build_report


def test_default_depth_recomputes_source_recall_without_superiority_claim():
    report = build_report()
    assert report["mean_exact_source_recall"] == 0.94
    assert report["candidate_limit"] == 8
    assert report["cross_framework_superiority_supported"] is False
    assert report["reme_context_evaluated"] is False


def test_mismatched_summary_is_rejected(tmp_path):
    sweep = json.loads(SOURCE.read_text())
    sweep["summary"]["8"]["mean_gold_source_recall"] = 1.0
    path = tmp_path / "sweep.json"
    path.write_text(json.dumps(sweep))
    with pytest.raises(ValueError, match="summary does not match"):
        build_report(path)

import asyncio

import pytest

from benchmark.pace_research.alternate_judge_diagnostic import _summary, run


def test_empty_results_have_no_paired_mean():
    summary = _summary([{"question_id": "Q", "system": "PACE", "status": "request_error"}])
    assert summary["n_complete_pairs"] == 0
    assert summary["mean_pace_minus_reme"] is None
    assert summary["n_request_errors"] == 1


def test_request_interval_is_enforced_before_any_io(tmp_path):
    with pytest.raises(ValueError, match="600 seconds"):
        asyncio.run(run(cases_path=tmp_path / "cases", generation_path=tmp_path / "generation",
                        dataset_path=tmp_path / "dataset", output_dir=tmp_path / "out",
                        model="test", interval_seconds=60))
    assert not (tmp_path / "out").exists()

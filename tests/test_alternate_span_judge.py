import asyncio
import pytest
from benchmark.pace_research.alternate_span_judge import run


def test_rate_floor_is_checked_before_io(tmp_path):
    with pytest.raises(ValueError, match='600 seconds'):
        asyncio.run(run(cases_path=tmp_path/'cases', results_path=tmp_path/'results',
                        dataset_path=tmp_path/'dataset', output_dir=tmp_path/'out',
                        model='test', interval_seconds=60, question_ids=('Q',)))
    assert not (tmp_path/'out').exists()

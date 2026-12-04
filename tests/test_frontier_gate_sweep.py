from benchmark.pace_research.frontier_gate_sweep import _agreement


def test_agreement_uses_jaccard_of_required_channel_ids() -> None:
    response = type("R", (), {"trace": [{"stage": "query_recall", "channel_top_ids": {"bm25": [1, 2], "vector": [2, 3]}}]})()
    assert _agreement(response) == 1 / 3

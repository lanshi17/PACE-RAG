from types import SimpleNamespace

from benchmark.pace_research.frontier_rag_experiment import _quality_gate


def test_quality_gate_is_gold_blind_and_triggers_numeric_gap() -> None:
    response = SimpleNamespace(
        trace=[{"stage": "query_recall", "channels": {"bm25": 8, "vector": 8}}],
        items=[SimpleNamespace(text="NT is assessed in the midsagittal plane.")],
        coverage=SimpleNamespace(uncovered_facets=()),
    )
    triggered, reasons = _quality_gate("What CRL range in mm is required for NT?", response)
    assert triggered is True
    assert "numeric_boundary_signal_missing" in reasons

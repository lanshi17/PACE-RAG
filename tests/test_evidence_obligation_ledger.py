from benchmark.pace_research.evidence_obligation_ledger import build_obligation_ledger


def test_ledger_is_deterministic_and_routes_each_facet_to_context_labels():
    question = "Which structures should be assessed in the transventricular plane?"
    contexts = [
        {"source_id": "s1", "text": "The transventricular plane shows an intact calvarium."},
        {"source_id": "s2", "text": "The thalami are landmarks of the transthalamic plane."},
    ]
    first = build_obligation_ledger(question, contexts)
    second = build_obligation_ledger(question, contexts)
    assert first == second
    assert "分面 1" in first
    assert "E1" in first
    assert "切面归属" in first
    assert "不是语义支持" in first
    assert "gold_answer" not in first
    assert "must_have_statements" not in first


def test_ledger_explicitly_marks_missing_evidence_and_numeric_boundary():
    output = build_obligation_ledger(
        "Which placental findings indicate third-trimester follow-up and what threshold applies?",
        [{"source_id": "s1", "text": "Low-lying placenta may migrate later in pregnancy."}],
    )
    assert "触发条件边界" in output
    assert "数值边界" in output
    assert "当前证据不足" in output

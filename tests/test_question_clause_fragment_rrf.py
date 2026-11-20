from __future__ import annotations

from benchmark.pace_research.question_clause_fragment_rrf import clause_rrf_order, question_facets


def test_question_facets_preserve_whole_question_and_split_two_interrogative_clauses():
    facets = question_facets(
        "How do guideline A and guideline B differ, and how should they be applied in practice?"
    )

    assert facets[0]["kind"] == "whole_question"
    assert len(facets) == 3
    assert all(facet["text"] for facet in facets)
    assert facets[1]["kind"] == "question_clause"
    assert facets[2]["kind"] == "question_clause"


def test_clause_rrf_retains_nonhit_fragments_and_breaks_ties_by_baseline_order():
    fragments = [
        {"fragment_id": "1:0", "source_id": "guideline-a", "text": "minimum view includes fetal head and brain"},
        {"fragment_id": "2:0", "source_id": "guideline-b", "text": "clinical practice applies local requirements"},
        {"fragment_id": "3:0", "source_id": "guideline-c", "text": "unrelated material"},
    ]

    order = clause_rrf_order(
        "What does guideline A require, and how should clinicians apply the minimum views?",
        fragments,
    )

    assert {row["fragment_id"] for row in order} == {row["fragment_id"] for row in fragments}
    assert order[-1]["fragment_id"] == "3:0"
    assert clause_rrf_order("What does guideline A require?", fragments) == clause_rrf_order(
        "What does guideline A require?", fragments
    )

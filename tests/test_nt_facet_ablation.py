from __future__ import annotations

import pytest

from benchmark.pace_research.nt_facet_ablation import NT_FACET, _three_arm_queries


def test_three_arm_query_sets_isolate_the_specialty_facet(monkeypatch) -> None:
    import benchmark.pace_research.nt_facet_ablation as experiment

    question = "What should be done next?"
    existing = "What should be done next? follow-up reassessment referral management counseling"
    monkeypatch.setattr(
        experiment,
        "plan_search_facets",
        lambda _question: (question, NT_FACET, existing),
    )

    arms = _three_arm_queries(question)

    assert arms["question_only"] == ()
    assert arms["existing_facets"] == (existing,)
    assert arms["existing_plus_nt_facet"] == (existing, NT_FACET)


def test_three_arm_query_sets_reject_a_missing_candidate_facet(monkeypatch) -> None:
    import benchmark.pace_research.nt_facet_ablation as experiment

    monkeypatch.setattr(
        experiment, "plan_search_facets", lambda _question: ("question",)
    )

    with pytest.raises(ValueError, match="omitted the target facet"):
        _three_arm_queries("question")

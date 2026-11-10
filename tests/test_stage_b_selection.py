from benchmark.pace_research.stage_b_selection import (
    adaptive_submodular_select, candidate_value, evaluate_selection,
    make_hard_negatives, two_stage_proposition_select,
)


def rows():
    return [
        {"anchor_id": 1, "text": "alpha beta", "propositions": ["a"], "token_cost": 10, "reliability": .9},
        {"anchor_id": 2, "text": "alpha gamma", "propositions": ["b"], "token_cost": 10, "reliability": .8},
        {"anchor_id": 3, "text": "alpha beta gamma", "propositions": ["a", "b"], "token_cost": 50, "reliability": .2},
    ]


def test_value_breakdown_is_bounded_and_cost_is_explicit():
    value = candidate_value(rows()[0])
    assert 0 <= value.coverage <= 1
    assert 0 <= value.reliability <= 1
    assert value.token_cost == 10
    assert set(value.as_dict()) == {"coverage", "reliability", "freshness", "complementarity", "conflict", "token_cost"}


def test_adaptive_selector_covers_complementary_props_with_budget():
    picked = adaptive_submodular_select(rows(), k=2, token_budget=25)
    assert {p for r in picked for p in r["propositions"]} == {"a", "b"}
    assert sum(r["token_cost"] for r in picked) <= 25


def test_two_stage_prioritizes_required_propositions_before_value_fill():
    picked = two_stage_proposition_select(rows(), required_propositions=["a", "b"], k=2, token_budget=25)
    assert {p for r in picked for p in r["propositions"]} == {"a", "b"}


def test_hard_negative_has_no_proposition_overlap_but_lexical_overlap():
    pairs = make_hard_negatives(rows(), seed=42)
    assert pairs
    assert all(p["reason"] == "overlap_without_proposition_coverage" for p in pairs)
    assert all(p["lexical_overlap"] > 0 for p in pairs)


def test_metrics_are_offline_selection_metrics_only():
    metrics = evaluate_selection(rows()[:2], ["a", "b"], token_budget=25)
    assert metrics["proposition_recall"] == 1
    assert metrics["token_cost"] == 20

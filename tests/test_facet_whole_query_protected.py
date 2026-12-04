from benchmark.pace_research.facet_whole_query_protected_ablation import replace_one


def test_selected_and_reserved_candidates_are_protected():
    baseline = [1, 2, 3, 4]
    protected = {2, 3, 4}
    result, added, removed = replace_one(baseline, protected, [4, 5, 6])
    assert (result, added, removed) == ([5, 2, 3, 4], 5, 1)
    assert len(result) == len(baseline)
    assert protected.issubset(result)


def test_no_replace_if_every_candidate_is_protected():
    assert replace_one([1, 2], {1, 2}, [3]) == ([1, 2], None, None)

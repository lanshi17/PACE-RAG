from benchmark.pace_research.facet_whole_query_replacement_ablation import replace_one


def test_replaces_last_non_reserved_with_first_missing():
    baseline = [1, 2, 3, 4]
    result, added, removed = replace_one(baseline, {3, 4}, [1, 6, 5])
    assert (result, added, removed) == ([1, 6, 3, 4], 6, 2)
    assert baseline == [1, 2, 3, 4]


def test_no_replacement_when_all_reserved_or_no_missing():
    assert replace_one([1, 2], {1, 2}, [3]) == ([1, 2], None, None)
    assert replace_one([1, 2], set(), [2, 1]) == ([1, 2], None, None)
    assert replace_one([], set(), [3]) == ([], None, None)

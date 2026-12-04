from benchmark.pace_research.frontier_answer_preflight import PROMPT_VERSION, UNION_LIMIT


def test_answer_preflight_is_pinned() -> None:
    assert PROMPT_VERSION == "pace-v33-evidence-obligation-minimality"
    assert UNION_LIMIT == 12

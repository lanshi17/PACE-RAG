from benchmark.pace_research.frontier_union_selector import run


def test_selector_overwrite_guard(tmp_path) -> None:
    target = tmp_path / "selector.json"
    target.write_text("{}")
    try:
        run(out_path=target)
    except FileExistsError:
        pass
    else:
        raise AssertionError("expected overwrite protection")

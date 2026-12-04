from benchmark.pace_research.frontier_union_candidate import run


def test_union_candidate_rejects_existing_output(tmp_path) -> None:
    target = tmp_path / "union.json"
    target.write_text("{}")
    try:
        run(out_path=target)
    except FileExistsError:
        pass
    else:
        raise AssertionError("expected overwrite protection")

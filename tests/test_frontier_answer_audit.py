from benchmark.pace_research.frontier_answer_audit import run


def test_audit_overwrite_guard(tmp_path) -> None:
    target = tmp_path / "audit.json"
    target.write_text("{}")
    try:
        run(out_path=target)
    except FileExistsError:
        pass
    else:
        raise AssertionError("expected overwrite protection")

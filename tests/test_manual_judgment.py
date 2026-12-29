import json
import os
from pathlib import Path

import pytest

from benchmark.pace_research import manual_judgment as mj


def _inputs(items):
    it = iter(items)
    def ask(_prompt):
        try:
            return next(it)
        except StopIteration:
            raise EOFError()
    return ask


def test_load_120_and_display_full_text(tmp_path, capsys):
    slots = mj._load_slots()
    assert len(slots) == 120 and len({s["slot_id"] for s in slots}) == 120
    out = tmp_path / "j.jsonl"
    code = mj.main(["--output", str(out), "--question-id", "PU-L1-001", "--arm", "P"], input_func=_inputs(["q"]))
    assert code == 0 and not out.exists()
    text = capsys.readouterr().out
    assert "题干" not in text  # 产品显示题目内容，不打印字段标签
    assert "该答案是否表达了这条命题" in text
    s = next(x for x in slots if x["slot_id"] == "PU-L1-001|1|P")
    assert s["answer"] in text and s["evidence"][0]["quote"] in text


def test_yes_no_invalid_skip_and_persist(tmp_path):
    out = tmp_path / "j.jsonl"
    asks = _inputs(["x", "y", "n", "0", "是", "1", "s", "q"])
    # PU-L1-001 有4条must_have×3臂；前5次明确判断后skip/quit
    code = mj.main(["--output", str(out), "--question-id", "PU-L1-001"], input_func=asks)
    assert code == 0
    recs = [json.loads(x) for x in out.read_text().splitlines()]
    assert len(recs) == 5
    assert [r["judgment"] for r in recs] == [True, False, False, True, True]
    assert all(type(r["judgment"]) is bool and r["expert_signoff"] is False for r in recs)
    assert len({r["slot_id"] for r in recs}) == 5


def test_resume_skips_valid_slots_and_stats(tmp_path, capsys):
    out = tmp_path / "j.jsonl"
    assert mj.main(["--output", str(out), "--question-id", "PU-L1-001", "--arm", "P"], input_func=_inputs(["y", "y", "y", "y", "q"])) == 0
    before = out.read_bytes()
    assert mj.main(["--output", str(out), "--question-id", "PU-L1-001", "--arm", "P"], input_func=_inputs(["n"])) == 0
    assert out.read_bytes() == before
    assert "人工判断已回答 4/120" in capsys.readouterr().out


def test_invalid_filter_before_output(tmp_path):
    out = tmp_path / "j.jsonl"
    assert mj.main(["--output", str(out), "--question-id", "NOPE"], input_func=_inputs([])) != 0
    assert not out.exists()
    with pytest.raises(SystemExit):
        mj.main(["--output", str(out), "--arm", "BAD"], input_func=_inputs([]))
    assert not out.exists()


def test_tamper_and_duplicate_rejected_without_byte_change(tmp_path):
    out = tmp_path / "j.jsonl"
    assert mj.main(["--output", str(out), "--question-id", "PU-L1-001", "--arm", "P"], input_func=_inputs(["y", "q"])) == 0
    original = out.read_bytes()
    rec = json.loads(out.read_text())
    rec["judgment"] = "yes"
    out.write_text(json.dumps(rec) + "\n")
    tampered = out.read_bytes()
    assert mj.main(["--output", str(out), "--question-id", "PU-L1-001"], input_func=_inputs(["n"])) != 0
    assert out.read_bytes() == tampered
    out.write_text(original.decode() + original.decode())
    dup = out.read_bytes()
    assert mj.main(["--output", str(out)], input_func=_inputs(["n"])) != 0
    assert out.read_bytes() == dup


def test_nan_bad_schema_and_future_time(tmp_path):
    out = tmp_path / "j.jsonl"; out.write_text('{"judgment": NaN}\n')
    assert mj.main(["--output", str(out)], input_func=_inputs([])) != 0
    rec = {"schema_version": mj.SCHEMA, "kind": mj.KIND, "package_manifest_sha256": mj.MANIFEST_SHA256,
           "slot_id": "PU-L1-001|1|P", "question_id": "PU-L1-001", "must_have_index": 1, "arm": "P",
           "answer_sha256": "0" * 64, "evidence_digest": "0" * 64, "judgment": True,
           "recorded_at": "2099-01-01T00:00:00Z", "expert_signoff": False}
    out.write_text(json.dumps(rec) + "\n")
    assert mj.main(["--output", str(out)], input_func=_inputs([])) != 0


def test_symlink_and_protected_rejected(tmp_path):
    target = tmp_path / "target.jsonl"; target.write_text("")
    link = tmp_path / "link.jsonl"; link.symlink_to(target)
    assert mj.main(["--output", str(link)], input_func=_inputs([])) != 0
    assert mj.main(["--output", str(mj.PACKET / "bad.jsonl")], input_func=_inputs([])) != 0
    assert not (mj.PACKET / "bad.jsonl").exists()


def test_fsync_failure_hard_stop(tmp_path, monkeypatch, capsys):
    out = tmp_path / "j.jsonl"
    monkeypatch.setattr(mj.os, "fsync", lambda fd: (_ for _ in ()).throw(OSError("disk full")))
    assert mj.main(["--output", str(out), "--question-id", "PU-L1-001", "--arm", "P"], input_func=_inputs(["y", "n"])) == 1
    assert "保存失败" in capsys.readouterr().out


def test_eof_and_ctrl_c_save_exit(tmp_path, capsys):
    out = tmp_path / "j.jsonl"
    assert mj.main(["--output", str(out), "--question-id", "PU-L1-001", "--arm", "P"], input_func=_inputs(["y", ""])) == 0
    # EOF at next prompt after y (input raises StopIteration)
    assert mj.main(["--output", str(out), "--question-id", "PU-L1-001", "--arm", "A11"], input_func=_inputs(["y"])) == 0
    assert "人工判断已回答 2/120" in capsys.readouterr().out


def test_ctrl_c_saves_exit(tmp_path, capsys):
    out = tmp_path / "j.jsonl"
    seq = iter(["y"])
    def ask(_):
        try:
            return next(seq)
        except StopIteration:
            raise KeyboardInterrupt()
    assert mj.main(["--output", str(out), "--question-id", "PU-L1-001", "--arm", "P"], input_func=ask) == 0
    assert len(out.read_text().splitlines()) == 1
    assert "已保存，退出" in capsys.readouterr().out


def test_no_final_newline_append_and_third_resume(tmp_path):
    out = tmp_path / "j.jsonl"
    assert mj.main(["--output", str(out), "--question-id", "PU-L1-001", "--arm", "P"],
                   input_func=_inputs(["y", "q"])) == 0
    raw = out.read_text()
    assert raw.endswith("\n")
    out.write_text(raw.rstrip("\n"))  # legal last JSON without newline
    no_nl = out.read_bytes()
    assert mj.main(["--output", str(out), "--question-id", "PU-L1-001", "--arm", "A11"],
                   input_func=_inputs(["y", "q"])) == 0
    lines = out.read_text().splitlines()
    assert len(lines) == 2 and all(json.loads(x)["judgment"] is True for x in lines)
    before = out.read_bytes(); assert before != no_nl
    # 第三次恢复不重复、不丢失；q 不追加
    assert mj.main(["--output", str(out), "--question-id", "PU-L1-001", "--arm", "A11"],
                   input_func=_inputs(["q"])) == 0
    assert out.read_bytes() == before
    assert len(out.read_text().splitlines()) == 2


def test_empty_file_and_bad_tail(tmp_path):
    out = tmp_path / "empty.jsonl"; out.write_text("")
    assert mj.main(["--output", str(out), "--question-id", "PU-L1-001", "--arm", "P"],
                   input_func=_inputs(["y", "q"])) == 0
    assert len(out.read_text().splitlines()) == 1
    bad = tmp_path / "bad.jsonl"; bad.write_text('{"a":1}\n{bad')
    before = bad.read_bytes()
    assert mj.main(["--output", str(bad)], input_func=_inputs([])) != 0
    assert bad.read_bytes() == before


def test_protected_results_tree_including_empty_historical(tmp_path):
    hist = Path("eval/src/benchmark/results/pace_research/diagnostics/pace-expert-sidecar01r2-review-20261104-v1/tests.strace")
    assert hist.is_file() and hist.stat().st_size == 0
    before = hist.read_bytes()
    with pytest.raises(ValueError):
        mj._safe_output(hist)
    assert hist.read_bytes() == before
    # 整个 eval/src/benchmark/results 历史树（包括尚不存在的路径）一律拒绝
    fake = Path("eval/src/benchmark/results/__manual_forbidden__.jsonl")
    with pytest.raises(ValueError):
        mj._safe_output(fake)
    assert not fake.exists()


def test_protected_entire_benchmark_data_root():
    # 根下任意尚不存在的新文件路径也必须拒绝
    new = Path("eval/src/benchmark/data/__manual_forbidden__.jsonl")
    with pytest.raises(ValueError):
        mj._safe_output(new)
    assert not new.exists()
    # 既有只读材料不写、不变
    existing = Path("eval/src/benchmark/data/evidence_store/evidence.sqlite3")
    before = existing.read_bytes()
    with pytest.raises(ValueError):
        mj._safe_output(existing)
    assert existing.read_bytes() == before
    # data 根本身是目录，仍拒绝
    with pytest.raises(ValueError):
        mj._safe_output(Path("eval/src/benchmark/data"))

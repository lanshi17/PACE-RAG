import copy
import csv
import hashlib
import json
import shutil
from pathlib import Path

from benchmark.pace_research.review_packet import ARMS, build_packet, validate_packet


def _rows(out):
    return [json.loads(x) for x in (out / "review-items.jsonl").read_text().splitlines()]


def _copy_packet(src, dst):
    shutil.copytree(src, dst)
    return dst


def _rehash_manifest(out):
    m = json.loads((out / "manifest.json").read_text())
    m["files"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in sorted(out.iterdir()) if p.is_file() and p.name != "manifest.json"}
    (out / "manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=2))


def _write_rows(out, rows):
    (out / "review-items.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")


def test_packet_shape_slots_quotes_and_source_binding(tmp_path):
    out = tmp_path / "packet"
    result = build_packet(out)
    rows = _rows(out)
    assert len(rows) == 40 and len({r["question_id"] for r in rows}) == 10
    assert result["coverage"]["answers_missing"] == 0
    assert result["coverage"]["review_slots"] == 120
    assert result["coverage"]["traceable_evidence"] == 791
    assert validate_packet(out)["ok"]
    slots = [s for r in rows for s in r["review_slots"]]
    assert len(slots) == 120
    for s in slots:
        assert s["expert_verdict"] is None and s["agent_reviewed"] is False
        assert s["review_status"] == "pending_external_review"
        assert s["reviewer_id"] is None and s["basis_quote"] is None
    for r in rows:
        for arm in ARMS:
            a = r["arms"][arm]
            assert a["answer"] and a["answer_sha256"] and a["unit_sha256"] and a["artifact_sha256"] and a["package_sha256"]
            for ev in a["evidence"]:
                assert ev["quote"] is not None and ev["source_text_sha256"]
                assert ev["text_sha256"] == hashlib.sha256(ev["quote"].encode()).hexdigest()


def test_full_packet_tamper_external_rejected(tmp_path):
    base = tmp_path / "base"
    build_packet(base)
    assert validate_packet(base)["ok"]

    def case(name, fn):
        d = _copy_packet(base, tmp_path / name)
        rows = _rows(d)
        fn(rows, d)
        _write_rows(d, rows)
        _rehash_manifest(d)
        res = validate_packet(d)
        assert not res["ok"], (name, res)

    def ev(rows):
        return rows[0]["arms"]["P"]["evidence"][0]

    case("span", lambda rows, d: ev(rows).__setitem__("char_start", ev(rows)["char_start"] + 1))
    case("source", lambda rows, d: ev(rows).__setitem__("source_id", "fake"))
    def quote(rows, d):
        e = ev(rows); e["quote"] += "TAMPER"; e["text_sha256"] = hashlib.sha256(e["quote"].encode()).hexdigest()
    case("quote_rehash", quote)
    def answer(rows, d):
        a = rows[0]["arms"]["P"]; a["answer"] += "TAMPER"; a["answer_sha256"] = hashlib.sha256(a["answer"].encode()).hexdigest()
    case("answer_rehash", answer)
    case("sourcehash", lambda rows, d: ev(rows).__setitem__("source_text_sha256", "0" * 64))
    case("must_have", lambda rows, d: rows[0].__setitem__("must_have_text", "fake"))
    case("duplicate", lambda rows, d: rows.__setitem__(1, copy.deepcopy(rows[0])))
    case("quote_null", lambda rows, d: ev(rows).__setitem__("quote", None))
    case("evidence_empty", lambda rows, d: rows[0]["arms"]["P"].__setitem__("evidence", []))
    case("artifact_hash", lambda rows, d: rows[0]["arms"]["P"].__setitem__("artifact_sha256", "0" * 64))
    case("unit_hash", lambda rows, d: rows[0]["arms"]["P"].__setitem__("unit_sha256", "0" * 64))
    case("package_hash", lambda rows, d: rows[0]["arms"]["P"].__setitem__("package_sha256", "0" * 64))
    case("page", lambda rows, d: ev(rows).__setitem__("page_start", 999))
    case("mapping", lambda rows, d: ev(rows)["mapping"].__setitem__("mapping_kind", "fake"))
    def cov_bad(rows, d):
        p = d / "coverage.json"; x = json.loads(p.read_text()); x["review_slots"] = 1; p.write_text(json.dumps(x))
    case("coverage", cov_bad)
    def schema_bad(rows, d):
        p = d / "schema.json"; x = json.loads(p.read_text()); x["properties"] = {}; p.write_text(json.dumps(x))
    case("schema", schema_bad)
    case("slot_verdict", lambda rows, d: rows[0]["review_slots"][0].__setitem__("expert_verdict", "expressed_supported"))
    def csv_mut(field, value):
        def mutate(rows, d):
            p = d / "review-table.csv"
            with p.open(newline="", encoding="utf-8") as fh:
                data = list(csv.DictReader(fh)); fields = list(data[0])
            data[0][field] = value
            with p.open("w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=fields); w.writeheader(); w.writerows(data)
        return mutate
    case("csv_answer", csv_mut("answer", "TAMPER"))
    case("csv_verdict", csv_mut("expert_verdict", "expressed_supported"))
    def csv_bad(rows, d):
        p = d / "review-table.csv"
        lines = p.read_text().splitlines()
        lines[1] = lines[1].replace("PU-", "XX-", 1)
        p.write_text("\n".join(lines) + "\n")
    case("csv", csv_bad)
    case("slot_question", lambda rows, d: rows[0]["review_slots"][0].__setitem__("question_id", "PU-L1-999"))
    case("difficulty", lambda rows, d: rows[0].__setitem__("difficulty", "L9"))
    case("artifact_path", lambda rows, d: rows[0]["arms"]["P"].__setitem__("artifact_path", "fake.json"))
    case("evidence_index", lambda rows, d: ev(rows).__setitem__("evidence_index", 999))
    case("extra_arm", lambda rows, d: rows[0]["arms"].__setitem__("EXTRA", {"answer": "x"}))
    def schema_empty(rows, d):
        (d / "schema.json").write_text("{}")
    case("schema_empty", schema_empty)
    def integrity_fake(rows, d):
        p = d / "integrity-errors.json"; x = json.loads(p.read_text()); x["quotes_verified"] = 0; p.write_text(json.dumps(x))
    case("integrity_fake", integrity_fake)
    d = _copy_packet(base, tmp_path / "manifest_empty"); (d / "manifest.json").write_text('{"files":{}}')
    assert not validate_packet(d)["ok"]

    def manifest_mut(field, value):
        def mutate(rows, d):
            p = d / "manifest.json"; m = json.loads(p.read_text()); m[field] = value; p.write_text(json.dumps(m))
        return mutate
    case("manifest_artifact", manifest_mut("artifact", "fake"))
    case("manifest_requests", manifest_mut("external_requests", 1))
    case("manifest_verdicts", manifest_mut("expert_verdicts", 1))
    case("manifest_arms", manifest_mut("arms", ["P"]))
    case("manifest_rule", manifest_mut("selection_rule", "score"))
    case("manifest_canon", manifest_mut("canonicalization", "none"))
    case("manifest_repro", manifest_mut("reproduce", "false"))
    case("manifest_nquestions", manifest_mut("n_questions", 11))
    case("manifest_nslots", manifest_mut("n_slots", 0))
    case("manifest_code_extra", manifest_mut("code_files", ["fake.py"]))
    def manifest_missing(rows, d):
        p = d / "manifest.json"; m = json.loads(p.read_text()); m.pop("n_must_have", None); p.write_text(json.dumps(m))
    case("manifest_missing", manifest_missing)


def test_cli_failures_structured_and_existing_dir_unchanged(tmp_path, monkeypatch):
    import benchmark.pace_research.review_packet as rp

    monkeypatch.setattr(rp, "DATASET", tmp_path / "no-such-dataset.json")
    assert rp.main(["--out", str(tmp_path / "missing")]) == 1  # 源缺失时仍结构化
    monkeypatch.undo()
    # 已有目录拒绝且不修改
    out = tmp_path / "packet"; rp.build_packet(out)
    before = {p.name: p.read_bytes() for p in out.iterdir() if p.is_file()}
    assert rp.main(["--out", str(out)]) != 0
    after = {p.name: p.read_bytes() for p in out.iterdir() if p.is_file()}
    assert before == after
    # 损坏 JSON 的 validate 稳定失败
    bad = tmp_path / "bad"; bad.mkdir(); (bad / "manifest.json").write_text("{")
    assert rp.main(["--validate", str(bad)]) != 0


def test_r4_type_sensitive_and_symlink_and_input_binding(tmp_path, monkeypatch):
    import benchmark.pace_research.review_packet as rp
    base = tmp_path / "base"; rp.build_packet(base)

    def mutate_file(name, fn):
        d = _copy_packet(base, tmp_path / name)
        fn(d)
        _rehash_manifest(d)
        assert not rp.validate_packet(d)["ok"]

    def cov_bool(d):
        p = d / "coverage.json"; x = json.loads(p.read_text()); x["expert_verdicts"] = False; p.write_text(json.dumps(x))

    def integ_bool(d):
        p = d / "integrity-errors.json"; x = json.loads(p.read_text()); x["answers_missing"] = False; p.write_text(json.dumps(x))

    def schema_int(d):
        p = d / "schema.json"; x = json.loads(p.read_text()); x["properties"]["review_slots"]["items"]["properties"]["agent_reviewed"]["const"] = 0; p.write_text(json.dumps(x))

    mutate_file("coverage_false", cov_bool)
    mutate_file("integrity_false", integ_bool)
    mutate_file("schema_false", schema_int)

    outside = tmp_path / "outside.txt"; outside.write_text("outside")
    for name, target, is_dir in (("filelink", outside, False), ("dirlink", tmp_path, True), ("rootlink", base, True)):
        d = _copy_packet(base, tmp_path / name)
        (d / "evil").symlink_to(target, target_is_directory=is_dir)
        assert not rp.validate_packet(d)["ok"]
    parent = tmp_path / "parent"; parent.mkdir()
    (parent / "packet").symlink_to(base, target_is_directory=True)
    assert not rp.validate_packet(parent / "packet")["ok"]

    # 26 条全文均实际进入 _check_trusted
    calls = []
    original = rp._check_trusted

    def spy(path, trusted):
        calls.append(str(path)); return original(path, trusted)
    monkeypatch.setattr(rp, "_check_trusted", spy)
    binding = rp._input_binding()
    assert len([k for k in binding if "/texts/" in k]) == 26
    assert len([c for c in calls if "/texts/" in c]) == 26

    # 隔离 fixture：非选中来源缺失/漂移都拒绝
    fixture = tmp_path / "fixture-source.txt"; fixture.write_text("frozen")
    trusted = {"fixture-source.txt": hashlib.sha256(b"frozen").hexdigest()}
    monkeypatch.setattr(rp, "REPO", tmp_path)
    assert rp._check_trusted(fixture, trusted)
    fixture.write_text("tampered")
    try:
        rp._check_trusted(fixture, trusted)
        raise AssertionError("漂移未被拒绝")
    except RuntimeError:
        pass
    fixture.unlink()
    try:
        rp._check_trusted(fixture, trusted)
        raise AssertionError("缺失未被拒绝")
    except (RuntimeError, FileNotFoundError):
        pass

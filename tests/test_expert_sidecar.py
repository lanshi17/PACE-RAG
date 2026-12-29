import copy
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from benchmark.pace_research import expert_sidecar as es

PACKET = Path("eval/src/benchmark/results/pace_research/diagnostics/pace-review-packet01r4-20261104-v1").resolve()


def _canon(x): return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _expected():
    m = json.loads((PACKET / "manifest.json").read_text())
    rows = [json.loads(x) for x in (PACKET / "review-items.jsonl").read_text().splitlines()]
    row = rows[0]; slot = row["review_slots"][0]; arm = row["arms"][slot["arm"]]
    return m, rows, row, slot, arm, arm["evidence"][0]


def _record(m, row, slot, arm, ev, **over):
    rec = {"package_manifest_sha256": hashlib.sha256((PACKET / "manifest.json").read_bytes()).hexdigest(),
           "slot_id": slot["slot_id"], "question_id": row["question_id"],
           "must_have_index": row["must_have_index"], "arm": slot["arm"],
           "answer_sha256": arm["answer_sha256"], "evidence_digest": es.evidence_digest(arm["evidence"]),
           "reviewer_id": "ext-reviewer-1", "reviewed_at": "2026-11-04T10:00:00Z",
           "verdict": "expressed_supported", "basis_quote": ev["quote"],
           "basis_span": {"start": ev["char_start"], "end": ev["char_end"]},
           "reviewer_signature_or_attestation": "sha256:" + "0" * 64}
    rec.update(over); return rec


def _write(tmp_path, recs, *, version="pace-expert-sidecar-1r1", package=None):
    p = tmp_path / "sidecar.json"
    p.write_text(json.dumps({"sidecar_version": version,
                             "package_manifest_sha256": package or hashlib.sha256((PACKET / "manifest.json").read_bytes()).hexdigest(),
                             "records": recs}))
    return p


def test_trust_root_is_absent():
    assert es.TRUSTED_ROSTER_PATH is None and es.TRUSTED_ROSTER_SHA256 is None


def test_empty_partial_and_full_are_always_roster_unavailable(tmp_path):
    m, rows, row, slot, arm, ev = _expected()
    out = es.validate_sidecar(PACKET, _write(tmp_path, []))
    assert out["received"] == 0 and out["accepted"] == 0 and out["pending"] == 120
    assert out["reviewer_unavailable"] is True and out["complete"] is False and out["expert_verdicts_created"] == 0
    rec = _record(m, row, slot, arm, ev)
    out = es.validate_sidecar(PACKET, _write(tmp_path, [rec]))
    assert out["accepted"] == 0 and out["rejected"] == 1 and out["roster_unavailable"] == 1
    assert out["reviewer_unavailable"] is True and out["complete"] is False
    recs = []
    for r in rows:
        for s in r["review_slots"]:
            a = r["arms"][s["arm"]]; e = a["evidence"][0]
            recs.append(_record(m, r, s, a, e, reviewed_at="2026-11-04T10:00:00Z"))
    out = es.validate_sidecar(PACKET, _write(tmp_path, recs))
    assert out["accepted"] == 0 and out["roster_unavailable"] == 120 and not out["complete"]
    assert out["expert_verdicts_created"] == 0


def test_attacks_and_schema_rejected(tmp_path):
    m, rows, row, slot, arm, ev = _expected()
    good = _record(m, row, slot, arm, ev)
    bads = [
        {**good, "reviewer_signature_or_attestation": "sha256:" + "0" * 64},  # 公开 digest 冒充签名
        {**good, "slot_id": "PU-L1-999|1|P"},
        {**good, "must_have_index": True},
        {**good, "package_manifest_sha256": "0" * 64},
        {**good, "answer_sha256": "0" * 64},
        {**good, "evidence_digest": "0" * 64},
        {**good, "verdict": "accepted"},
        {**good, "basis_span": {"start": 0, "end": 10 ** 9}},
        {**good, "reviewed_at": "2026-11-04T10:00:00"},   # 无时区
        {**good, "reviewed_at": "1900-01-01T00:00:00Z"},  # 早于包
        {**good, "reviewer_id": "codex"},
        {**good, "reviewed_at": "2099-01-01T00:00:00Z"},  # 未来
        {**good, "agent_generated": True},
        {k: v for k, v in good.items() if k != "reviewer_signature_or_attestation"},
    ]
    for rec in bads:
        out = es.validate_sidecar(PACKET, _write(tmp_path, [rec]))
        assert out["accepted"] == 0 and out["rejected"] >= 1, out
    out = es.validate_sidecar(PACKET, _write(tmp_path, [good], version="9.9"))
    assert out["accepted"] == 0 and out["errors"]
    # 顶层 test_only 是未知字段且不能绕过
    p = tmp_path / "sidecar.json"; x = json.loads(p.read_text()); x["test_only"] = True; p.write_text(json.dumps(x))
    assert es.validate_sidecar(PACKET, p)["accepted"] == 0


def test_duplicate_extra_and_old_fixture_replay(tmp_path):
    m, rows, row, slot, arm, ev = _expected()
    good = _record(m, row, slot, arm, ev)
    for recs in ([good, copy.deepcopy(good)], [good, {**good, "slot_id": "x"}]):
        out = es.validate_sidecar(PACKET, _write(tmp_path, recs))
        assert out["accepted"] == 0 and (out["duplicate"] + out["rejected"] >= 1)


def test_cli_has_no_roster_or_test_switch(tmp_path):
    m, rows, row, slot, arm, ev = _expected()
    side = _write(tmp_path, [_record(m, row, slot, arm, ev)])
    with pytest.raises(SystemExit):
        es.main(["--validate", str(PACKET), "--sidecar", str(side), "--roster", "fake"])
    bad = tmp_path / "bad.json"; bad.write_text("{")
    assert es.main(["--import-preview", str(PACKET), "--sidecar", str(bad)]) != 0


def test_packet_csv_manifest_drift_and_symlink(tmp_path):
    m, rows, row, slot, arm, ev = _expected()
    side = _write(tmp_path, [_record(m, row, slot, arm, ev)])
    for name, mutate in (("manifest", lambda p: (p / "manifest.json").write_text("{}")),
                         ("csv", lambda p: (p / "review-table.csv").write_text((p / "review-table.csv").read_text().replace("PU-L1-001", "XX", 1)))):
        d = tmp_path / name; shutil.copytree(PACKET, d); mutate(d)
        assert es.validate_sidecar(d, side)["accepted"] == 0
    link = tmp_path / "link.json"; link.symlink_to(side)
    assert es.validate_sidecar(PACKET, link)["accepted"] == 0


def test_signature_primitive_semantics_and_not_acceptance(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    import base64
    m, rows, row, slot, arm, ev = _expected()
    rec = _record(m, row, slot, arm, ev)
    k1 = Ed25519PrivateKey.generate(); k2 = Ed25519PrivateKey.generate()
    rec["reviewer_signature_or_attestation"] = es.sign_record(rec, k1)
    pub = base64.b64encode(k1.public_key().public_bytes_raw()).decode()
    pub2 = base64.b64encode(k2.public_key().public_bytes_raw()).decode()
    assert es.verify_record_signature(rec, pub) is True
    assert es.verify_record_signature(rec, pub2) is False
    priv = base64.b64encode(k1.private_bytes_raw()).decode()
    assert es.verify_record_signature(rec, priv) is False
    tampered = dict(rec); tampered["basis_quote"] += "x"
    assert es.verify_record_signature(tampered, pub) is False
    # 即使密码学原语正确，生产入口仍没有固定 roster/公钥：accepted=0
    out = es.validate_sidecar(PACKET, _write(tmp_path, [rec]))
    assert out["accepted"] == 0 and out["complete"] is False and out["reviewer_unavailable"] is True


def test_arbitrary_json_types_conserved_counts(tmp_path):
    m, rows, row, slot, arm, ev = _expected()
    good = _record(m, row, slot, arm, ev)
    records = [42, "x", [], None, {**good, "slot_id": []}, {**good, "verdict": []},
               {**good, "reviewer_id": []}, {**good, "answer_sha256": []},
               {**good, "basis_span": []}]
    out = es.validate_sidecar(PACKET, _write(tmp_path, records))
    assert out["received"] == len(records)
    assert out["accepted"] == 0
    assert out["rejected"] + out["accepted"] == out["received"]
    assert len(out["records"]) == out["received"]
    json.dumps(out)  # report JSON safe


def test_nan_and_package_time_unavailable_stable(tmp_path):
    import shutil
    m, rows, row, slot, arm, ev = _expected()
    good = _record(m, row, slot, arm, ev)
    p = tmp_path / "nan.json"
    pkg = hashlib.sha256((PACKET / "manifest.json").read_bytes()).hexdigest()
    p.write_text('{"sidecar_version":"%s","package_manifest_sha256":"%s","records":[NaN]}' % (es.SIDECAR_VERSION, pkg))
    out = es.validate_sidecar(PACKET, p)
    assert out["accepted"] == 0
    cp = tmp_path / "packet"; shutil.copytree(PACKET, cp)
    a = es.validate_sidecar(cp, _write(tmp_path, [good]))
    assert a["package_time_unavailable"] is True and a["accepted"] == 0
    import os
    os.utime(cp / "manifest.json", (0, 0))
    b = es.validate_sidecar(cp, _write(tmp_path, [good]))
    assert b["package_time_unavailable"] is True
    assert [r["errors"] for r in a["records"]] == [r["errors"] for r in b["records"]]


def test_fixed_clock_boundaries_and_high_water():
    from datetime import datetime, timezone, timedelta
    m, rows, row, slot, arm, ev = _expected()
    rec = _record(m, row, slot, arm, ev)
    expected = {"manifest_sha256": hashlib.sha256((PACKET / "manifest.json").read_bytes()).hexdigest(),
                "slots": {slot["slot_id"]: {"slot": slot, "row": row, "arm": arm,
                                             "answer_sha256": arm["answer_sha256"],
                                             "evidence": arm["evidence"],
                                             "evidence_digest": es.evidence_digest(arm["evidence"])}}}
    now = datetime(2026, 11, 4, 11, 0, 0, tzinfo=timezone.utc)
    build = now - timedelta(days=1)
    at = now.isoformat().replace("+00:00", "Z")
    assert es._parse_time(at, build, now) == now
    for delta in (timedelta(microseconds=1), timedelta(microseconds=500000), timedelta(seconds=1)):
        try:
            es._parse_time((now + delta).isoformat().replace("+00:00", "Z"), build, now)
            raise AssertionError("future accepted")
        except ValueError:
            pass
    last = {}
    def errs(t, who="A"):
        return es._record_error({**rec, "reviewer_id": who, "reviewed_at": t}, expected, build, now, last)
    e1 = errs("2026-11-04T10:30:00Z"); e2 = errs("2026-11-04T10:20:00Z"); e3 = errs("2026-11-04T10:25:00Z")
    assert "reviewed_at_backwards" not in e1 and "reviewed_at_backwards" in e2 and "reviewed_at_backwards" in e3
    assert last["A"].hour == 10 and last["A"].minute == 30
    # 不同 reviewer 独立
    assert "reviewed_at_backwards" not in errs("2026-11-04T10:20:00Z", "B")
    # 缺包时间仍独立拒绝未来/格式错误
    miss = es._record_error({**rec, "reviewed_at": "2099-01-01T00:00:00Z"}, expected, None, now, {})
    assert "package_time_unavailable" in miss and "invalid_reviewed_at:future time" in miss
    bad_fmt = es._record_error({**rec, "reviewed_at": "2026-11-04T10:00:00"}, expected, None, now, {})
    assert "package_time_unavailable" in bad_fmt and any("canonical" in e for e in bad_fmt)

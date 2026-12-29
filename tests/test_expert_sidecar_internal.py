import base64
import hashlib
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from benchmark.pace_research import expert_sidecar as es
from benchmark.pace_research import internal_expert_review as ier

PACKET = Path("eval/src/benchmark/results/pace_research/diagnostics/pace-review-packet01r4-20261104-v1").resolve()
REVIEWER = "yangzs"


def _expected():
    rows = [json.loads(x) for x in (PACKET / "review-items.jsonl").read_text().splitlines()]
    row = rows[0]
    slot = row["review_slots"][0]
    arm = row["arms"][slot["arm"]]
    return row, slot, arm, arm["evidence"][0]


def _units(n=3):
    out = []
    for line in (PACKET / "review-items.jsonl").read_text().splitlines():
        row = json.loads(line)
        for slot in row["review_slots"]:
            arm = row["arms"][slot["arm"]]
            out.append((row, slot, arm, arm["evidence"][0]))
            if len(out) == n:
                return out
    raise AssertionError("packet 槽不足")


def _record(row, slot, arm, ev, reviewer=REVIEWER):
    return {"package_manifest_sha256": hashlib.sha256((PACKET / "manifest.json").read_bytes()).hexdigest(),
            "slot_id": slot["slot_id"], "question_id": row["question_id"],
            "must_have_index": row["must_have_index"], "arm": slot["arm"],
            "answer_sha256": arm["answer_sha256"], "evidence_digest": es.evidence_digest(arm["evidence"]),
            "reviewer_id": reviewer, "reviewed_at": "2026-11-05T00:00:00Z",
            "verdict": "expressed_supported", "basis_quote": ev["quote"],
            "basis_span": {"start": ev["char_start"], "end": ev["char_end"]},
            "reviewer_signature_or_attestation": ""}


def _sign(rec, key):
    rec["reviewer_signature_or_attestation"] = es.sign_record(rec, key)
    return rec


def _roster(tmp_path, key, sha_override=None):
    pub = base64.b64encode(key.public_key().public_bytes_raw()).decode()
    p = tmp_path / "roster.json"
    p.write_text(json.dumps({"schema_version": "pace-reviewer-roster-1",
                             "reviewers": {REVIEWER: {"role": "expert",
                                                       "public_key_ed25519_b64": pub}}}))
    return p, sha_override or hashlib.sha256(p.read_bytes()).hexdigest()


def _sidecar(tmp_path, recs):
    p = tmp_path / "sidecar.json"
    p.write_text(json.dumps({"sidecar_version": es.SIDECAR_VERSION,
                             "package_manifest_sha256": hashlib.sha256((PACKET / "manifest.json").read_bytes()).hexdigest(),
                             "records": recs}))
    return p


def test_signed_record_accepts_with_pinned_roster(tmp_path):
    row, slot, arm, ev = _expected()
    key = Ed25519PrivateKey.generate()
    roster, sha = _roster(tmp_path, key)
    rec = _sign(_record(row, slot, arm, ev), key)
    out = es.validate_sidecar(PACKET, _sidecar(tmp_path, [rec]), roster_path=roster,
                              roster_sha256=sha, require_build_time=False)
    assert out["ok"] is True and out["accepted"] == 1 and out["rejected"] == 0
    assert out["reviewer_unavailable"] is False and out["roster_unavailable"] == 0
    assert out["expert_verdicts_created"] == 1


def test_tampered_or_foreign_signature_rejected(tmp_path):
    (r1, s1, a1, e1), (r2, s2, a2, e2), (r3, s3, a3, e3) = _units(3)
    key = Ed25519PrivateKey.generate()
    other = Ed25519PrivateKey.generate()
    roster, sha = _roster(tmp_path, key)
    tampered = _sign(_record(r1, s1, a1, e1), key)
    tampered["basis_quote"] += "x"
    recs = [tampered,
            _sign(_record(r2, s2, a2, e2, reviewer="someone-else"), key),
            _sign(_record(r3, s3, a3, e3), other)]
    out = es.validate_sidecar(PACKET, _sidecar(tmp_path, recs), roster_path=roster,
                              roster_sha256=sha, require_build_time=False)
    assert out["accepted"] == 0 and out["rejected"] == len(recs)
    errs = [set(r.get("errors", [])) for r in out["records"]]
    assert any("invalid_signature" in e for e in errs)
    assert any("unknown_reviewer" in e for e in errs)


def test_roster_hash_mismatch_fails_closed(tmp_path):
    row, slot, arm, ev = _expected()
    key = Ed25519PrivateKey.generate()
    roster, _ = _roster(tmp_path, key)
    rec = _sign(_record(row, slot, arm, ev), key)
    out = es.validate_sidecar(PACKET, _sidecar(tmp_path, [rec]), roster_path=roster,
                              roster_sha256="0" * 64, require_build_time=False)
    assert out["accepted"] == 0 and out["roster_unavailable"] == 1
    assert out["reviewer_unavailable"] is True


def test_missing_build_time_still_strict_by_default(tmp_path):
    row, slot, arm, ev = _expected()
    key = Ed25519PrivateKey.generate()
    roster, sha = _roster(tmp_path, key)
    rec = _sign(_record(row, slot, arm, ev), key)
    out = es.validate_sidecar(PACKET, _sidecar(tmp_path, [rec]), roster_path=roster,
                              roster_sha256=sha)
    assert out["accepted"] == 0 and out["package_time_unavailable"] is True
    assert {"package_time_unavailable"} in [set(r.get("errors", [])) for r in out["records"]]


def test_published_internal_artifact_fully_accepted():
    side = Path("docs/archive/2026-11-13/pace-expert-format-sidecar-20261113.jsonl").resolve()
    if not side.exists():
        return
    out = ier.validate(PACKET, side)
    assert out["ok"] is True and out["accepted"] == 120 and out["missing"] == 0
    assert out["roster_unavailable"] == 0 and out["basis_invalid"] == 0

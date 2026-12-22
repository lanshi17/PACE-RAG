"""PACE-EXPERT-SIDECAR-01-R1：没有真实信任根时 fail-closed 的外部审核 sidecar。

只读；不写 R4 包、数据库或 production registry；不产生专家 verdict。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import base64
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO = Path(__file__).resolve().parents[3]
VERDICTS = {"expressed_supported", "expressed_unsupported", "not_expressed",
            "wording_difference", "evidence_insufficient", "cannot_determine"}
SIDECAR_VERSION = "pace-expert-sidecar-1r1"
REQUIRED = {"package_manifest_sha256", "slot_id", "question_id", "must_have_index", "arm",
            "answer_sha256", "evidence_digest", "reviewer_id", "reviewed_at", "verdict",
            "basis_quote", "basis_span", "reviewer_signature_or_attestation"}
# 当前没有真实外部 roster/密码学信任锚；固定值必须保持 unavailable。
TRUSTED_ROSTER_PATH: Path | None = None
TRUSTED_ROSTER_SHA256: str | None = None
_TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$")
_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def _canon(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def signing_bytes(record: Mapping[str, Any]) -> bytes:
    """Ed25519 签名绑定的 canonical 完整记录（不含签名字段）。"""
    core = {k: v for k, v in record.items() if k != "reviewer_signature_or_attestation"}
    return _canon(core).encode("utf-8")


def sign_record(record: Mapping[str, Any], private_key: Any) -> str:
    """测试/未来外部签名原语；不参与生产 accepted 路径。"""
    return "ed25519:" + base64.b64encode(private_key.sign(signing_bytes(record))).decode("ascii")


def verify_record_signature(record: Mapping[str, Any], public_key_b64: str) -> bool:
    """仅验证算法语义；调用方仍须从固定受信 roster 取公钥。"""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        raw = base64.b64decode(public_key_b64, validate=True)
        key = Ed25519PublicKey.from_public_bytes(raw)
        sig = str(record.get("reviewer_signature_or_attestation", ""))
        if not sig.startswith("ed25519:"):
            return False
        key.verify(base64.b64decode(sig.split(":", 1)[1], validate=True), signing_bytes(record))
        return True
    except Exception:
        return False


def _sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha_text(s: str) -> str:
    return _sha_bytes(s.encode())


def evidence_digest(evidence: list[Mapping[str, Any]]) -> str:
    return _sha_text(_canon(evidence))


def _no_symlink(p: Path) -> bool:
    if ".." in p.parts or p.is_symlink():
        return False
    return not any(parent.is_symlink() for parent in p.parents)


def _trusted_roster(roster_path: Path | None = None,
                    roster_sha256: str | None = None) -> Mapping[str, Any] | None:
    """加载固定 roster；路径/哈希缺省或校验失败时返回 None（fail-closed）。"""
    path = TRUSTED_ROSTER_PATH if roster_path is None else roster_path
    sha = TRUSTED_ROSTER_SHA256 if roster_sha256 is None else roster_sha256
    if path is None or sha is None:
        return None
    p = Path(path)
    if not _no_symlink(p) or not p.is_file():
        return None
    if _sha_bytes(p.read_bytes()) != sha:
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _packet_expected(packet_dir: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]], list[str]]:
    from benchmark.pace_research import review_packet as rp

    if not _no_symlink(packet_dir):
        return {}, {}, ["packet 路径非法或含 symlink"]
    check = rp.validate_packet(packet_dir)
    if not check.get("ok"):
        return {}, {}, [f"R4 packet validate 失败: {e}" for e in check.get("errors", [])[:10]]
    manifest_path = Path(packet_dir) / "manifest.json"
    m = json.loads(manifest_path.read_text(encoding="utf-8"))
    rows = [json.loads(x) for x in (Path(packet_dir) / "review-items.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    slots: dict[str, dict[str, Any]] = {}
    for row in rows:
        for s in row.get("review_slots") or []:
            sid = s["slot_id"]
            arm = row["arms"][s["arm"]]
            slots[sid] = {"slot": s, "row": row, "arm": arm,
                          "answer_sha256": arm["answer_sha256"], "evidence": arm["evidence"],
                          "evidence_digest": evidence_digest(arm["evidence"])}
    errs = [] if len(slots) == 120 else [f"R4 slot 数不是120: {len(slots)}"]
    return {"manifest": m, "manifest_sha256": _sha_bytes(manifest_path.read_bytes())}, slots, errs


def _parse_time(raw: str, build_time: datetime | None, now: datetime) -> datetime:
    if not isinstance(raw, str) or not _TIME_RE.fullmatch(raw):
        raise ValueError("time must be canonical UTC Z")
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("invalid calendar time") from None
    if dt.tzinfo != timezone.utc:
        raise ValueError("time must be UTC")
    if build_time is not None and dt < build_time:
        raise ValueError("time before package build")
    if dt > now:
        raise ValueError("future time")
    return dt


def _roster_public_key(roster: Mapping[str, Any], reviewer_id: str) -> str | None:
    reviewers = roster.get("reviewers")
    entry = reviewers.get(reviewer_id) if isinstance(reviewers, dict) else None
    if not isinstance(entry, dict):
        return None
    key = entry.get("public_key_ed25519_b64")
    return key if isinstance(key, str) and key else None


def _record_error(rec: Mapping[str, Any], expected: Mapping[str, Any], build_time: datetime | None,
                  now: datetime, last_time: dict[str, datetime], roster: Mapping[str, Any] | None = None,
                  require_build_time: bool = True) -> list[str]:
    errors: list[str] = []
    if not isinstance(rec, dict):
        return ["record_not_object"]
    if set(rec) != REQUIRED:
        extra = set(rec) - REQUIRED; missing = REQUIRED - set(rec)
        if extra: errors.append(f"unknown_fields:{','.join(sorted(extra))}")
        if missing: return errors + [f"missing_fields:{','.join(sorted(missing))}"]
    if rec.get("agent_generated") is True:
        errors.append("agent_generated")
    if rec.get("package_manifest_sha256") != expected["manifest_sha256"]:
        errors.append("package_manifest_sha256")
    sid = rec.get("slot_id")
    if not isinstance(sid, str) or sid not in expected["slots"]:
        return errors + ["extra_slot"]
    ex = expected["slots"][sid]
    if rec.get("question_id") != ex["row"]["question_id"] or not isinstance(rec.get("question_id"), str):
        errors.append("question_id")
    if type(rec.get("must_have_index")) is not int or rec.get("must_have_index") != ex["row"]["must_have_index"]:
        errors.append("must_have_index")
    if rec.get("arm") != ex["slot"]["arm"]:
        errors.append("arm")
    for key, val in (("answer_sha256", ex["answer_sha256"]), ("evidence_digest", ex["evidence_digest"])):
        if not isinstance(rec.get(key), str) or not _HEX_RE.fullmatch(rec[key]) or rec[key] != val:
            errors.append(key)
    if not isinstance(rec.get("verdict"), str) or rec.get("verdict") not in VERDICTS:
        errors.append("invalid_verdict")
    rid = rec.get("reviewer_id")
    if not isinstance(rid, str) or not rid.strip():
        errors.append("invalid_reviewer")
    raw_time = rec.get("reviewed_at")
    if build_time is None and require_build_time:
        errors.append("package_time_unavailable")
    try:
        dt = _parse_time(raw_time, build_time, now)
        prev = last_time.get(rid) if isinstance(rid, str) else None
        if prev is not None and dt < prev:
            errors.append("reviewed_at_backwards")
        elif isinstance(rid, str):
            last_time[rid] = dt
    except Exception as exc:
        errors.append(f"invalid_reviewed_at:{exc}")
    span = rec.get("basis_span")
    if not isinstance(span, dict) or set(span) != {"start", "end"} or type(span.get("start")) is not int or type(span.get("end")) is not int:
        errors.append("invalid_basis_span")
    else:
        start, end = span["start"], span["end"]
        quote = rec.get("basis_quote")
        ok = False
        for ev in ex["evidence"]:
            cs, ce = ev.get("char_start"), ev.get("char_end")
            if type(cs) is int and type(ce) is int and cs <= start < end <= ce:
                if quote == ev["quote"][start - cs:end - cs] and quote:
                    ok = True; break
        if not ok: errors.append("basis_invalid")
    sig = rec.get("reviewer_signature_or_attestation")
    if not isinstance(sig, str) or not sig.strip():
        errors.append("signature_missing")
    if roster is None:
        # 无固定受信 roster/公钥锚：只能标记不可用，绝不把自报字符串当认证。
        errors.append("roster_unavailable")
    else:
        key = _roster_public_key(roster, rid) if isinstance(rid, str) else None
        if key is None:
            errors.append("unknown_reviewer")
        elif not verify_record_signature(rec, key):
            errors.append("invalid_signature")
    return errors


def validate_sidecar(packet_dir: Path, sidecar_path: Path, *,
                     roster_path: Path | None = None, roster_sha256: str | None = None,
                     require_build_time: bool = True) -> dict[str, Any]:
    report = {"ok": False, "errors": [], "received": 0, "accepted": 0, "rejected": 0,
              "pending": 120, "duplicate": 0, "missing": 120, "basis_invalid": 0,
              "roster_unavailable": 0, "agent_generated_detected": 0,
              "reviewer_unavailable": True, "package_time_unavailable": True, "expert_verdicts_created": 0,
              "complete": False, "records": []}
    try:
        packet_dir = Path(packet_dir); sidecar_path = Path(sidecar_path)
        if not _no_symlink(sidecar_path) or not sidecar_path.is_file():
            raise ValueError("sidecar 缺失/越界/symlink")
        expected, slots, perr = _packet_expected(packet_dir)
        if perr:
            report["errors"] = perr; return report
        manifest_info = expected
        expected = {"manifest": manifest_info.get("manifest"), "manifest_sha256": manifest_info["manifest_sha256"], "slots": slots}
        build_time = None
        raw_created = (manifest_info.get("manifest") or {}).get("created_at")
        if isinstance(raw_created, str) and _TIME_RE.fullmatch(raw_created):
            try:
                build_time = datetime.fromisoformat(raw_created.replace("Z", "+00:00"))
            except Exception:
                build_time = None
        report["package_time_unavailable"] = build_time is None
        raw = json.loads(sidecar_path.read_text(encoding="utf-8"), parse_constant=lambda x: (_ for _ in ()).throw(ValueError("non-finite JSON")))
        if not isinstance(raw, dict):
            raise ValueError("sidecar 顶层非对象")
        allowed = {"sidecar_version", "package_manifest_sha256", "records"}
        if set(raw) != allowed:
            report["errors"].append(f"sidecar_fields:{','.join(sorted(set(raw) ^ allowed))}")
        if raw.get("sidecar_version") != SIDECAR_VERSION:
            report["errors"].append("sidecar_version")
        if raw.get("package_manifest_sha256") != expected["manifest_sha256"]:
            report["errors"].append("sidecar package_manifest_sha256 不符")
        records = raw.get("records")
        if not isinstance(records, list):
            report["errors"].append("records 非数组"); records = []
        report["received"] = len(records)
        now = datetime.now(timezone.utc)
        seen: set[str] = set(); last_time: dict[str, datetime] = {}
        roster = _trusted_roster(roster_path, roster_sha256)
        for rec in records:
            sid = rec.get("slot_id") if isinstance(rec, dict) else None
            if not isinstance(sid, str):
                report["rejected"] += 1
                report["records"].append({"slot_id": None, "errors": ["invalid_slot_id"]})
                continue
            if sid not in slots:
                report["rejected"] += 1; report["records"].append({"slot_id": sid, "errors": ["extra_slot"]}); continue
            if sid is not None and sid in seen:
                report["duplicate"] += 1; report["rejected"] += 1; report["records"].append({"slot_id": sid, "errors": ["duplicate"]}); continue
            if sid is not None: seen.add(sid)
            errs = _record_error(rec, expected, build_time, now, last_time, roster, require_build_time)
            if "agent_generated" in errs: report["agent_generated_detected"] += 1
            if "basis_invalid" in errs: report["basis_invalid"] += 1
            if "roster_unavailable" in errs: report["roster_unavailable"] += 1
            if errs:
                report["rejected"] += 1; report["records"].append({"slot_id": sid, "errors": errs})
            else:
                report["accepted"] += 1; report["records"].append({"slot_id": sid, "accepted": True})
        report["missing"] = max(0, 120 - len(seen))
        report["pending"] = 120 - report["accepted"]
        report["complete"] = report["accepted"] == 120 and not report["errors"]
        report["reviewer_unavailable"] = roster is None
        report["expert_verdicts_created"] = report["accepted"]
        report["ok"] = (not report["errors"] and report["rejected"] == 0
                        and (build_time is not None or not require_build_time))
        return report
    except Exception as exc:
        report["errors"] = report.get("errors", []) + [f"{type(exc).__name__}: {exc}"]
        return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--validate", type=Path)
    ap.add_argument("--import-preview", type=Path)
    ap.add_argument("--sidecar", type=Path)
    args = ap.parse_args(argv)
    packet = args.validate or args.import_preview
    if packet is None or args.sidecar is None:
        print(json.dumps({"ok": False, "errors": ["需要 --validate/--import-preview 与 --sidecar"]}, ensure_ascii=False)); return 2
    result = validate_sidecar(packet, args.sidecar)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

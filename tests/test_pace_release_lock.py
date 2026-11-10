"""PACE-RELEASE-LOCK-01：批准身份/acceptance 不可恢复闩锁。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from benchmark.pace_research import production_release as pr
from benchmark.pace_research import real_candidate as rc


def _sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def _canon(x): return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _candidate(tmp_path):
    out = tmp_path / "candidate"
    rc.build_candidate(out)
    m = json.loads((out / "manifest.json").read_text())
    specs = [json.loads((out / "specs" / f"{b}.json").read_text()) for b in m["blocks"]]
    accs = [out / "acceptances" / f"{b}.json" for b in m["blocks"]]
    return out, m, specs, accs


def _release(tmp_path, monkeypatch, m, specs, accs, *, extra=None, omit_acceptance=False):
    root = tmp_path / "release"; root.mkdir(exist_ok=True)
    monkeypatch.setattr(pr, "RELEASE_ROOT", root)
    rec = {"status": "approved", "run_id": m["run_id"],
           "manifest_sha256": hashlib.sha256(_canon(m).encode()).hexdigest(),
           "spec_sha256": [hashlib.sha256(_canon(s).encode()).hexdigest() for s in specs],
           "route": m.get("route"), "max_requests": m["global_max_requests"],
           "budget_usd": str(m["global_cost_cap_usd"]),
           "code_sha256": m["code_sha256"], "material_sha256": m["material_sha256"],
           "report_sha256": m["local_report_sha256"],
           "acceptance_sha256": [_sha(p) for p in accs]}
    if omit_acceptance:
        rec.pop("acceptance_sha256")
    if extra:
        rec.update(extra)
    (root / "release.json").write_text(json.dumps(rec))
    (root / "index.json").write_text(json.dumps({m["run_id"]: _sha(root / "release.json")}))
    return rec


def _build(tmp_path, monkeypatch, *, release=True, omit=False):
    from benchmark.pace_research import coord_ledger as cl
    monkeypatch.setattr(cl, "REGISTRY_ROOT", tmp_path / "registry")
    out, m, specs, accs = _candidate(tmp_path)
    if release:
        _release(tmp_path, monkeypatch, m, specs, accs, omit_acceptance=omit)
    from benchmark.pace_research.coord_coordinator import validate_and_build
    from benchmark.pace_research.coord01_local import POOL_CACHE
    return validate_and_build(run_dir=tmp_path / "coord", manifest=m, specs=specs,
                              acceptances=accs, pool_cache=POOL_CACHE, real=True), m, specs, accs


def _reserve(ctx):
    block, key = ctx.run.v["flat"][0]
    return ctx.reserve(block=block, request_id=key, kind=key.split("|")[3],
                       amount=".01", local_batch=ctx.manifest["block_batches"][block],
                       messages_sha256="a" * 64, request_index=0)


def test_valid_baseline_then_revoke_restore_is_permanently_latched(tmp_path, monkeypatch):
    ctx, m, specs, accs = _build(tmp_path, monkeypatch)
    assert ctx.valid()
    ctx.preflight("B1", specs[0])
    _reserve(ctx)
    pending = ctx.snapshot()["pending"]
    assert pending == "0.01"
    root = Path(pr.RELEASE_ROOT)
    (root / "index.json").unlink()
    with pytest.raises(PermissionError):
        ctx.preflight("B1", specs[0])
    assert not ctx.valid() and ctx.snapshot()["status"] in ("halted", "closed")
    assert ctx.snapshot()["pending"] == pending
    (root / "index.json").write_text(json.dumps({m["run_id"]: _sha(root / "release.json")}))
    with pytest.raises(PermissionError):
        ctx.preflight("B1", specs[0])
    with pytest.raises(PermissionError):
        _reserve(ctx)


def test_replaced_legal_release_identity_rejected(tmp_path, monkeypatch):
    ctx, m, specs, accs = _build(tmp_path, monkeypatch)
    _release(tmp_path, monkeypatch, m, specs, accs, extra={"note": "second-legal-approval"})
    with pytest.raises(PermissionError):
        ctx.preflight("B1", specs[0])
    assert not ctx.valid()


def test_acceptance_drift_and_halt_failure_still_latched(tmp_path, monkeypatch):
    ctx, m, specs, accs = _build(tmp_path, monkeypatch)
    _reserve(ctx)
    pending = ctx.snapshot()["pending"]
    accs[0].write_text(accs[0].read_text() + " ")
    def broken_halt(reason):
        raise OSError("injected halt persistence failure")
    ctx.run.halt = broken_halt
    with pytest.raises(PermissionError):
        ctx.preflight("B1", specs[0])
    assert not ctx.valid()
    assert ctx.snapshot()["pending"] == pending
    # 文件恢复也不能解锁
    accs[0].write_text(accs[0].read_text().rstrip())
    with pytest.raises(PermissionError):
        ctx.preflight("B1", specs[0])


def test_missing_acceptance_rejected_before_coord_dir(tmp_path, monkeypatch):
    from benchmark.pace_research.coord_coordinator import validate_and_build
    from benchmark.pace_research.coord01_local import POOL_CACHE
    out, m, specs, accs = _candidate(tmp_path)
    _release(tmp_path, monkeypatch, m, specs, accs, omit_acceptance=True)
    run_dir = tmp_path / "coord"
    with pytest.raises(PermissionError):
        validate_and_build(run_dir=run_dir, manifest=m, specs=specs,
                           acceptances=accs, pool_cache=POOL_CACHE, real=True)
    assert not run_dir.exists()


def test_cli_missing_release_nonzero_before_run_dir(tmp_path, monkeypatch):
    from benchmark.pace_research import real_cli
    out, m, specs, accs = _candidate(tmp_path)
    root = tmp_path / "empty-release"; root.mkdir(); monkeypatch.setattr(pr, "RELEASE_ROOT", root)
    rc_status = real_cli.main(["run", "--candidate", str(out), "--acceptance-dir", str(out / "acceptances")])
    assert rc_status != 0
    assert not (out / "run").exists()


def test_public_cli_single_block_loopback_closed_loop(tmp_path, monkeypatch):
    from benchmark.pace_research import coord_ledger as cl
    from benchmark.pace_research.coord01_local import (
        spec_for, make_manifest, prereq, acceptance, current_code, POOL_CACHE,
    )
    from benchmark.pace_research.pace_eval import _Stub
    from benchmark.pace_research import real_cli

    monkeypatch.setattr(cl, "REGISTRY_ROOT", tmp_path / "registry")
    monkeypatch.setenv("RAG_API_KEY", "loopback-fake")
    monkeypatch.setenv("JUDGE_API_KEY", "loopback-fake")
    stub = _Stub(); stub.base_url = stub.start()
    try:
        blocks = [{"block_id": "B1", "question_ids": ["PU-L1-001"]}]
        specs = [spec_for(stub.base_url, blocks[0], "release-lock-cli-B1", "1")]
        specs[0].update({"local_fixture": False, "production_authorized": False})
        cand = tmp_path / "candidate"; cand.mkdir(); pre = prereq(cand)
        accs = [cand / "acceptances" / "B1.json"]
        acceptance(specs[0], cand / "prerequisite-report.json", accs[0])
        m = make_manifest("release-lock-cli", blocks, specs, "1", current_code())
        m.update({"local_fixture": False, "production_authorized": False,
                  "local_report_path": str(cand / "prerequisite-report.json"),
                  "local_report_sha256": _sha(cand / "prerequisite-report.json")})
        (cand / "manifest.json").write_text(json.dumps(m))
        (cand / "specs").mkdir(); (cand / "specs" / "B1.json").write_text(json.dumps(specs[0]))
        _release(tmp_path, monkeypatch, m, specs, accs)
        assert real_cli.main(["run", "--candidate", str(cand), "--acceptance-dir", str(cand / "acceptances")]) == 0
        assert len(stub.requests) == 6
        closed = json.loads((cand / "run" / "coord-closed.json").read_text())
        assert closed["reason"] == "finished" and closed["snapshot"]["status"] == "closed"
    finally:
        stub.stop()

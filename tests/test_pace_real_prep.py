"""PACE-REAL-PREP-01-R1 专用测试：候选、preview、reviewer index、CLI 负例。"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest

from benchmark.pace_research import production_release as pr
from benchmark.pace_research import real_candidate as rc


def _canon(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _h(x):
    return hashlib.sha256(_canon(x).encode()).hexdigest()


def _sha_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def test_candidate_preview_full_and_no_side_effects(tmp_path, monkeypatch):
    from benchmark.pace_research import coord_ledger as cl
    monkeypatch.setattr(cl, "REGISTRY_ROOT", tmp_path / "registry")
    out = tmp_path / "candidate"
    rc.build_candidate(out)
    before = {p for p in tmp_path.rglob("*")}
    report = rc.preview(out)
    after = {p for p in tmp_path.rglob("*")}
    assert report["ok"] is True, report["checks"]
    assert before == after
    assert not (tmp_path / "coord").exists() and not (tmp_path / "registry").exists()


def test_preview_rejects_bad_b5_and_changed_files(tmp_path):
    out = tmp_path / "candidate"
    rc.build_candidate(out)
    spec_path = out / "specs" / "B5.json"
    orig = json.loads(spec_path.read_text())
    bad = dict(orig); bad.update(k=1, token_budget=1, gen_max_output_tokens=1,
                                 question_ids=["PU-L1-999"])
    spec_path.write_text(json.dumps(bad))
    assert rc.preview(out)["ok"] is False
    spec_path.write_text(json.dumps(orig))
    assert rc.preview(out)["ok"] is True


def _fake_release(tmp_path, monkeypatch, manifest, specs, *, route=None, budget=None,
                  report=None):
    root = tmp_path / "release"; root.mkdir(exist_ok=True)
    monkeypatch.setattr(pr, "RELEASE_ROOT", root)
    rec = {"status": "approved", "run_id": manifest["run_id"],
           "manifest_sha256": _h(manifest), "spec_sha256": [_h(s) for s in specs],
           "route": route or manifest.get("route") or rc.ROUTE,
           "max_requests": manifest["global_max_requests"],
           "budget_usd": str(budget) if budget is not None else "20",
           "code_sha256": manifest["code_sha256"], "material_sha256": manifest["material_sha256"],
           "report_sha256": report or manifest["local_report_sha256"]}
    (root / "release.json").write_text(json.dumps(rec))
    (root / "index.json").write_text(json.dumps({manifest["run_id"]: _sha_file(root / "release.json")}))
    return rec


def test_release_forgery_route_budget_report_rejected(tmp_path, monkeypatch):
    out = tmp_path / "candidate"
    rc.build_candidate(out)
    m = json.loads((out / "manifest.json").read_text())
    ss = [json.loads((out / "specs" / f"{b}.json").read_text()) for b in m["blocks"]]
    # 自报摘要/无 index 不通过
    root = tmp_path / "no-index"; root.mkdir(); monkeypatch.setattr(pr, "RELEASE_ROOT", root)
    (root / "release.json").write_text("{}")
    with pytest.raises(PermissionError):
        pr.load_release(m, ss)
    _fake_release(tmp_path, monkeypatch, m, ss, route="wrong-route")
    with pytest.raises(PermissionError):
        pr.load_release(m, ss)
    _fake_release(tmp_path, monkeypatch, m, ss, budget=Decimal("20.9"))
    with pytest.raises(PermissionError):
        pr.load_release(m, ss)
    _fake_release(tmp_path, monkeypatch, m, ss, report="f" * 64)
    with pytest.raises(PermissionError):
        pr.load_release(m, ss)


def test_direct_nonloopback_run_rejects_before_credentials(tmp_path, monkeypatch):
    from benchmark.pace_research import pace_eval as pe
    from benchmark.pace_research.real_candidate import ROUTE
    spec = {"api_base": ROUTE, "production_authorized": True, "local_fixture": False,
            "credential_env": {"generate": "X", "judge": "X"}}
    calls = []
    monkeypatch.setattr(pe, "_resolve_api_key", lambda *a, **k: calls.append(1))
    with pytest.raises(RuntimeError):
        pe.run_gated(spec=spec, acceptance_path=tmp_path / "none.json", out_dir=tmp_path / "out")
    assert calls == [] and not (tmp_path / "out").exists()


def test_cli_preview_bad_candidate_nonzero(tmp_path):
    from benchmark.pace_research import real_cli

    out = tmp_path / "candidate"
    rc.build_candidate(out)
    assert real_cli.main(["preview", "--candidate", str(out)]) == 0
    p = out / "specs" / "B5.json"
    bad = json.loads(p.read_text()); bad["k"] = 1; p.write_text(json.dumps(bad))
    assert real_cli.main(["preview", "--candidate", str(out)]) == 1


def test_direct_loopback_nonlocal_rejects_before_credentials(tmp_path, monkeypatch):
    from benchmark.pace_research import pace_eval as pe
    spec = {"api_base": "http://127.0.0.1:1", "local_fixture": False,
            "production_authorized": False, "credential_env": {"generate": "X", "judge": "X"}}
    calls = []
    monkeypatch.setattr(pe, "_resolve_api_key", lambda *a, **k: calls.append(1))
    with pytest.raises(RuntimeError):
        pe.run_gated(spec=spec, acceptance_path=tmp_path / "none.json", out_dir=tmp_path / "out")
    assert calls == [] and not (tmp_path / "out").exists()

"""PACE-COORD-INTEGRATION-01-R3：公共入口、真实端口与远端未知标识。"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _valid_two_block(tmp_path, monkeypatch, tag, base_url="http://127.0.0.1:1"):
    from benchmark.pace_research import coord_ledger as cl
    from benchmark.pace_research.coord01_local import (
        spec_for, make_manifest, prereq, acceptance, current_code, POOL_CACHE,
    )

    tmp_path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cl, "REGISTRY_ROOT", tmp_path / "registry")
    prereq(tmp_path)
    blocks = [{"block_id": "B1", "question_ids": ["PU-L1-001"]},
              {"block_id": "B2", "question_ids": ["PU-L1-005"]}]
    specs = [spec_for(base_url, b, f"{tag}-{b['block_id']}", "1") for b in blocks]
    accs = [tmp_path / f"{b['block_id']}.acc.json" for b in blocks]
    for spec, acc in zip(specs, accs):
        acceptance(spec, tmp_path / "prerequisite-report.json", acc)
    manifest = make_manifest(tag, blocks, specs, "2", current_code())
    return blocks, specs, accs, manifest, POOL_CACHE


def test_plain_object_rejected_with_valid_preconditions(tmp_path, monkeypatch):
    from benchmark.pace_research.pace_eval import run_gated

    _, specs, accs, _, _ = _valid_two_block(tmp_path, monkeypatch, "plain")

    class Fake:
        public_validated = True

    out = tmp_path / "coord" / "blocks" / "B1"
    with pytest.raises(RuntimeError):
        run_gated(spec=specs[0], acceptance_path=accs[0], out_dir=out,
                  coordination=Fake(), block_id="B1")
    assert not out.exists()


def test_hand_set_bool_on_valid_context_rejected(tmp_path, monkeypatch):
    from benchmark.pace_research.coord_coordinator import validate_and_build
    from benchmark.pace_research.pace_eval import run_gated

    _, specs, accs, manifest, pc = _valid_two_block(tmp_path, monkeypatch, "bool")
    ctx = validate_and_build(run_dir=tmp_path / "coord", manifest=manifest,
                             specs=specs, acceptances=accs, pool_cache=pc)
    ctx._token = object()
    out = tmp_path / "coord" / "blocks" / "B1"
    with pytest.raises(RuntimeError):
        run_gated(spec=specs[0], acceptance_path=accs[0], out_dir=out,
                  coordination=ctx, block_id="B1")
    assert not out.exists()


def test_validation_rejects_repeat_question_metadata_protocol_pool(tmp_path, monkeypatch):
    from benchmark.pace_research.coord_coordinator import validate_and_build
    _, specs, accs, manifest, pc = _valid_two_block(tmp_path, monkeypatch, "val")
    validate_and_build(run_dir=tmp_path / "ok", manifest=manifest, specs=specs,
                       acceptances=accs, pool_cache=pc)
    cases = []
    s = json.loads(json.dumps(specs)); s[1]["repeats"] = 0; cases.append((s, manifest))
    m = json.loads(json.dumps(manifest)); m["block_questions"]["B2"][0] = "PU-L1-012"; cases.append((specs, m))
    m = json.loads(json.dumps(manifest)); m["metadata"]["files"]["schema.json"] = "0" * 64; cases.append((specs, m))
    m = json.loads(json.dumps(manifest)); m["protocol_sha256"] = "0" * 64; cases.append((specs, m))
    m = json.loads(json.dumps(manifest)); m["pool_cache"]["sha256"] = "0" * 64; cases.append((specs, m))
    m = json.loads(json.dumps(manifest)); m["metadata"]["dir"] = "does/not/exist"; cases.append((specs, m))
    fake_pool = tmp_path / "fake-pool.json"; fake_pool.write_text("{}")
    m = json.loads(json.dumps(manifest)); m["pool_cache"]["path"] = str(fake_pool); m["pool_cache"]["sha256"] = __import__("hashlib").sha256(fake_pool.read_bytes()).hexdigest(); cases.append((specs, m))
    for i, (ss, mm) in enumerate(cases):
        out = tmp_path / f"bad{i}"
        with pytest.raises(Exception):
            validate_and_build(run_dir=out, manifest=mm, specs=ss, acceptances=accs, pool_cache=pc)
        assert not out.exists()


def test_unknown_question_rejected_before_coord(tmp_path, monkeypatch):
    from benchmark.pace_research.coord_coordinator import validate_and_build
    from benchmark.pace_research import coord_ledger as cl
    from benchmark.pace_research.coord01_local import (
        spec_for, make_manifest, prereq, acceptance, current_code, POOL_CACHE,
    )

    tmp_path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cl, "REGISTRY_ROOT", tmp_path / "registry")
    prereq(tmp_path)
    blocks = [{"block_id": "B1", "question_ids": ["PU-L1-999"]}]
    specs = [spec_for("http://127.0.0.1:1", blocks[0], "unknown-B1", "1")]
    accs = [tmp_path / "B1.acc.json"]
    acceptance(specs[0], tmp_path / "prerequisite-report.json", accs[0])
    manifest = make_manifest("unknown", blocks, specs, "1", current_code())
    with pytest.raises(ValueError):
        validate_and_build(run_dir=tmp_path / "coord", manifest=manifest,
                           specs=specs, acceptances=accs, pool_cache=POOL_CACHE)
    assert not (tmp_path / "coord").exists()


def _direct_case(tmp_path, monkeypatch, hook):
    from benchmark.pace_research.coord_coordinator import validate_and_build
    from benchmark.pace_research.pace_eval import _Stub, run_gated

    stub = _Stub(); stub.base_url = stub.start()
    try:
        _, specs, accs, manifest, pc = _valid_two_block(tmp_path, monkeypatch, "direct", stub.base_url)
        ctx = validate_and_build(run_dir=tmp_path / "coord", manifest=manifest,
                                 specs=specs, acceptances=accs, pool_cache=pc)
        calls = []

        def injected(*args, **kwargs):
            calls.append(1)
            raise OSError("injected failure")

        result = run_gated(spec=specs[0], acceptance_path=accs[0],
                           out_dir=tmp_path / "coord" / "blocks" / "B1",
                           api_key_override="local-fake", coordination=ctx,
                           block_id="B1", **{hook: injected})
        assert len(calls) >= 1, hook
        expected = {"score_fn": 2, "persist_hook": 1, "report_writer": 6}[hook]
        assert len(stub.requests) == expected, (hook, len(stub.requests))
        assert result["hard_stop"] is True
        assert ctx.snapshot()["status"] == "halted"
        if hook == "report_writer":
            assert result["report_write_failure"]["step"] == "report_write"
        else:
            assert result["failure_record"] is not None
        assert not (tmp_path / "coord" / "blocks" / "B2").exists()
        n = ctx.run._next_index
        block, key = ctx.run.v["flat"][n]
        with pytest.raises(Exception):
            ctx.reserve(block=block, request_id=key, kind=key.split("|")[-1],
                        amount=".1", local_batch=specs[0 if block == "B1" else 1]["batch_id"],
                        messages_sha256="a" * 64, request_index=n)
    finally:
        stub.stop()


def test_direct_scoring_report_partial_real_stub_halt(tmp_path, monkeypatch):
    for hook in ("score_fn", "persist_hook", "report_writer"):
        _direct_case(tmp_path / hook, monkeypatch, hook)


def test_settle_remote_unknown_stays_null(tmp_path, monkeypatch):
    from benchmark.pace_research import coord_ledger as cl

    monkeypatch.setattr(cl, "REGISTRY_ROOT", tmp_path / "registry")
    manifest = {"run_id": "local-r3-unknown-" + uuid.uuid4().hex[:8], "blocks": ["B1"],
                "block_batches": {"B1": "b1"}, "block_caps_usd": {"B1": "1"},
                "block_max_requests": {"B1": 1}, "global_cost_cap_usd": "1",
                "global_max_requests": 1, "arms": ["P", "A11", "S_mmr"], "repeats": 1,
                "request_order": {"B1": ["q|P|0|generate"]}}
    run = cl.CoordRun(tmp_path / "coord", manifest=manifest)
    handle = run.reserve(block="B1", request_id="q|P|0|generate", kind="generate",
                         amount="0.1", local_batch="b1",
                         messages_sha256="a" * 64, request_index=0)
    run.settle(handle, actual=None, usage=None, sent_status="not_sent",
               request_id=None, exact=False, upper_bound=False)
    event = [json.loads(x) for x in run.ledger_path.read_text().splitlines()
             if json.loads(x)["event"] == "settle"][-1]
    assert event["request_id"] is None
    assert event["request_key"] == "q|P|0|generate"
    run._lock.close()
    manifest["run_id"] = "local-r3-explicit-" + uuid.uuid4().hex[:8]
    run = cl.CoordRun(tmp_path / "coord2", manifest=manifest)
    handle = run.reserve(block="B1", request_id="q|P|0|generate", kind="generate",
                         amount="0.1", local_batch="b1",
                         messages_sha256="a" * 64, request_index=0)
    run.settle(handle, actual="0.01", usage={"prompt_tokens": 1}, sent_status="sent",
               request_id="remote-abc", exact=True)
    event = [json.loads(x) for x in run.ledger_path.read_text().splitlines()
             if json.loads(x)["event"] == "settle"][-1]
    assert event["request_id"] == "remote-abc"
    assert event["request_key"] == "q|P|0|generate"
    run._lock.close()

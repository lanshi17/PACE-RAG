"""PACE-COORD-01-R1：身份、顺序、原子持久化与不可恢复回放。"""

from __future__ import annotations

import json
import threading
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest

from benchmark.pace_research.coord_ledger import (
    CoordError, CoordRun, GlobalBudgetExceeded, IdentityError, LedgerCorrupt, RunClosed,
    inspect, validate_manifest,
)

REPO = Path(__file__).resolve().parents[1]


def manifest(tag="x", cap="2", block_cap="1", req=2):
    return {
        "run_id": f"local-coord01-{tag}", "blocks": ["B1", "B2"],
        "block_batches": {"B1": "batch1", "B2": "batch2"},
        "block_caps_usd": {"B1": block_cap, "B2": block_cap},
        "block_max_requests": {"B1": req, "B2": req},
        "global_cost_cap_usd": cap, "global_max_requests": req * 2,
        "arms": ["P", "A11", "S_mmr"], "repeats": 1,
        "request_order": {"B1": ["q1|P|0|generate", "q1|A11|0|generate"],
                          "B2": ["q2|P|0|generate", "q2|A11|0|generate"]},
    }


def new(tmp_path, tag="x", **mods):
    from benchmark.pace_research import coord_ledger
    coord_ledger.REGISTRY_ROOT = tmp_path / "registry"
    m = manifest(tag); m.update(mods)
    return CoordRun(tmp_path / tag, manifest=m, registry_dir=tmp_path / "registry"), m


def settle_known(run, handle, amount="0.1", *, exact=True, upper_bound=False):
    if exact:
        return run.settle(handle, actual=amount, usage={"prompt_tokens": 1}, sent_status="sent", exact=True)
    return run.settle(handle, actual=amount, usage={"prompt_tokens": 1}, sent_status="sent",
                      exact=False, upper_bound=True)


def reserve(run, index=0, block="B1", amount="0.1", batch="batch1", key=None):
    return run.reserve(block=block, request_id=key or run.request_order[index], kind="generate",
                       amount=amount, local_batch=batch, messages_sha256="a" * 64,
                       request_index=index)


def test_skip_and_membership_rejected(tmp_path):
    r, _ = new(tmp_path)
    with pytest.raises(IdentityError):
        reserve(r, index=1)
    r2, _ = new(tmp_path, "member")
    with pytest.raises(IdentityError):
        reserve(r2, block="B2", batch="batch2")
    assert r2.snapshot()["status"] == "halted"


def test_caps_negative_and_bool_rejected_before_dir(tmp_path):
    from benchmark.pace_research import coord_ledger
    coord_ledger.REGISTRY_ROOT = tmp_path / "reg"
    with pytest.raises(CoordError):
        CoordRun(tmp_path / "neg", manifest=manifest(cap="-1"), registry_dir=tmp_path / "reg")
    assert not (tmp_path / "neg").exists()
    bad = manifest(); bad["block_max_requests"]["B1"] = True
    with pytest.raises(CoordError):
        validate_manifest(bad)


def test_nan_double_and_unknown_halt(tmp_path):
    r, _ = new(tmp_path)
    h = reserve(r)
    with pytest.raises(CoordError):
        r.settle(h, actual="NaN", usage={"prompt_tokens": 1})
    assert r.snapshot()["status"] == "halted"
    with pytest.raises(CoordError):
        reserve(r, index=1)
    r2, _ = new(tmp_path, "d")
    h2 = reserve(r2)
    settle_known(r2, h2)
    with pytest.raises(CoordError):
        settle_known(r2, h2)
    assert r2.snapshot()["status"] == "halted"


def test_bind_local_is_durable(tmp_path):
    r, _ = new(tmp_path)
    h = reserve(r)
    r.bind_local(h, local_seq=17, local_path=r.run_dir / "blocks" / "B1", local_batch="batch1")
    events = [json.loads(x) for x in r.ledger_path.read_text().splitlines()]
    assert any(e["event"] == "bind_local" and e["local_seq"] == 17 for e in events)


def test_unknown_usage_halts_and_total_null(tmp_path):
    r, _ = new(tmp_path)
    h = reserve(r)
    r.settle(h, actual=None, exact=False, upper_bound=False)
    assert r.unknown == Decimal("0.1") and r.snapshot()["total_if_final"] is None
    assert r.snapshot()["status"] == "halted"


def test_fsync_failure_halts_and_no_duplicate_seq(tmp_path):
    r, _ = new(tmp_path)
    with patch("benchmark.pace_research.coord_ledger.os.fsync", side_effect=OSError("disk")):
        with pytest.raises(OSError):
            reserve(r)
    assert r.snapshot()["status"] == "halted"
    r._lock.close()
    events = [json.loads(x) for x in r.ledger_path.read_text().splitlines() if x.strip()]
    assert len(events) == 0


def test_registry_same_run_new_dir_rejected(tmp_path):
    r, m = new(tmp_path, "id")
    r.seal("done", abnormal=True)
    with pytest.raises(IdentityError):
        CoordRun(tmp_path / "other", manifest=m, registry_dir=tmp_path / "registry")


def test_replay_rejects_tamper_and_truncation(tmp_path):
    r, m = new(tmp_path)
    reserve(r)
    line = json.loads(r.ledger_path.read_text())
    line["amount"] = "100"
    r.ledger_path.write_text(json.dumps(line) + "\n")
    with pytest.raises(LedgerCorrupt):
        inspect(r.run_dir, manifest=m)
    r2, _ = new(tmp_path, "trunc")
    reserve(r2)
    r2.ledger_path.write_text(r2.ledger_path.read_text().rstrip("\n"))
    with pytest.raises(LedgerCorrupt):
        inspect(r2.run_dir)


def test_two_threads_cannot_exceed_cap(tmp_path):
    r, _ = new(tmp_path, "threads", cap="1", block_cap="1")
    results = []
    lock = threading.Lock()

    def job(i):
        try:
            reserve(r, index=i, amount="0.6")
            with lock:
                results.append("ok")
        except Exception:
            with lock:
                results.append("rejected")

    a = threading.Thread(target=job, args=(0,))
    b = threading.Thread(target=job, args=(1,))
    a.start(); b.start(); a.join(5); b.join(5)
    assert results.count("ok") == 1
    assert r.occupied == Decimal("0.6")


def test_reserve_nan_halts_and_next_rejected(tmp_path):
    r, _ = new(tmp_path, "nanres")
    with pytest.raises(CoordError):
        reserve(r, amount="NaN")
    assert r.snapshot()["status"] == "halted"
    with pytest.raises(CoordError):
        reserve(r, index=1)


def test_bind_rejects_bad_seq_batch_and_missing_hash(tmp_path):
    r, _ = new(tmp_path, "b1")
    h = reserve(r)
    for kwargs in ({"local_seq": -1, "local_path": r.run_dir / "blocks/B1", "local_batch": "batch1"},
                   {"local_seq": 1, "local_path": r.run_dir / "blocks/B1", "local_batch": "WRONG"}):
        with pytest.raises(CoordError):
            r.bind_local(h, **kwargs)
    assert r.snapshot()["status"] == "halted"


def test_inspect_requires_manifest_tip_and_rejects_tail_deletion(tmp_path):
    r, m = new(tmp_path, "tip")
    reserve(r)
    settle_known(r, "B1|q1|P|0|generate", "0.1")
    inspect(r.run_dir, manifest=m)
    with pytest.raises(IdentityError):
        inspect(r.run_dir, manifest={**m, "run_id": "wrong"})
    r.ledger_path.write_text("")
    with pytest.raises(LedgerCorrupt):
        inspect(r.run_dir, manifest=m)


def test_inspect_rejects_whole_tail_event_removed(tmp_path):
    r, m = new(tmp_path, "tail")
    h = reserve(r)
    settle_known(r, h)
    lines = r.ledger_path.read_text().splitlines()
    r.ledger_path.write_text("\n".join(lines[:-1]) + "\n")
    with pytest.raises(LedgerCorrupt):
        inspect(r.run_dir, manifest=m)


def test_empty_plan_rejected_and_normal_incomplete_seal(tmp_path):
    bad = manifest("empty")
    bad["request_order"] = {"B1": [], "B2": []}
    bad["block_max_requests"] = {"B1": 0, "B2": 0}
    bad["global_max_requests"] = 0
    from benchmark.pace_research import coord_ledger
    coord_ledger.REGISTRY_ROOT = tmp_path / "reg"
    with pytest.raises(CoordError):
        CoordRun(tmp_path / "empty", manifest=bad, registry_dir=tmp_path / "reg")
    r, _ = new(tmp_path, "seal")
    with pytest.raises(CoordError):
        r.seal("normal")
    r.seal("halted", abnormal=True)


def test_cost_labels_and_unknown_count(tmp_path):
    r, _ = new(tmp_path, "cost", cap="2", block_cap="1")
    h1 = reserve(r, index=0)
    settle_known(r, h1, "0.0018", exact=True)
    h2 = reserve(r, index=1)
    settle_known(r, h2, "0.00225", exact=False)
    snap = r.snapshot()
    assert snap["known_exact"] == "0.0018" and snap["known_upper"] == "0.00225"
    assert snap["n_exact"] == 1 and snap["n_upper"] == 1
    r2, _ = new(tmp_path, "unk", cap="2", block_cap="1")
    h = reserve(r2)
    r2.settle(h, actual=None, exact=False, upper_bound=False)
    s2 = r2.snapshot()
    assert s2["n_unknown"] == 1 and s2["total_if_final"] is None


def test_checkpoint_write_failure_failclosed(tmp_path):
    r, _ = new(tmp_path, "ckpt")
    with patch("benchmark.pace_research.coord_ledger.os.replace", side_effect=OSError("ckpt")):
        with pytest.raises(OSError):
            reserve(r)
    assert r.snapshot()["status"] == "halted"
    with pytest.raises(CoordError):
        reserve(r, index=1)


def test_external_manifest_mutation_does_not_change_internal_state(tmp_path):
    m = manifest("copy")
    from benchmark.pace_research import coord_ledger
    coord_ledger.REGISTRY_ROOT = tmp_path / "registry"
    r = CoordRun(tmp_path / "copy", manifest=m, registry_dir=tmp_path / "registry")
    m["blocks"].clear(); m["request_order"]["B1"].clear()
    assert r.v["blocks"] == ["B1", "B2"]
    reserve(r)


def test_duplicate_bind_and_bad_sent_rejected(tmp_path):
    r, _ = new(tmp_path, "dup")
    h = reserve(r)
    r.bind_local(h, local_seq=0, local_path=r.run_dir / "blocks" / "B1" / "ledger.jsonl", local_batch="batch1")
    with pytest.raises(CoordError):
        r.bind_local(h, local_seq=1, local_path=r.run_dir / "blocks" / "B1" / "x", local_batch="batch1")
    assert r.snapshot()["status"] == "halted"
    r2, _ = new(tmp_path, "sent")
    h2 = reserve(r2)
    with pytest.raises(CoordError):
        r2.settle(h2, actual="0.01", usage={"prompt_tokens": 1}, sent_status="MAYBE")
    assert r2.snapshot()["status"] == "halted"
    r3, _ = new(tmp_path, "flags")
    h3 = reserve(r3)
    with pytest.raises(CoordError):
        r3.settle(h3, actual="0.01", usage={"prompt_tokens": 1}, sent_status="sent",
                  exact=False, upper_bound=False)


def test_rehashed_reserve_after_halt_rejected(tmp_path):
    import hashlib
    r, m = new(tmp_path, "rehash")
    h = reserve(r)
    settle_known(r, h, "0.1")
    r.halt("stop")
    lines = [json.loads(x) for x in r.ledger_path.read_text().splitlines()]
    fake = {"event": "reserve", "handle": "B1|q1|A11|0|generate", "block": "B1",
            "request_id": "q1|A11|0|generate", "kind": "generate", "amount": "0.1",
            "local_batch": "batch1", "messages_sha256": "a" * 64, "request_index": 1,
            "seq": len(lines) + 1, "prev": lines[-1]["hash"]}
    fake["hash"] = hashlib.sha256(json.dumps(fake, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    r.ledger_path.write_text("\n".join(json.dumps(x) for x in lines + [fake]) + "\n")
    ckpt = json.loads((r.run_dir / "coord-checkpoint.json").read_text())
    ckpt["seq"] = len(lines) + 1; ckpt["last_hash"] = fake["hash"]
    (r.run_dir / "coord-checkpoint.json").write_text(json.dumps(ckpt))
    with pytest.raises(LedgerCorrupt):
        inspect(r.run_dir, manifest=m)


def test_inspect_normal_complete_and_abnormal(tmp_path):
    r, m = new(tmp_path, "normal")
    for i in range(2):
        h = reserve(r, i)
        settle_known(r, h, "0.1")
    r.seal_block("B1")
    for i in range(2, 4):
        h = reserve(r, i, block="B2", batch="batch2", key=r.request_order[i])
        settle_known(r, h, "0.1")
    r.seal_block("B2")
    r.seal("done")
    snap = inspect(r.run_dir, manifest=m)
    assert snap["status"] == "closed" and snap["total_if_final"] == "0.4"
    a, am = new(tmp_path, "abn")
    reserve(a)
    a.seal("halt", abnormal=True)
    assert inspect(a.run_dir, manifest=am)["status"] == "closed"
    assert json.loads((a.run_dir / "coord-closed.json").read_text())["abnormal"] is True


def test_closed_snapshot_every_field_tamper_rejected(tmp_path):
    r, m = new(tmp_path, "snap")
    for i in (0, 1):
        h = reserve(r, i)
        settle_known(r, h, "0.1")
    r.seal_block("B1")
    for i in (2, 3):
        h = r.reserve(block="B2", request_id=r.request_order[i], kind="generate",
                      amount="0.1", local_batch="batch2", messages_sha256="b" * 64, request_index=i)
        settle_known(r, h, "0.1")
    r.seal_block("B2")
    r.seal("done")
    closed_path = r.run_dir / "coord-closed.json"
    original = json.loads(closed_path.read_text())
    for field, value in (("known", "9.99"), ("pending", "1"), ("sealed_blocks", ["B1"]),
                         ("status", "halted"), ("total_if_final", None),
                         ("n_exact", 99), ("requests", 99)):
        tampered = json.loads(json.dumps(original))
        tampered["snapshot"][field] = value
        closed_path.write_text(json.dumps(tampered))
        with pytest.raises(LedgerCorrupt):
            inspect(r.run_dir, manifest=m)
    closed_path.write_text(json.dumps(original))
    assert inspect(r.run_dir, manifest=m)["status"] == "closed"


def test_abnormal_closed_snapshot_tamper_rejected(tmp_path):
    r, m = new(tmp_path, "abnsnap")
    reserve(r)
    r.seal("halted", abnormal=True)
    path = r.run_dir / "coord-closed.json"
    obj = json.loads(path.read_text())
    obj["snapshot"]["abnormal"] = False
    path.write_text(json.dumps(obj))
    with pytest.raises(LedgerCorrupt):
        inspect(r.run_dir, manifest=m)

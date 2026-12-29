"""PACE-RUNTIME-RO-01：只读存储、默认 metadata 生命周期与本地 15 请求闭环。"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sqlite3
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
ORIGINAL = REPO / "eval/src/benchmark/data/evidence_store/evidence.sqlite3"
METADATA = REPO / "eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata"


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_readonly_store_rejects_writes_before_touching_data() -> None:
    from prenatal_rag.evidence_store.store import EvidenceStore, ReadOnlyStoreError

    before = _sha(ORIGINAL)
    store = EvidenceStore(ORIGINAL.parent, read_only=True)
    assert store._conn.execute("PRAGMA query_only").fetchone()[0] == 1
    with pytest.raises(ReadOnlyStoreError):
        store.ingest_document("x", "y", family_id="f")
    with pytest.raises(ReadOnlyStoreError):
        store.rewrite_chunk_conditions(1, [])
    with pytest.raises(ReadOnlyStoreError):
        store.build_condition_index()
    assert store.load_text(store.documents()[0].source_id)
    assert store.documents()
    store.close()
    assert _sha(ORIGINAL) == before


def test_readonly_missing_db_creates_nothing(tmp_path: Path) -> None:
    from prenatal_rag.evidence_store.store import EvidenceStore

    missing = tmp_path / "missing-root"
    with pytest.raises(FileNotFoundError):
        EvidenceStore(missing, read_only=True)
    assert not missing.exists()


def test_readonly_handles_space_path(tmp_path: Path) -> None:
    from prenatal_rag.evidence_store.store import EvidenceStore

    root = tmp_path / "with space"
    root.mkdir()
    db = root / "evidence.sqlite3"
    source = ORIGINAL
    db.write_bytes(source.read_bytes())
    (root / "texts").mkdir()
    for text in (ORIGINAL.parent / "texts").glob("*"):
        (root / "texts" / text.name).write_bytes(text.read_bytes())
    store = EvidenceStore(root, read_only=True)
    assert store.documents()
    store.close()


def test_metadata_default_store_closes_and_external_not_closed(monkeypatch) -> None:
    from prenatal_rag.evidence_store import store as store_module

    real_init = store_module.EvidenceStore.__init__
    opened: list[object] = []

    def tracking_init(self, root, *, read_only=False):
        real_init(self, root, read_only=read_only)
        opened.append(self)

    monkeypatch.setattr(store_module.EvidenceStore, "__init__", tracking_init)
    from prenatal_rag.evidence.metadata import MetadataError, load_metadata

    load_metadata(METADATA)
    assert opened and all(getattr(s, "_conn", None) is None for s in opened)

    external = store_module.EvidenceStore(ORIGINAL.parent, read_only=True)
    index = load_metadata(METADATA, store=external)
    assert index.anchors and external._conn is not None
    external.close()

    with pytest.raises(MetadataError):
        load_metadata(REPO / "docs")
    assert all(getattr(s, "_conn", None) is None for s in opened)


def test_gate_metadata_connection_is_readonly() -> None:
    from benchmark.pace_research.run_gate import _verify_metadata

    files = {name: _sha(METADATA / name) for name in
             ("schema.json", "anchor-metadata.jsonl", "relations.jsonl", "comparison-config.json",
              "source-family-review.json", "source-catalog.jsonl", "role-review-corrections.jsonl", "coverage.json")}
    con = sqlite3.connect(f"{ORIGINAL.resolve().as_uri()}?mode=ro", uri=True)
    try:
        texts = {sid: digest for sid, digest in con.execute("SELECT source_id, text_sha256 FROM source_documents")}
    finally:
        con.close()
    spec = {"metadata": {"version": "pace-metadata-20261030-v3", "dir": str(METADATA.relative_to(REPO)),
                         "files": files, "source_text_sha256": texts}}
    events: list[dict] = []

    def hook(event, args):
        if event == "sqlite3.connect" and args:
            events.append({"path": str(args[0])})

    sys.addaudithook(hook)
    _verify_metadata(spec, None)
    assert events
    assert all("mode=ro" in e["path"] for e in events if "evidence.sqlite3" in e["path"])


def test_run_local_readonly_normal_15_requests(tmp_path: Path) -> None:
    from benchmark.pace_research.budget_ledger import BudgetLedger
    from benchmark.pace_research.pace_eval import run_local

    out = tmp_path / "local"
    payload = run_local(out_dir=out, scenario="normal")
    BudgetLedger.seal(out / "ledger.jsonl", batch_id="local-eval-normal", reason="test", historical=None)
    assert payload["actual_requests"] == 15
    assert payload["completed_units"] == 6
    assert payload["hard_stop"] is False
    ledger = [json.loads(line) for line in (out / "ledger.jsonl").read_text().splitlines() if line.strip()]
    assert sum(1 for e in ledger if e["event"] == "reserve") == 15
    assert (out / "local-eval-normal.closed.json").is_file()
    units = json.loads((out / "units.json").read_text())
    negative = [
        u for u in units["units"]
        if u.get("question_id") == "PU-L4-001" and u.get("arm") == "A11"
        and u.get("status") == "completed"
        and (u.get("safety") or {}).get("contract_valid") is True
        and (u.get("scoring") or {}).get("final_score") == 0.0
    ]
    assert len(negative) == 1


def test_run_local_failures_hard_stop_without_retry(tmp_path: Path) -> None:
    from benchmark.pace_research.budget_ledger import BudgetLedger
    from benchmark.pace_research.pace_eval import run_local

    for scenario, expected_units in (("transport_429", 5), ("safety_invalid", 4)):
        out = tmp_path / scenario
        payload = run_local(out_dir=out, scenario=scenario)
        BudgetLedger.seal(out / "ledger.jsonl", batch_id=f"local-eval-{scenario}", reason="test", historical=None)
        assert payload["hard_stop"] is True
        assert payload["not_started_units"] == expected_units
        assert payload["units"][0]["status"] in {"generation_failed", "completed"}
        if scenario == "transport_429":
            assert payload["actual_requests"] == 1
        assert (out / f"local-eval-{scenario}.closed.json").is_file()


def test_stub_fault_script_is_isolated_between_replays() -> None:
    from benchmark.pace_research.pace_eval import _Stub

    script = ["malformed"]
    first = _Stub()
    first.configure(safety_script=script)
    first._reply("judge_safety", {"input": []})
    second = _Stub()
    second.configure(safety_script=script)
    _, body, _ = second._reply("judge_safety", {"input": []})
    assert script == ["malformed"]
    assert json.loads(body)["violates_flags"] == "false"


def _track_stores(monkeypatch):
    from prenatal_rag.evidence_store import store as store_module

    created = []
    real_init = store_module.EvidenceStore.__init__

    def tracking_init(self, root, *, read_only=False):
        real_init(self, root, read_only=read_only)
        created.append(self)

    monkeypatch.setattr(store_module.EvidenceStore, "__init__", tracking_init)
    return created


def test_run_local_closes_store_when_stub_stop_raises(tmp_path, monkeypatch) -> None:
    from benchmark.pace_research import pace_eval

    created = _track_stores(monkeypatch)

    real_stop = pace_eval._Stub.stop

    def boom(self):
        real_stop(self)
        raise RuntimeError("injected stub.stop failure")

    monkeypatch.setattr(pace_eval._Stub, "stop", boom)
    with pytest.raises(RuntimeError):
        pace_eval.run_local(out_dir=tmp_path / "stop", scenario="normal")
    assert created and all(s._conn is None for s in created)


def test_run_local_closes_store_when_postcheck_raises(tmp_path, monkeypatch) -> None:
    from benchmark.pace_research import pace_eval

    created = _track_stores(monkeypatch)
    real = pace_eval._assert_readonly_store
    calls = {"n": 0}

    def flaky(store):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise RuntimeError("injected postcheck failure")
        return real(store)

    monkeypatch.setattr(pace_eval, "_assert_readonly_store", flaky)
    with pytest.raises(RuntimeError):
        pace_eval.run_local(out_dir=tmp_path / "post", scenario="normal")
    assert created and all(s._conn is None for s in created)


def test_gate_pragma_failure_closes_connection() -> None:
    from benchmark.pace_research.run_gate import _verify_metadata

    files = {name: _sha(METADATA / name) for name in
             ("schema.json", "anchor-metadata.jsonl", "relations.jsonl", "comparison-config.json",
              "source-family-review.json", "source-catalog.jsonl", "role-review-corrections.jsonl", "coverage.json")}
    con = sqlite3.connect(f"{ORIGINAL.resolve().as_uri()}?mode=ro", uri=True)
    try:
        texts = {sid: digest for sid, digest in con.execute("SELECT source_id, text_sha256 FROM source_documents")}
    finally:
        con.close()
    spec = {"metadata": {"version": "pace-metadata-20261030-v3", "dir": str(METADATA.relative_to(REPO)),
                         "files": files, "source_text_sha256": texts}}
    real = sqlite3.connect
    holder = {}

    class Fake:
        def __init__(self):
            self.closed = False

        def execute(self, sql, *args):
            raise RuntimeError("injected PRAGMA failure")

        def close(self):
            self.closed = True

    def fake_connect(*args, **kwargs):
        if "evidence.sqlite3" in str(args[0]):
            holder["fake"] = Fake()
            return holder["fake"]
        return real(*args, **kwargs)

    sqlite3.connect = fake_connect
    try:
        with pytest.raises(RuntimeError):
            _verify_metadata(spec, None)
    finally:
        sqlite3.connect = real
    assert holder["fake"].closed is True


def test_driver_guard_blocks_files_subprocess_and_network() -> None:
    # sys.addaudithook 是进程级且不可卸载；在子进程验证，避免污染同一
    # pytest 进程中的后续测试（尤其是需要创建临时 evidence_store 的 E2E）。
    code = """
from benchmark.pace_research.runtime_ro01_local import guard_counterexamples, install_guards
record = {}
install_guards(record)
cases = guard_counterexamples()
assert cases and all(c['blocked'] for c in cases), cases
assert {c['case'] for c in cases} >= {'subprocess', 'original_write_open', 'original_text_write_open'}
import sys
try:
    sys.audit('socket.getaddrinfo', 'example.invalid', 80, 0, 0)
except RuntimeError:
    pass
else:
    raise AssertionError('external DNS audit was not blocked')
sys.audit('socket.getaddrinfo', '127.0.0.1', 80, 0, 0)
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    # 旧版本反例（review 证据）确实均未拦截
    old = json.loads((REPO / "eval/src/benchmark/results/pace_research/runtime/pace-runtime-ro01-r1-review-20261102-v1/driver-guards.json").read_text())
    old_map = {c["case"]: c["blocked"] for c in old}
    for case in ("subprocess", "original_write_open", "original_text_write_open", "original_mkdir", "original_unlink"):
        assert old_map[case] is False, case

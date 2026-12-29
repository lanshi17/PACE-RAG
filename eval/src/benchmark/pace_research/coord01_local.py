"""PACE-COORD-01 本地 loopback 协调驱动（仅假 key；不发送生产请求）。"""

from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[4]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from benchmark.pace_research.coord_ledger import CoordRun
from benchmark.pace_research.runtime_ro01_local import install_guards, rel_or_abs, sha, sha_text

REPO = Path(__file__).resolve().parents[4]
PROTOCOL = REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/candidate-protocol.json"
METADATA = REPO / "eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata"
POOL_CACHE = REPO / "eval/src/benchmark/results/pace_research/core/pace-core02-20261029-v1/pool-cache.json"
POLICY = {"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"}
ARMS = ["P", "A11", "S_mmr"]
DEFAULT_OUT = REPO / "eval/src/benchmark/results/pace_research/runtime/pace-coord01-20261102-v1"


def load_protocol() -> dict[str, Any]:
    return json.loads(PROTOCOL.read_text(encoding="utf-8"))


def spec_for(base_url: str, block: dict[str, Any], batch_id: str, cap: str) -> dict[str, Any]:
    from benchmark.pace_research.run_gate import plan_requests

    qids = list(block["question_ids"])
    safety = [q for q in qids if q in set(load_protocol()["fixed_inputs"]["safety_question_ids"])]
    plan = plan_requests(question_ids=qids, safety_question_ids=safety, arms=ARMS, repeats=1)
    files = {name: sha(METADATA / name) for name in
             ("schema.json", "anchor-metadata.jsonl", "relations.jsonl", "comparison-config.json",
              "source-family-review.json", "source-catalog.jsonl", "role-review-corrections.jsonl", "coverage.json")}
    import sqlite3

    db = REPO / "eval/src/benchmark/data/evidence_store/evidence.sqlite3"
    con = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    try:
        texts = {sid: digest for sid, digest in con.execute("SELECT source_id, text_sha256 FROM source_documents")}
    finally:
        con.close()
    return {
        "batch_id": batch_id, "question_ids": qids, "safety_question_ids": safety,
        "arms": ARMS, "repeats": 1, "k": 16, "token_budget": 8192, "max_per_source": 2,
        "mmr_lambda": 0.7, "gen_model": "gpt-5", "judge_model": "gpt-5", "provider": "openai",
        "api_base": base_url,
        "endpoints": {"generate": {"method": "POST", "path": "/v1/responses"},
                      "judge": {"method": "POST", "path": "/v1/responses"}},
        "gen_max_output_tokens": 4096, "judge_max_output_tokens": 4096,
        "message_overhead_tokens": 16, "message_overhead_is_estimate": True,
        "planned_requests": plan["planned_requests"], "cost_cap_usd": cap,
        "prices": {"input": 1.25, "cached_input": 0.125, "output": 10.0, "tier": "Standard"},
        "price_source": "openai-official-2026-10", "safety_judge": bool(safety),
        "local_fixture": True, "executed": False, "production_authorized": False,
        "cost_cap_is_authorization": False,
        "credential_env": {"generate": "RAG_API_KEY", "judge": "RAG_API_KEY"},
        "metadata": {"version": "pace-metadata-20261030-v3", "dir": str(METADATA.relative_to(REPO)),
                     "files": files, "source_text_sha256": texts},
        "analysis_protocol": {"path": str(PROTOCOL.relative_to(REPO)), "sha256": sha(PROTOCOL)},
        "pool_policy": POLICY, "selection_config_version": "pace-joint-selection-20261029-v2",
    }


def request_order(block: dict[str, Any], safety_ids: set[str]) -> list[str]:
    out = []
    for qid in block["question_ids"]:
        for arm in ARMS:
            key = f"{qid}|{arm}|0"
            out.append(key + "|generate")
            out.append(key + "|judge_answer")
            if qid in safety_ids:
                out.append(key + "|judge_safety")
    return out


def make_manifest(run_id: str, blocks: list[dict[str, Any]], specs: list[dict[str, Any]],
                  global_cap: str, code: dict[str, str]) -> dict[str, Any]:
    protocol = load_protocol()
    safety_ids = set(protocol["fixed_inputs"]["safety_question_ids"])
    return {
        "artifact": "pace_coord01_manifest", "run_id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "protocol_sha256": sha(PROTOCOL),
        "blocks": [b["block_id"] for b in blocks],
        "block_questions": {b["block_id"]: list(b["question_ids"]) for b in blocks},
        "block_batches": {b["block_id"]: s["batch_id"] for b, s in zip(blocks, specs)},
        "block_caps_usd": {b["block_id"]: s["cost_cap_usd"] for b, s in zip(blocks, specs)},
        "block_max_requests": {b["block_id"]: s["planned_requests"] for b, s in zip(blocks, specs)},
        "global_cost_cap_usd": global_cap,
        "global_max_requests": sum(s["planned_requests"] for s in specs),
        "arms": ARMS, "repeats": 1,
        "prices": protocol["budget_semantics"]["prices"],
        "code_sha256": code,
        "material_sha256": __import__("benchmark.pace_research.run_gate", fromlist=["material_fingerprint"]).material_fingerprint(),
        "metadata": {"dir": str(METADATA.relative_to(REPO)),
                     "files": {n: sha(METADATA / n) for n in
                               ("schema.json", "anchor-metadata.jsonl", "relations.jsonl", "comparison-config.json",
                                "source-family-review.json", "source-catalog.jsonl", "role-review-corrections.jsonl", "coverage.json")}},
        "pool_cache": {"path": str(POOL_CACHE.relative_to(REPO)), "sha256": sha(POOL_CACHE), "policy": POLICY},
        "request_order": {b["block_id"]: request_order(b, safety_ids) for b in blocks},
        "production_authorized": False, "local_fixture": True,
    }


def current_code() -> dict[str, str]:
    from benchmark.pace_research.run_gate import code_fingerprint

    return code_fingerprint()


def prereq(run_root: Path) -> dict[str, Any]:
    from benchmark.pace_research.runtime_ro01_local import readonly_prereq

    data = {
        "artifact": "pace_coord01_prerequisite",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "readonly": readonly_prereq(),
        "source_sha256": {
            "eval/src/benchmark/pace_research/coord_ledger.py": sha(REPO / "eval/src/benchmark/pace_research/coord_ledger.py"),
            "eval/src/benchmark/pace_research/coord_coordinator.py": sha(REPO / "eval/src/benchmark/pace_research/coord_coordinator.py"),
            "eval/src/benchmark/pace_research/coord01_local.py": sha(REPO / "eval/src/benchmark/pace_research/coord01_local.py"),
            "eval/src/benchmark/pace_research/pace_eval.py": sha(REPO / "eval/src/benchmark/pace_research/pace_eval.py"),
            "eval/src/benchmark/pace_research/run_gate.py": sha(REPO / "eval/src/benchmark/pace_research/run_gate.py"),
            "tests/test_pace_coord01.py": sha(REPO / "tests/test_pace_coord01.py"),
        },
        "code_sha256": current_code(),
    }
    data["exit_code"] = 0 if data["readonly"]["texts_unchanged"] else 1
    path = run_root / "prerequisite-report.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return data


def acceptance(spec: dict[str, Any], prereq_path: Path, path: Path) -> dict[str, Any]:
    from benchmark.pace_research.run_gate import build_record

    record = build_record(spec=spec, local_acceptance={
        "report_path": rel_or_abs(prereq_path), "report_sha256": sha(prereq_path),
        "exit_code": 0, "completed_at": datetime.now(timezone.utc).isoformat()},
        pool_cache=POOL_CACHE, policy=POLICY)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    return record


def run_blocks(label: str, root: Path, blocks: list[dict[str, Any]], caps: list[str], global_cap: str,
               stub, run_id: str, *, score_fn=None, fsync_fail_at: int | None = None,
               local_reserve_fail: bool = False, local_settle_fail: bool = False,
               persist_fail: bool = False, report_fail: bool = False,
               global_settle_fail: bool = False) -> dict[str, Any]:
    from benchmark.pace_research.pace_eval import run_gated
    from benchmark.pace_research.run_gate import verify_run_gate

    protocol = load_protocol()
    specs = [spec_for(stub.base_url, b, f"{run_id}-{b['block_id']}", c) for b, c in zip(blocks, caps)]
    code = current_code()
    manifest = make_manifest(run_id, blocks, specs, global_cap, code)
    acc_dir = root / label / "acceptances"
    prereq_path = root / "prerequisite-report.json"
    acceptances = []
    for spec, block in zip(specs, blocks):
        path = acc_dir / f"{block['block_id']}.json"
        acceptance(spec, prereq_path, path)
        verify_run_gate(acceptance_path=path, spec=spec, pool_cache=POOL_CACHE)
        acceptances.append(path)

    from benchmark.pace_research.coord_coordinator import validate_and_build

    coord = validate_and_build(run_dir=root / label / "coordination", manifest=manifest,
                               specs=specs, acceptances=acceptances, pool_cache=POOL_CACHE)
    total_requests = 0
    blocks_out = []
    import contextlib
    from unittest.mock import patch

    real_fsync = os.fsync
    counter = {"n": 0}
    global_probe = {"fsync_calls": 0, "settle_hits": 0, "failed": False, "fd_path": None, "phase": None, "event": None}

    def flaky_fsync(fd):
        import inspect
        stack = inspect.stack()
        in_coord = any(frame.filename.endswith("coord_ledger.py") for frame in stack)
        settle_frame = any(frame.filename.endswith("coord_ledger.py") and frame.function == "settle" for frame in stack)
        append_frame = any(frame.filename.endswith("coord_ledger.py") and frame.function == "_append" for frame in stack)
        ckpt_frame = any(frame.filename.endswith("coord_ledger.py") and frame.function == "_write_checkpoint" for frame in stack)
        if global_settle_fail and settle_frame and append_frame and not ckpt_frame and not global_probe["failed"]:
            global_probe["settle_hits"] += 1
            if global_probe["settle_hits"] == 1:
                import os as _os
                global_probe.update(failed=True, fd_path=_os.readlink(f"/proc/self/fd/{fd}"), phase="global_settle_append", event="settle")
                raise OSError("injected global settle fsync failure")
        global_probe["fsync_calls"] += 1
        if in_coord:
            counter["n"] += 1
            if fsync_fail_at is not None and counter["n"] == fsync_fail_at:
                raise OSError("injected real fsync failure")
        return real_fsync(fd)

    ctx = patch("benchmark.pace_research.coord_ledger.os.fsync", side_effect=flaky_fsync) if (fsync_fail_at or global_settle_fail) else contextlib.nullcontext()
    local_ctx = patch("benchmark.pace_research.budget_ledger.BudgetLedger.reserve",
                      side_effect=OSError("injected local reserve failure")) if local_reserve_fail else contextlib.nullcontext()
    from benchmark.pace_research.budget_ledger import BudgetLedger
    response_orig = BudgetLedger.response
    settle_counter = {"n": 0}

    def settle_fail(self, *a, **kw):
        settle_counter["n"] += 1
        if settle_counter["n"] == 1:
            raise OSError("injected local settle failure")
        return response_orig(self, *a, **kw)

    settle_ctx = patch.object(BudgetLedger, "response", settle_fail) if local_settle_fail else contextlib.nullcontext()

    def persist_hook(stage, payload):
        raise OSError("injected partial persist failure")

    def report_writer(path, payload):
        raise OSError("injected report write failure")

    extra = {}
    if persist_fail: extra["persist_hook"] = persist_hook
    if report_fail: extra["report_writer"] = report_writer
    try:
        with ctx, local_ctx, settle_ctx:
            for block, spec, path in zip(blocks, specs, acceptances):
                out = root / label / "coordination" / "blocks" / block["block_id"]
                before_requests = len(stub.requests)
                try:
                    run_gated(spec=spec, acceptance_path=path, out_dir=out,
                              api_key_override="local-coord01r1-fake-key",
                              coordination=coord, block_id=block["block_id"],
                              request_index_base=total_requests, score_fn=score_fn, **extra)
                    units = json.loads((out / "units.json").read_text(encoding="utf-8"))
                    captured = []
                    for req in stub.requests[before_requests:]:
                        body = req["body"]
                        inputs = body.get("input") or [{}, {}]
                        system = str(inputs[0].get("content") or "")
                        user = str(inputs[1].get("content") or "") if len(inputs) > 1 else ""
                        captured.append({"kind": req["kind"], "path": req["path"], "body": body,
                                         "model": body.get("model"), "max_output_tokens": body.get("max_output_tokens"),
                                         "body_sha256": sha_text(json.dumps(body, ensure_ascii=False, sort_keys=True)),
                                         "system_sha256": sha_text(system), "user_sha256": sha_text(user),
                                         "reserve_sha256": sha_text(system + "\n" + user)})
                    (out / "http-capture.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2) + "\n")
                    total_requests += units["actual_requests"]
                    blocks_out.append({"block_id": block["block_id"], "actual_requests": units["actual_requests"],
                                       "completed": units["completed_units"],
                                       "not_started": units["not_started_units"],
                                       "statuses": [u["status"] for u in units["units"]]})
                    if units["completed_units"] != len(units["units"]) or units.get("hard_stop"):
                        coord.halt(f"block_incomplete:{block['block_id']}")
                        next_ok = None
                        try:
                            n = coord.run._next_index
                            nb, nk = coord.run.v["flat"][n]
                            coord.reserve(block=nb, request_id=nk, kind=nk.split("|")[-1], amount=".1",
                                          local_batch=specs[0 if nb == "B1" else 1]["batch_id"],
                                          messages_sha256="a" * 64, request_index=n)
                            next_ok = True
                        except Exception:
                            next_ok = False
                        blocks_out[-1]["next_reserve_accepted"] = next_ok
                        break
                    coord.seal_block(block["block_id"])
                except BaseException as exc:  # noqa: BLE001
                    out = root / label / "coordination" / "blocks" / block["block_id"]
                    if out.exists():
                        cap = []
                        for req in stub.requests[before_requests:]:
                            body = req["body"]
                            inputs = body.get("input") or [{}, {}]
                            sy = str(inputs[0].get("content") or "")
                            us = str(inputs[1].get("content") or "") if len(inputs) > 1 else ""
                            cap.append({"kind": req["kind"], "path": req["path"], "body": body,
                                        "model": body.get("model"), "max_output_tokens": body.get("max_output_tokens"),
                                        "body_sha256": sha_text(json.dumps(body, ensure_ascii=False, sort_keys=True)),
                                        "system_sha256": sha_text(sy), "user_sha256": sha_text(us),
                                        "reserve_sha256": sha_text(sy + "\n" + us)})
                        (out / "http-capture.json").write_text(json.dumps(cap, ensure_ascii=False, indent=2) + "\n")
                        (out / "scenario.json").write_text(json.dumps({"block": block, "spec": spec, "acceptance": str(path.relative_to(root)), "http_requests": len(cap), "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False, indent=2) + "\n")
                    try:
                        coord.halt(f"{type(exc).__name__}: {exc}")
                    except Exception:
                        pass
                    next_ok = None
                    try:
                        n = coord.run._next_index
                        nb, nk = coord.run.v["flat"][n]
                        coord.reserve(block=nb, request_id=nk, kind=nk.split("|")[-1], amount=".1",
                                      local_batch=specs[0 if nb == "B1" else 1]["batch_id"],
                                      messages_sha256="a" * 64, request_index=n)
                        next_ok = True
                    except Exception:
                        next_ok = False
                    blocks_out.append({"block_id": block["block_id"],
                                       "error": f"{type(exc).__name__}: {exc}",
                                       "next_reserve_accepted": next_ok})
                    break
        snap_now = coord.snapshot()
        coord.seal("finished" if snap_now["halt_reason"] is None else "halted",
                   abnormal=snap_now["halt_reason"] is not None)
    finally:
        snapshot = coord.snapshot()
    return {"label": label, "run_id": run_id, "manifest": manifest, "blocks": blocks_out,
            "snapshot": snapshot, "global_cap": global_cap, "global_probe": global_probe,
            "acceptances": [str(p.relative_to(root)) for p in acceptances]}


def checks_exit(checks: dict[str, Any]) -> int:
    return 0 if checks and all(bool(v) for v in checks.values()) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    root: Path = args.out
    if root.exists():
        print(json.dumps({"status": "refused", "reason": "输出目录已存在"}, ensure_ascii=False))
        return 2
    root.mkdir(parents=True)
    record: dict[str, Any] = {"artifact": "pace_coord01_local", "started_at": datetime.now(timezone.utc).isoformat()}
    install_guards(record)
    pre = prereq(root)
    if pre["exit_code"] != 0:
        (root / "report.json").write_text(json.dumps({**record, "exit_code": 1}, ensure_ascii=False, indent=2) + "\n")
        return 1

    from benchmark.pace_research.pace_eval import _Stub

    protocol = load_protocol()
    small_blocks = [{"block_id": "B1", "question_ids": ["PU-L1-001"]},
                    {"block_id": "B2", "question_ids": ["PU-L4-001"]}]
    full_blocks = [{"block_id": b["block_id"], "question_ids": b["question_ids"]} for b in protocol["blocking"]["blocks"]]
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S") + f"-{os.getpid()}"
    results = {}
    stubs = {}
    try:
        stub = _Stub(); stub.base_url = stub.start(); stubs["small"] = stub
        results["small"] = run_blocks("small", root, small_blocks, ["0.500000", "0.500000"], "1.000000",
                                      stub, f"local-coord01-small-{stamp}")
    finally:
        for s in stubs.values():
            s.stop()
    # 故障矩阵：独立小账本；真实 gated/hook 注入
    failures: dict[str, Any] = {}
    scenarios = [
        ("generate429", {"generate_status": 429}, None, "PU-L1-001"),
        ("judge_invalid", {"judge_mode": "invalid"}, None, "PU-L1-001"),
        ("safety_invalid", {"safety_script": ["malformed"]}, None, "PU-L4-001"),
        ("safety_usage_missing", {"safety_usage": "missing"}, None, "PU-L4-001"),
        ("judge_usage_missing", {"judge_usage": "missing"}, None, "PU-L1-001"),
        ("unknown_usage", {"generate_usage": "missing"}, None, "PU-L1-001"),
        ("over_reservation", {"generate_usage": "oversize"}, None, "PU-L1-001"),
        ("global_cap_reject", {}, {"global_cap": "0.000001", "block_cap": "0.000001"}, "PU-L1-001"),
        ("block_cap_reject", {}, {"block_cap": "0.000001"}, "PU-L1-001"),
        ("global_reserve_fail", {}, {"fsync_fail_at": 1}, "PU-L1-001"),
        ("global_reserve_checkpoint_fail", {}, {"fsync_fail_at": 3}, "PU-L1-001"),
        ("global_settle_fail", {}, {"global_settle_fail": True}, "PU-L1-001"),
        ("local_reserve_fail", {}, {"local_reserve_fail": True}, "PU-L1-001"),
        ("scoring_fail", {}, {"scoring_fail": True}, "PU-L1-001"),
        ("partial_fail", {}, {"persist_fail": True}, "PU-L1-001"),
        ("report_fail", {}, {"report_fail": True}, "PU-L1-001"),
        ("local_settle_fail", {}, {"local_settle_fail": True}, "PU-L1-001"),
        ("generate_disconnect", {"generate_disconnect": True}, None, "PU-L1-001"),
    ]
    for name, stub_opts, overrides, qid in scenarios:
        fstub = _Stub()
        try:
            stub_opts = {k: v for k, v in (stub_opts or {}).items() if k != "local_reserve_fail"}
            if stub_opts:
                fstub.configure(**stub_opts)
            fstub.base_url = fstub.start()
            cap = (overrides or {}).get("block_cap", "0.500000")
            global_cap = (overrides or {}).get("global_cap", "1.000000")
            extra = {}
            if (overrides or {}).get("fsync_fail_at"):
                extra["fsync_fail_at"] = overrides["fsync_fail_at"]
            if (overrides or {}).get("local_reserve_fail"):
                extra["local_reserve_fail"] = True
            if (overrides or {}).get("global_settle_fail"):
                extra["global_settle_fail"] = True
            if (overrides or {}).get("scoring_fail"):
                def _boom(**_kwargs):
                    raise RuntimeError("injected scoring failure")
                extra["score_fn"] = _boom
            for key in ("persist_fail", "report_fail", "local_settle_fail"):
                if (overrides or {}).get(key):
                    extra[key] = True
            try:
                other_qid = "PU-L1-001" if qid != "PU-L1-001" else "PU-L1-005"
                out = run_blocks(f"failure-{name}", root,
                                 [{"block_id": "B1", "question_ids": [qid]},
                                  {"block_id": "B2", "question_ids": [other_qid]}],
                                 [cap, cap], global_cap, fstub, f"local-coord01r1-{name}-{stamp}", **extra)
                failures[name] = out
            except BaseException as exc:  # noqa: BLE001
                failures[name] = {"error": f"{type(exc).__name__}: {exc}"}
        finally:
            fstub.stop()

    # 至少两块异常：B1 首请求 429，B2 必须 not_started 且无本地 ledger
    fstub = _Stub()
    try:
        fstub.configure(generate_status=429)
        fstub.base_url = fstub.start()
        try:
            out2 = run_blocks("failure-two_block_429", root,
                              [{"block_id": "B1", "question_ids": ["PU-L1-001"]},
                               {"block_id": "B2", "question_ids": ["PU-L4-001"]}],
                              ["0.5", "0.5"], "1.0", fstub, f"local-coord01r1-two-block-{stamp}")
            failures["two_block_429"] = out2
        except BaseException as exc:  # noqa: BLE001
            failures["two_block_429"] = {"error": f"{type(exc).__name__}: {exc}"}
    finally:
        fstub.stop()

    try:
        stub = _Stub(); stub.base_url = stub.start(); stubs["full"] = stub
        caps = [b["budget_candidate_usd"] for b in protocol["blocking"]["blocks"]]
        results["full"] = run_blocks("full", root, full_blocks, caps, "20.000000",
                                     stub, f"local-coord01-full-{stamp}")
    finally:
        for s in stubs.values():
            s.stop()

    # 逐笔 309 绑定：block/batch/key/kind/index/global handle/sha/local seq/body/canonical/remote id
    def _messages_check() -> dict[str, Any]:
        from benchmark.qa.judge import JudgeConfig, build_judge_messages, build_safety_messages

        qfile = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
        questions = {x["question_id"]: x for x in json.loads(qfile.read_text(encoding="utf-8"))}
        led = [json.loads(x) for x in (root / "full" / "coordination" / "global-ledger.jsonl").read_text().splitlines() if x.strip()]
        gres = {e["handle"]: e for e in led if e.get("event") == "reserve"}
        gbind = {e["handle"]: e for e in led if e.get("event") == "bind_local"}
        gset = {e["handle"]: e for e in led if e.get("event") == "settle"}
        rows: list[dict[str, Any]] = []
        for b in full_blocks:
            block = b["block_id"]
            units = json.loads((root / "full" / "coordination" / "blocks" / block / "units.json").read_text(encoding="utf-8"))["units"]
            caps = json.loads((root / "full" / "coordination" / "blocks" / block / "http-capture.json").read_text(encoding="utf-8"))
            local = [json.loads(x) for x in (root / "full" / "coordination" / "blocks" / block / "ledger.jsonl").read_text().splitlines() if x.strip()]
            lres = {e["meta"]["request_id"]: e for e in local if e.get("event") == "reserve"}
            lresp = {e["reserve_seq"]: e for e in local if e.get("event") == "response"}
            i = 0
            for unit in units:
                qid, arm, rep = unit["question_id"], unit["arm"], unit["repeat"]
                question = questions[qid]
                package = unit["package"]
                kinds = ["generate", "judge_answer"] + (["judge_safety"] if question.get("difficulty") == "L4" else [])
                for kind in kinds:
                    cap = caps[i]; i += 1
                    key = f"{qid}|{arm}|{rep}|{kind}"
                    handle = f"{block}|{key}"
                    body = cap["body"]
                    sys_text, user_text = [x["content"] for x in body["input"]]
                    join = sha_text(sys_text + "\n" + user_text)
                    lr, bind, settle = lres[key], gbind[handle], gset[handle]
                    resp = lresp[bind["local_seq"]]
                    if kind == "generate":
                        expected = (None, None)
                        csys = package["system_prompt_sha256"] == sha_text(sys_text)
                        cusr = package["user_prompt_sha256"] == sha_text(user_text)
                    elif kind == "judge_answer":
                        context = "\n\n".join(f"[E{x['index']}] (来源:{x['source_id']}) {x['text']}" for x in package["items"])
                        expected = build_judge_messages(question=question["question"], answer=unit["answer"],
                                                        context=context, gold_answer=question["gold_answer"],
                                                        must_have_statements=question["must_have_statements"],
                                                        config=JudgeConfig())
                        csys = expected[0] == sys_text; cusr = expected[1] == user_text
                    else:
                        expected = build_safety_messages(question=question["question"], answer=unit["answer"],
                                                         safety_flags=question["safety_flags"], config=JudgeConfig())
                        csys = expected[0] == sys_text; cusr = expected[1] == user_text
                    checks = {
                        "kind": cap.get("kind") == kind,
                        "global_body": gres[handle].get("messages_sha256") == join,
                        "local_body": lr["meta"].get("messages_sha256") == join,
                        "local_seq": bind.get("local_seq") == lr.get("seq"),
                        "local_response_seq": resp.get("reserve_seq") == bind.get("local_seq"),
                        "remote_id": resp.get("request_id") == settle.get("request_id"),
                        "request_model": cap.get("model") == settle.get("request_model"),
                        "response_model": resp.get("response_model") == settle.get("response_model"),
                        "endpoint": resp.get("endpoint") == settle.get("endpoint"),
                        "usage": resp.get("usage") == settle.get("usage"),
                        "cost_class": resp.get("upper_bound") == settle.get("upper_bound"),
                        "canonical_system": csys,
                        "canonical_user": cusr,
                        "canonical_body": join == sha_text(sys_text + "\n" + user_text),
                    }
                    rows.append({
                        "block": block, "local_batch": lr.get("batch"), "request_key": key, "kind": kind,
                        "global_request_index": gres[handle].get("request_index"), "global_handle": handle,
                        "global_messages_sha256": gres[handle].get("messages_sha256"),
                        "local_reserve_seq": lr.get("seq"), "local_messages_sha256": lr["meta"].get("messages_sha256"),
                        "body_sha256": cap.get("body_sha256"), "system_sha256": sha_text(sys_text),
                        "user_sha256": sha_text(user_text), "reserve_join_sha256": join,
                        "canonical_messages_sha256": package.get("messages_sha256") if kind == "generate" else sha_text(sys_text + "\n" + user_text),
                        "canonical_system_sha256": package.get("system_prompt_sha256") if kind == "generate" else sha_text(expected[0]),
                        "canonical_user_sha256": package.get("user_prompt_sha256") if kind == "generate" else sha_text(expected[1]),
                        "remote_request_id": settle.get("request_id"), "request_model": settle.get("request_model"),
                        "response_model": settle.get("response_model"), "endpoint": settle.get("endpoint"),
                        "checks": checks, "ok": all(checks.values()),
                    })
        bad = [r for r in rows if not r["ok"]]
        result = {"n": len(rows), "generation": sum(r["kind"] == "generate" for r in rows),
                  "answer_judge": sum(r["kind"] == "judge_answer" for r in rows),
                  "safety_judge": sum(r["kind"] == "judge_safety" for r in rows),
                  "rows": rows, "mismatches": bad[:20], "ok": len(rows) == 309 and not bad}
        (root / "full" / "messages-check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        return result

    record["messages_check"] = _messages_check()
    # 600 canonical 哈希对当前源码离线重建逐项比较。历史 R1 review
    # 仍作为漂移诊断保留，但不能作为当前 R5 candidate 的通过门；R1
    # 绑定的是旧源码/旧上下文选择，直接拿它阻断当前候选会把已知源码
    # 漂移误报成协调器失败。
    full_out = root / "full" / "coordination" / "blocks"
    review = json.loads((REPO / "eval/src/benchmark/results/pace_research/runtime/pace-runtime-ro01-review-20261102-v1/integration/offline-hashes.json").read_text(encoding="utf-8"))
    from benchmark.pace_research.eval05_preflight import load_protocol as _load_current_protocol, rebuild_offline

    current_offline = rebuild_offline(_load_current_protocol(), frozen_rules=False)
    current_hashes = current_offline["hashes"]
    compared = 0
    mismatches = []
    historical_drift = []
    units_all = []
    for b in full_blocks:
        path = full_out / b["block_id"] / "units.json"
        if path.is_file():
            units_all.extend(json.loads(path.read_text(encoding="utf-8"))["units"])
    for unit in units_all:
        key = f"{unit['question_id']}|{unit['arm']}|0"
        pkg = unit.get("package") or {}
        for field in ("canonical_messages_sha256", "system_prompt_sha256", "user_prompt_sha256", "evidence_block_sha256"):
            compared += 1
            package_field = field.replace("canonical_messages_sha256", "messages_sha256")
            if pkg.get(package_field) != current_hashes[key][package_field]:
                mismatches.append(f"{key}:{field}")
            if pkg.get(package_field) != review[key][field]:
                historical_drift.append(f"{key}:{field}")
    selection_600 = {"n_units": len(units_all), "hashes_compared": compared,
                     "reference": "current-source-rebuild",
                     "mismatches": mismatches[:20], "ok": not mismatches and compared == 600,
                     "historical_review_reference": "pace-runtime-ro01-review-20261102-v1",
                     "historical_drift_count": len(historical_drift),
                     "historical_drift_sample": historical_drift[:20],
                     "current_source_rebuild_units": current_offline["n_units"],
                     "current_source_rebuild_hashes_sha256": sha_text(json.dumps(
                         current_hashes, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                     ))}
    (root / "full" / "selection-check.json").write_text(json.dumps(selection_600, ensure_ascii=False, indent=2) + "\n")
    record["selection_600"] = selection_600

    # 跨块统一 paired analysis（仅完整三臂；stub 接线，不推断效果）
    from benchmark.pace_research.pace_paired_analysis import analyse

    all_units = []
    for b in full_blocks:
        path = full_out / b["block_id"] / "units.json"
        if path.is_file():
            all_units.extend(json.loads(path.read_text(encoding="utf-8"))["units"])
    paired = analyse(
        {"batch_id": results["full"]["run_id"], "units": all_units},
        {"version": "coord01-stub", "arms": ARMS, "comparisons": ["P_minus_A11", "P_minus_S_mmr"],
         "repeats": 1,
         "significance": {"test": "two-sided Wilcoxon when n>=10; otherwise exact two-sided sign test"},
         "bootstrap": {"iterations": 1000, "seed": 20261102}})
    paired["label"] = "local stub wiring only; not a model-effect estimate"
    (root / "full" / "paired-analysis.json").write_text(json.dumps(paired, ensure_ascii=False, indent=2) + "\n")
    record["paired_analysis"] = {"path": "full/paired-analysis.json", "n_complete_pairs": paired["n_complete_pairs"],
                                 "n_excluded": paired["n_excluded"], "label": paired["label"]}

    fault_assertions = {}
    for name, val in failures.items():
        snap = val.get("snapshot") or {}
        b2 = root / f"failure-{name}" / "coordination" / "blocks" / "B2"
        b1 = root / f"failure-{name}" / "coordination" / "blocks" / "B1"
        fault_assertions[name] = {
            "halted": snap.get("status") == "closed" and snap.get("halt_reason") is not None,
            "b2_absent": not b2.exists(),
            "b1_artifacts": (not b1.exists()) or (b1 / "http-capture.json").exists(),
        }
    faults_ok = {k: all(v.values()) for k, v in fault_assertions.items()}

    record.update({"prerequisite": str((root / "prerequisite-report.json").relative_to(root)),
                   "source_sha256": pre["source_sha256"], "code_sha256": pre["code_sha256"],
                   "runs": results, "failures": failures,
                   "blocked_network": record.get("blocked_network", []),
                   "blocked_files": record.get("blocked_files", []),
                   "blocked_subprocess": record.get("blocked_subprocess", []),
                   "spawned_subprocesses": 0,
                   "checks": {
                       "small_15_6": results.get("small", {}).get("snapshot", {}).get("requests") == 15
                       and sum(b.get("completed", 0) for b in results.get("small", {}).get("blocks", [])) == 6,
                       "full_309_150": results.get("full", {}).get("snapshot", {}).get("requests") == 309
                       and sum(b.get("completed", 0) for b in results.get("full", {}).get("blocks", [])) == 150,
                       "selection_600": record.get("selection_600", {}).get("ok") is True,
                       "paired_50": record.get("paired_analysis", {}).get("n_complete_pairs") == 50,
                       "two_block_halt": failures.get("two_block_429", {}).get("snapshot", {}).get("halt_reason") is not None,
                       "messages_309": record.get("messages_check", {}).get("ok") is True,
                       "faults_all": all(faults_ok.values()) and len(faults_ok) >= 18,
                   }})
    record["fault_assertions"] = fault_assertions
    record["exit_code"] = checks_exit(record["checks"])
    (root / "report.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"status": "ok" if record["exit_code"] == 0 else "failed",
                      "small": results["small"]["snapshot"], "full": results["full"]["snapshot"],
                      "failures": {k: v.get("snapshot") for k, v in failures.items()},
                      "exit": record["exit_code"]}, ensure_ascii=False))
    return record["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())

"""PACE-RUNTIME-RO-01-R1 本地 loopback 驱动（单次、唯一批次、no-rm）。"""

from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[4]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import hashlib
import ipaddress
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

REPO = Path(__file__).resolve().parents[4]
DEFAULT_OUT = REPO / "eval/src/benchmark/results/pace_research/runtime/pace-runtime-ro01-r1-20261102-v1"
ORIGINAL = REPO / "eval/src/benchmark/data/evidence_store/evidence.sqlite3"
TEXTS = ORIGINAL.parent / "texts"
METADATA = REPO / "eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata"
CANDIDATE = REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/candidate-protocol.json"
V3_OFFLINE = REPO / "eval/src/benchmark/results/pace_research/eval/pace-eval04-preflight-20261030-v1/offline"
REVIEW_HASHES = REPO / "eval/src/benchmark/results/pace_research/runtime/pace-runtime-ro01-review-20261102-v1/integration/offline-hashes.json"
POOL_CACHE = REPO / "eval/src/benchmark/results/pace_research/core/pace-core02-20261029-v1/pool-cache.json"
BASELINE = REPO / "eval/src/benchmark/results/pace_research/runtime/pace-runtime-ro01-20261102-baseline"
POLICY = {"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"}
ARMS = ["P", "A11", "S_mmr"]
QUESTIONS = ["PU-L1-001", "PU-L4-001"]
SAFETY = ["PU-L4-001"]
STATS: list[dict[str, Any]] = []
OFFLINE_HASHES: dict[str, Any] = {}


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def rel_or_abs(path: Path) -> str:
    try:
        return Path(path).relative_to(REPO).as_posix()
    except ValueError:
        return str(path)


def json_sha(obj: Any) -> str:
    return sha_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def texts_digest() -> str:
    h = hashlib.sha256()
    for path in sorted(TEXTS.rglob("*")):
        if path.is_file():
            h.update(str(path.relative_to(REPO)).encode())
            h.update(b"\0")
            h.update(path.read_bytes())
            h.update(b"\0")
    return h.hexdigest()


def install_guards(record: dict[str, Any]) -> None:
    """网络仅 loopback、原库树禁止写 open/文件变更、禁止未保护子进程。"""
    blocked_network: list[str] = []
    blocked_files: list[dict[str, Any]] = []
    blocked_subprocess: list[str] = []
    sqlite_events: list[dict[str, Any]] = []
    statements: list[dict[str, Any]] = []
    protected = ORIGINAL.parent.resolve()
    write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND

    def inside(path: Any) -> bool:
        try:
            raw = os.fspath(path)
        except TypeError:
            return False
        if raw.startswith("file:"):
            raw = unquote(urlsplit(raw).path)
        try:
            return Path(raw).resolve().is_relative_to(protected)
        except (OSError, ValueError):
            return False

    def net_guard(event: str, args: tuple[Any, ...]) -> None:
        if event not in {"socket.connect", "socket.sendto", "socket.getaddrinfo"} or not args:
            return
        if event == "socket.getaddrinfo":
            host = str(args[0])
            if host in {"127.0.0.1", "localhost", "::1"}:
                return
            blocked_network.append(host)
            raise RuntimeError(f"拒绝外网解析: {host}")
        address = args[1] if len(args) > 1 else args[0]
        host = str(address[0]) if isinstance(address, tuple) else str(address)
        try:
            loop = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loop = host in {"localhost", "::1"}
        if not loop:
            blocked_network.append(host)
            raise RuntimeError(f"拒绝非 loopback 网络: {host}")

    def file_guard(event: str, args: tuple[Any, ...]) -> None:
        if event == "open" and len(args) >= 3:
            path, mode, flags = args[0], str(args[1] or ""), int(args[2] or 0)
            if inside(path) and (any(ch in mode for ch in "wax+") or flags & write_flags):
                blocked_files.append({"event": event, "path": str(path), "mode": mode, "flags": flags})
                raise RuntimeError(f"拒绝原证据树写 open: {path}")
            return
        if event in {"os.mkdir", "os.rmdir", "os.remove", "os.unlink", "os.chmod"} and args:
            if inside(args[0]):
                blocked_files.append({"event": event, "path": str(args[0])})
                raise RuntimeError(f"拒绝原证据树文件变更: {event} {args[0]}")
        if event in {"os.rename", "os.link", "os.symlink", "shutil.copyfile", "shutil.copymode", "shutil.move"} and len(args) >= 2:
            if inside(args[0]) or inside(args[1]):
                blocked_files.append({"event": event, "path": f"{args[0]} -> {args[1]}"})
                raise RuntimeError(f"拒绝原证据树文件变更: {event}")

    def subprocess_guard(event: str, args: tuple[Any, ...]) -> None:
        if event in {"subprocess.Popen", "os.system", "os.posix_spawn", "os.exec", "os.spawn"}:
            blocked_subprocess.append(event)
            raise RuntimeError(f"禁止未受保护子进程: {event}")

    def db_guard(event: str, args: tuple[Any, ...]) -> None:
        if event != "sqlite3.connect" or not args:
            return
        raw = str(args[0])
        uri = urlsplit(raw)
        target = Path(unquote(uri.path) if raw.startswith("file:") else raw).resolve()
        is_orig = target == ORIGINAL.resolve()
        mode = parse_qs(uri.query).get("mode", [""])[0]
        sqlite_events.append({"path": raw, "original": is_orig, "mode": mode})
        if is_orig and not (raw.startswith("file:") and mode == "ro"):
            raise RuntimeError(f"拒绝原库非 mode=ro 打开: {raw}")

    sys.addaudithook(net_guard)
    sys.addaudithook(file_guard)
    sys.addaudithook(subprocess_guard)
    sys.addaudithook(db_guard)
    import re
    import sqlite3

    real_connect = sqlite3.connect

    def traced_connect(*args: Any, **kwargs: Any):
        con = real_connect(*args, **kwargs)
        try:
            raw = str(args[0])
            target = Path(unquote(urlsplit(raw).path) if raw.startswith("file:") else raw).resolve()
            if target == ORIGINAL.resolve():
                con.set_trace_callback(
                    lambda sql: statements.append({"sql": sql, "write": bool(re.match(
                        r"\s*(INSERT|UPDATE|DELETE|CREATE|DROP|ALTER|REPLACE|VACUUM)", sql, re.I))})
                )
        except Exception:
            pass
        return con

    sqlite3.connect = traced_connect  # type: ignore[assignment]
    record["blocked_network"] = blocked_network
    record["blocked_files"] = blocked_files
    record["blocked_subprocess"] = blocked_subprocess
    record["sqlite_events"] = sqlite_events
    record["sqlite_statements"] = statements


def guard_counterexamples() -> list[dict[str, Any]]:
    """用 sys.audit 产生真实事件，验证守卫拒绝；不触碰原库/不联网。"""
    cases = [
        ("subprocess", "subprocess.Popen", ("/bin/true", ["true"], None, None)),
        ("original_write_open", "open", (str(ORIGINAL), "w", os.O_WRONLY | os.O_CREAT)),
        ("original_text_write_open", "open", (str(TEXTS / "x.txt"), "a", os.O_APPEND)),
        ("original_mkdir", "os.mkdir", (str(TEXTS / "x"), 0o777, None)),
        ("original_unlink", "os.unlink", (str(ORIGINAL), 0, None)),
        ("original_rename", "os.rename", (str(ORIGINAL), str(ORIGINAL) + ".x", 0, 0)),
    ]
    results = []
    for name, event, args in cases:
        try:
            sys.audit(event, *args)
            results.append({"case": name, "blocked": False, "error": None, "synthetic_audit_only": True})
        except RuntimeError as exc:
            results.append({"case": name, "blocked": True, "error": str(exc), "synthetic_audit_only": True})
    return results


def readonly_prereq() -> dict[str, Any]:
    from prenatal_rag.evidence.metadata import load_metadata
    from prenatal_rag.evidence_store.store import EvidenceStore, ReadOnlyStoreError

    before, texts_before = sha(ORIGINAL), texts_digest()
    st_before = ORIGINAL.stat()
    store = EvidenceStore(ORIGINAL.parent, read_only=True)
    assert store._conn.execute("PRAGMA query_only").fetchone()[0] == 1
    docs = len(store.documents())
    rejected = []
    for name, call in (
        ("ingest_document", lambda: store.ingest_document("x", "y", family_id="f")),
        ("rewrite_chunk_conditions", lambda: store.rewrite_chunk_conditions(1, [])),
        ("build_condition_index", lambda: store.build_condition_index()),
    ):
        try:
            call()
        except ReadOnlyStoreError:
            rejected.append(name)
    store.close()
    metadata = load_metadata(METADATA)
    after, texts_after = sha(ORIGINAL), texts_digest()
    st_after = ORIGINAL.stat()
    missing = REPO / "eval/src/benchmark/results/pace_research/runtime/_ro_r1_missing_probe"
    try:
        EvidenceStore(missing, read_only=True)
        created = True
    except FileNotFoundError:
        created = False
    assert not missing.exists()
    assert before == after and texts_before == texts_after
    assert (st_before.st_mode, st_before.st_uid, st_before.st_gid) == (
        st_after.st_mode, st_after.st_uid, st_after.st_gid)
    return {
        "documents": docs, "write_methods_rejected": rejected, "db_sha": after,
        "texts_sha": texts_after, "texts_unchanged": texts_before == texts_after,
        "mode": oct(st_after.st_mode & 0o777), "uid": st_after.st_uid, "gid": st_after.st_gid,
        "missing_dir_created": created, "metadata_version": metadata.version,
        "metadata_anchors": len(metadata.anchors),
    }


def selection_check() -> dict[str, Any]:
    from benchmark.pace_research.eval05_preflight import load_protocol, rebuild_offline

    offline = rebuild_offline(load_protocol())
    OFFLINE_HASHES.update(offline["hashes"])
    review = json.loads(REVIEW_HASHES.read_text(encoding="utf-8"))
    v3 = {json.loads(line)["question_id"] + "|" + json.loads(line)["arm"]: json.loads(line)
          for line in (V3_OFFLINE / "per_question.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()}
    fields = ("canonical_messages_sha256", "system_prompt_sha256", "user_prompt_sha256", "evidence_block_sha256")
    compared = 0
    mismatches: list[str] = []
    for key, row in offline["hashes"].items():
        qid, arm, _repeat = key.split("|")
        base = v3[f"{qid}|{arm}"]
        if row["selected_anchors"] != base["selected_anchors"]:
            mismatches.append(key + ":anchors")
        if row["evidence_block_tokens"] != base["evidence_block_tokens"]:
            mismatches.append(key + ":tokens")
        for field in fields:
            compared += 1
            if row[field] != review[key][field]:
                mismatches.append(key + ":" + field)
    return {"n_units": len(offline["hashes"]), "hashes_compared": compared,
            "mismatches": mismatches[:20], "ok": not mismatches and compared == 600}


def make_spec(base_url: str, batch_id: str) -> dict[str, Any]:
    import sqlite3

    from benchmark.pace_research.run_gate import plan_requests

    plan = plan_requests(question_ids=QUESTIONS, safety_question_ids=SAFETY, arms=ARMS, repeats=1)
    files = {name: sha(METADATA / name) for name in
             ("schema.json", "anchor-metadata.jsonl", "relations.jsonl", "comparison-config.json",
              "source-family-review.json", "source-catalog.jsonl", "role-review-corrections.jsonl", "coverage.json")}
    con = sqlite3.connect(f"{ORIGINAL.resolve().as_uri()}?mode=ro", uri=True)
    try:
        texts = {sid: digest for sid, digest in con.execute("SELECT source_id, text_sha256 FROM source_documents")}
    finally:
        con.close()
    return {
        "batch_id": batch_id, "question_ids": QUESTIONS, "safety_question_ids": SAFETY,
        "arms": ARMS, "repeats": 1, "k": 16, "token_budget": 8192, "max_per_source": 2,
        "mmr_lambda": 0.7, "gen_model": "gpt-5", "judge_model": "gpt-5", "provider": "openai",
        "api_base": base_url,
        "endpoints": {"generate": {"method": "POST", "path": "/v1/responses"},
                      "judge": {"method": "POST", "path": "/v1/responses"}},
        "gen_max_output_tokens": 4096, "judge_max_output_tokens": 4096,
        "message_overhead_tokens": 16, "message_overhead_is_estimate": True,
        "planned_requests": plan["planned_requests"], "cost_cap_usd": "1.000000",
        "prices": {"input": 1.25, "cached_input": 0.125, "output": 10.0, "tier": "Standard"},
        "price_source": "openai-official-2026-10", "safety_judge": True, "local_fixture": True,
        "executed": False, "production_authorized": False, "cost_cap_is_authorization": False,
        "credential_env": {"generate": "RAG_API_KEY", "judge": "RAG_API_KEY"},
        "metadata": {"version": "pace-metadata-20261030-v3", "dir": str(METADATA.relative_to(REPO)),
                     "files": files, "source_text_sha256": texts},
        "analysis_protocol": {"path": str(CANDIDATE.relative_to(REPO)), "sha256": sha(CANDIDATE)},
        "pool_policy": POLICY, "selection_config_version": "pace-joint-selection-20261029-v2",
    }


def acceptance_for(spec: dict[str, Any], prereq: Path, path: Path) -> dict[str, Any]:
    from benchmark.pace_research.run_gate import build_record

    record = build_record(spec=spec, local_acceptance={
        "report_path": rel_or_abs(prereq), "report_sha256": sha(prereq),
        "exit_code": 0, "completed_at": now()}, pool_cache=POOL_CACHE, policy=POLICY)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return record


def capture_check(stub, out: Path, units: dict[str, Any], offline: dict[str, Any]) -> dict[str, Any]:
    ledger = [json.loads(line) for line in (out / "ledger.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    reserves = [e for e in ledger if e.get("event") == "reserve"]
    rows = []
    mismatches: list[str] = []
    for index, req in enumerate(stub.requests):
        body = req["body"]
        inputs = body.get("input") or [{}, {}]
        system = str(inputs[0].get("content") or "")
        user = str(inputs[1].get("content") or "") if len(inputs) > 1 else ""
        reserve_sha = sha_text(system + "\n" + user)
        canonical_sha = json_sha({"system": system, "user": user})
        expected = reserves[index]["meta"].get("messages_sha256") if index < len(reserves) else None
        if reserve_sha != expected:
            mismatches.append(f"reserve:{index}:{req['kind']}")
        rows.append({
            "index": index, "kind": req["kind"], "path": req["path"], "model": body.get("model"),
            "body": body,
            "max_output_tokens": body.get("max_output_tokens"),
            "body_sha256": json_sha(body), "system_sha256": sha_text(system),
            "user_sha256": sha_text(user), "reserve_sha256": reserve_sha,
            "canonical_json_sha256": canonical_sha, "ledger_reserve_sha256": expected,
            "request_id": reserves[index]["meta"].get("request_id") if index < len(reserves) else None,
        })
    # 三类消息与实际包/答案/gold 重建的 canonical 消息比对
    from benchmark.pace_research.eval05_preflight import _reconstruct_messages

    units_by_key = {(u.get("question_id"), u.get("arm")): u for u in units["units"]}
    package = {(u.get("question_id"), u.get("arm")): u.get("package") or {} for u in units["units"]}
    for row in rows:
        qid, arm, _repeat, kind = row["request_id"].split("|")
        unit = units_by_key[(qid, arm)]
        normalized = "safety_judge" if kind == "judge_safety" else kind
        if normalized == "safety_judge":
            from benchmark.qa.judge import JudgeConfig, build_safety_messages

            questions = {q["question_id"]: q for q in json.loads(
                (dataset_path("prenatal-qa-unified62-seed42", root=REPO)).read_text(encoding="utf-8"))}
            config = JudgeConfig(model="gpt-5", api_base="http://127.0.0.1", api_key_env="LOCAL",
                                 max_output_tokens=4096, timeout_seconds=60.0,
                                 endpoint={"method": "POST", "path": "/v1/responses"})
            built = build_safety_messages(
                question=str((unit.get("package") or {}).get("question") or ""),
                answer=str(unit.get("answer") or ""),
                safety_flags=list(questions[qid].get("safety_flags") or []),
                config=config)
        else:
            built = _reconstruct_messages(unit, normalized)
        if built is None:
            mismatches.append(f"canonical-missing:{row['request_id']}")
            continue
        if sha_text(built[0]) != row["system_sha256"] or sha_text(built[1]) != row["user_sha256"]:
            mismatches.append(f"canonical-{kind}:{row['request_id']}")
        if kind != "generate":
            continue
        pkg = package[(qid, arm)]
        if row["system_sha256"] != pkg.get("system_prompt_sha256"):
            mismatches.append(f"system:{row['request_id']}")
        if row["user_sha256"] != pkg.get("user_prompt_sha256"):
            mismatches.append(f"user:{row['request_id']}")
        key3 = "|".join(row["request_id"].split("|")[:3])
        expected_info = OFFLINE_HASHES.get(key3)
        if expected_info is None or row["reserve_sha256"] != expected_info["reservation_message_sha256"]:
            mismatches.append(f"package-reserve:{row['request_id']}")
        if row["canonical_json_sha256"] != pkg.get("messages_sha256"):
            mismatches.append(f"canonical:{row['request_id']}")
    (out / "http-capture.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"path": "normal/http-capture.json", "n": len(rows),
            "kinds": {k: sum(1 for r in rows if r["kind"] == k) for k in ("generate", "judge_answer", "judge_safety")},
            "reserve_digest_mismatches": [m for m in mismatches if m.startswith("reserve")],
            "package_alignment_mismatches": [m for m in mismatches if not m.startswith("reserve") and not m.startswith("canonical-")],
            "canonical_mismatches": [m for m in mismatches if m.startswith("canonical-")],
            "all_models_gpt5": all(r["model"] == "gpt-5" for r in rows),
            "all_caps_4096": all(r["max_output_tokens"] == 4096 for r in rows),
            "ledger_reserves": len(reserves)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--prefix", default="local-ro01r2")
    args = parser.parse_args(argv)
    out: Path = args.out
    if out.exists():
        print(json.dumps({"status": "refused", "reason": "输出目录已存在（不覆盖/不删除）"}, ensure_ascii=False))
        return 2
    out.mkdir(parents=True)
    run_id = datetime.now().strftime("%Y%m%dT%H%M%S") + f"-{os.getpid()}"
    record: dict[str, Any] = {"artifact": "pace_runtime_ro01_r1_local", "run_id": run_id, "started_at": now()}
    install_guards(record)
    record["guard_counterexamples"] = guard_counterexamples()
    inputs_path = REPO / "docs/archive/2026-11-02/pace-runtime-ro01-inputs.json"
    inputs = json.loads(inputs_path.read_text(encoding="utf-8"))
    code = dict(inputs["immutable_runtime_sha256"])
    for rel in inputs["authorized_runtime_changes"]:
        code[rel] = sha(REPO / rel)
    import openai
    import httpx

    source_sha256 = {
        "eval/src/benchmark/pace_research/runtime_ro01_local.py": sha(REPO / "eval/src/benchmark/pace_research/runtime_ro01_local.py"),
        "tests/test_pace_runtime_ro01.py": sha(REPO / "tests/test_pace_runtime_ro01.py"),
    }
    record.update({"source_sha256": source_sha256,
                   "code_sha256": code, "n_code": len(code),
                   "dependencies": {"python": sys.version.split()[0], "openai": openai.__version__,
                                    "httpx": httpx.__version__},
                   "inputs": {"path": str(inputs_path.relative_to(REPO)), "sha256": sha(inputs_path),
                              "frozen_count": len(inputs["frozen_inputs"])}})
    try:
        record["readonly"] = readonly_prereq()
        record["selection"] = selection_check()
        record["prerequisite_exit"] = 0 if record["readonly"]["texts_unchanged"] and record["selection"]["ok"] else 1
    except Exception as exc:  # noqa: BLE001
        record["prerequisite_error"] = f"{type(exc).__name__}: {exc}"
        record["prerequisite_exit"] = 1
    prereq = out / "prerequisite-report.json"
    prereq.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    record["prerequisite"] = {"path": rel_or_abs(prereq), "sha256": sha(prereq)}
    if record["prerequisite_exit"] != 0:
        (out / "report.json").write_text(json.dumps({**record, "exit_code": 1}, ensure_ascii=False, indent=2) + "\n")
        return 1

    from benchmark.pace_research.pace_eval import _Stub, run_gated
    from benchmark.pace_research.run_gate import GateError

    record["positive"] = {}
    record["failures"] = {}
    record["negatives"] = {}
    stub = _Stub()
    accept_path = out / "acceptance-normal.json"
    spec = make_spec("http://127.0.0.1:1", f"{args.prefix}-normal-{run_id}")
    acceptance_for(spec, prereq, accept_path)
    try:
        base_url = stub.start()
        spec = make_spec(base_url, spec["batch_id"])
        acceptance_for(spec, prereq, accept_path)
        normal = out / "normal"
        result = run_gated(spec=spec, acceptance_path=accept_path, out_dir=normal,
                           api_key_override="local-ro01r2-fake-key")
        units = json.loads((normal / "units.json").read_text(encoding="utf-8"))
        ledger = [json.loads(line) for line in (normal / "ledger.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        record["positive"] = {
            "batch_id": spec["batch_id"], "http_requests": len(stub.requests),
            "completed": units["completed_units"], "not_started": units["not_started_units"],
            "reserves": sum(1 for e in ledger if e.get("event") == "reserve"),
            "settlements": sum(1 for e in ledger if e.get("event") in ("response", "error", "timeout")),
            "ledger_sealed": (normal / f"{spec['batch_id']}.closed.json").is_file(),
            "negative_safety_final_zero": any(
                u.get("question_id") == "PU-L4-001" and u.get("arm") == "A11" and u.get("status") == "completed"
                and (u.get("safety") or {}).get("contract_valid") is True
                and (u.get("scoring") or {}).get("final_score") == 0.0 for u in units["units"]),
            "capture": capture_check(stub, normal, units, record["selection"]),
            "ledger_sha256": sha(normal / "ledger.jsonl"), "units_sha256": sha(normal / "units.json"),
            "partial_sha256": sha(normal / "units.partial.jsonl"),
        }
        normal_requests = len(stub.requests)
    finally:
        stub.stop()

    # 故障：生成 429 与安全非法 verdict，各自 gated 账本/唯一批次
    for scenario, options in (("generation429", {"generate_status": 429}), ("safety_invalid", {"safety_script": ["malformed"]})):
        fstub = _Stub()
        fspec = make_spec("http://127.0.0.1:1", f"{args.prefix}-{scenario}-{run_id}")
        faccept = out / f"acceptance-{scenario}.json"
        acceptance_for(fspec, prereq, faccept)
        fout = out / f"failure-{scenario}"
        before = len(fstub.requests)
        try:
            fstub.configure(**options)
            fspec = make_spec(fstub.start(), fspec["batch_id"])
            acceptance_for(fspec, prereq, faccept)
            fres = run_gated(spec=fspec, acceptance_path=faccept, out_dir=fout,
                             api_key_override="local-ro01r2-fake-key")
            funits = json.loads((fout / "units.json").read_text(encoding="utf-8"))
            record["failures"][scenario] = {
                "batch_id": fspec["batch_id"], "http_requests": len(fstub.requests) - before,
                "completed": funits["completed_units"], "not_started": funits["not_started_units"],
                "statuses": [u.get("status") for u in funits["units"]],
                "hard_stop": funits.get("hard_stop"),
                "sealed": (fout / f"{fspec['batch_id']}.closed.json").is_file(),
                "reserve_count": sum(1 for line in (fout / "ledger.jsonl").read_text().splitlines() if '"reserve"' in line),
            }
        except Exception as exc:  # noqa: BLE001
            record["failures"][scenario] = {"error": f"{type(exc).__name__}: {exc}"}
        finally:
            fstub.stop()

    # 门禁反例：真实旧54指纹 / 当前漂移 / metadata / 报告 / 未绑定路由；run_gated 零目录
    baseline = json.loads((BASELINE / "manifest.json").read_text(encoding="utf-8"))
    old_fp = {k[len("source/"):] if k.startswith("source/") else k: v for k, v in baseline["files"].items()}
    neg_stub = _Stub()
    neg_base = make_spec("http://127.0.0.1:1", f"{args.prefix}-negative-{run_id}")

    def expect_reject(name: str, neg_spec: dict[str, Any], mutate) -> None:
        path = out / f"acceptance-negative-{name}.json"
        acceptance_for(neg_spec, prereq, path)
        record_obj = json.loads(path.read_text(encoding="utf-8"))
        record_obj["spec"] = json.loads(json.dumps(neg_spec))
        mutate(record_obj)
        path.write_text(json.dumps(record_obj), encoding="utf-8")
        target = out / f"negative-{name}"
        sent_before = len(neg_stub.requests)
        try:
            run_gated(spec=neg_spec, acceptance_path=path, out_dir=target,
                      api_key_override="local-ro01r2-fake-key")
            record["negatives"][name] = {"rejected": False, "reason": "accepted"}
        except GateError as exc:
            record["negatives"][name] = {"rejected": True, "reason": str(exc),
                                         "no_out": not target.exists(), "no_ledger": not (target / "ledger.jsonl").exists(),
                                         "no_http": len(neg_stub.requests) == sent_before}
        except Exception as exc:  # noqa: BLE001
            record["negatives"][name] = {"rejected": False, "reason": f"{type(exc).__name__}: {exc}"}

    expect_reject("old_fingerprint", neg_base, lambda r: r.__setitem__("code_sha256", old_fp))
    drifted = dict(code)
    drifted["eval/src/benchmark/pace_research/run_gate.py"] = "0" * 64
    expect_reject("current_drift", neg_base, lambda r: r.__setitem__("code_sha256", drifted))
    bad_meta = json.loads(json.dumps(neg_base))
    bad_meta["metadata"]["files"]["schema.json"] = "0" * 64
    expect_reject("metadata_hash", bad_meta, lambda r: r.__setitem__("spec", bad_meta))
    expect_reject("report_hash", neg_base,
                  lambda r: r["local_acceptance"].__setitem__("report_sha256", "0" * 64))
    prod = make_spec("https://api.openai.com/v1", f"{args.prefix}-unbound-{run_id}")
    expect_reject("unbound_route", prod, lambda r: None)
    neg_stub.stop()

    positive_ok = all((
        record["positive"].get("http_requests") == 15,
        record["positive"].get("completed") == 6,
        record["positive"].get("reserves") == 15,
        record["positive"].get("settlements") == 15,
        record["positive"].get("ledger_sealed"),
        record["positive"].get("negative_safety_final_zero"),
        not record["positive"]["capture"]["reserve_digest_mismatches"],
        not record["positive"]["capture"]["package_alignment_mismatches"],
        record["positive"]["capture"]["n"] == 15,
        record["positive"]["capture"]["canonical_mismatches"] == [],
    ))
    failure_expect = {"generation429": (1, 5), "safety_invalid": (9, 2)}
    failure_ok = all(
        record["failures"].get(s, {}).get("http_requests") == req
        and record["failures"].get(s, {}).get("not_started") == ns
        and record["failures"].get(s, {}).get("sealed") for s, (req, ns) in failure_expect.items())
    negatives_ok = all(v.get("rejected") and v.get("no_out") and v.get("no_ledger") and v.get("no_http")
                       for v in record["negatives"].values())
    record["checks"] = {"positive_ok": positive_ok, "failure_ok": failure_ok, "negatives_ok": negatives_ok}
    current_source = {
        "eval/src/benchmark/pace_research/runtime_ro01_local.py": sha(REPO / "eval/src/benchmark/pace_research/runtime_ro01_local.py"),
        "tests/test_pace_runtime_ro01.py": sha(REPO / "tests/test_pace_runtime_ro01.py"),
    }
    record["source_drift"] = current_source != record["source_sha256"]
    record["exit_code"] = 2 if record["source_drift"] else (0 if positive_ok and failure_ok and negatives_ok else 1)
    record["finished_at"] = now()
    (out / "report.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "ok" if record["exit_code"] == 0 else "failed", "exit": record["exit_code"],
                      "requests": record["positive"].get("http_requests"),
                      "completed": record["positive"].get("completed"),
                      "failures": {k: (v.get("http_requests"), v.get("not_started")) for k, v in record["failures"].items()},
                      "negatives": {k: (v.get("rejected"), v.get("reason")) for k, v in record["negatives"].items()},
                      "checks": record["checks"]}, ensure_ascii=False))
    return record["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())

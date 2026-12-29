"""DIAG-02A-R1 本地矩阵入口（仅 loopback、假 key、零外部请求）。

用法：
    .venv/bin/python -m benchmark.pace_research.diag02a_r1_matrix --out <dir>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from benchmark.pace_research import pace_eval
from benchmark.pace_research.diagnostics_support import ledger_error_evidence
from benchmark.pace_research.run_gate import build_record, plan_requests

META = Path("eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata")
BASE_REPORT = Path("eval/src/benchmark/results/pace_research/metering/pytest-report-20261031-diag02ar1-base.txt")
SCENARIOS = [
    ("normal", {}, ["PU-L1-001", "PU-L4-001"]),
    ("gen-429", {"generate_status": 429}, ["PU-L1-001"]),
    ("gen-500", {"generate_status": 500}, ["PU-L1-001"]),
    ("judge-429", {"judge_status": 429}, ["PU-L1-001"]),
    ("judge-500", {"judge_status": 500}, ["PU-L1-001"]),
    ("safety-429", {"safety_status": 429}, ["PU-L4-001"]),
    ("safety-500", {"safety_status": 500}, ["PU-L4-001"]),
    ("gen-disconnect", {"generate_disconnect": True}, ["PU-L1-001"]),
    ("judge-disconnect", {"judge_disconnect": True}, ["PU-L1-001"]),
    ("safety-disconnect", {"safety_disconnect": True}, ["PU-L4-001"]),
]


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _binding() -> dict:
    names = [
        "schema.json", "anchor-metadata.jsonl", "relations.jsonl", "comparison-config.json",
        "source-family-review.json", "source-catalog.jsonl", "role-review-corrections.jsonl",
        "coverage.json",
    ]
    files = {name: _sha(META / name) for name in names}
    con = sqlite3.connect("eval/src/benchmark/data/evidence_store/evidence.sqlite3")
    try:
        texts = {row[0]: row[1] for row in con.execute("select source_id, text_sha256 from source_documents")}
    finally:
        con.close()
    return {"version": "pace-metadata-20261030-v3", "dir": str(META), "files": files,
            "source_text_sha256": texts, "family_review_sha256": files["source-family-review.json"]}


def _run(name: str, option: dict, qids: list[str], out_root: Path, binding: dict) -> dict:
    safety = ["PU-L4-001"] if "PU-L4-001" in qids else []
    stub = pace_eval._Stub()
    stub.safety_script = ["negative", "positive", "positive"]
    stub.configure(**option)
    url = stub.start()
    try:
        plan = plan_requests(question_ids=qids, safety_question_ids=safety, arms=["P", "A11", "S_mmr"], repeats=1)
        spec = {
            "batch_id": f"local-diag02ar1-{name}", "question_ids": qids, "safety_question_ids": safety,
            "arms": ["P", "A11", "S_mmr"], "k": 16, "token_budget": 8192, "max_per_source": 2,
            "mmr_lambda": 0.7, "repeats": 1, "gen_model": "gpt-5", "judge_model": "gpt-5",
            "provider": "openai", "api_base": url,
            "endpoints": {"generate": {"method": "POST", "path": "/v1/responses"},
                          "judge": {"method": "POST", "path": "/v1/responses"}},
            "gen_max_output_tokens": 4096, "judge_max_output_tokens": 4096, "message_overhead_tokens": 16,
            "planned_requests": plan["planned_requests"], "cost_cap_usd": 1.0,
            "prices": {"input": 1.25, "cached_input": 0.125, "output": 10.0, "tier": "Standard"},
            "safety_judge": bool(safety), "local_fixture": True, "metadata": binding,
        }
        local = {"report_path": str(BASE_REPORT.resolve()), "report_sha256": _sha(BASE_REPORT),
                 "exit_code": 0, "completed_at": "2026-10-31T11:40:00+08:00"}
        record = build_record(spec=spec, local_acceptance=local, pool_cache=pace_eval.DEFAULT_POOL_CACHE,
                              policy={"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"})
        acc = out_root / f"{name}.acceptance.json"
        acc.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        run_dir = out_root / f"local-{name}"
        payload = pace_eval.run_gated(spec=spec, acceptance_path=acc, out_dir=run_dir, api_key_override="diag02ar1-key")
    finally:
        stub.stop()
    unit = next((u for u in payload["units"] if u["status"] != "not_started"), payload["units"][0])
    position = None
    evidence = None
    for slot in ("generation", "answer_judge", "safety"):
        payload_slot = unit.get(slot) or {}
        if slot == "safety" and not payload_slot.get("error_evidence"):
            payload_slot = unit.get("safety_judge") or {}
        if payload_slot.get("error_evidence"):
            evidence = payload_slot["error_evidence"]
            position = slot
            break
    return {
        "name": name, "dir": str(run_dir), "requests": payload["actual_requests"],
        "status": unit["status"], "hard_stop": payload["hard_stop"],
        "not_started": payload["not_started_units"],
        "evidence_position": position,
        "evidence": evidence,
        "sent": {k: (unit.get(k) or {}).get("sent_status") for k in ("generation", "answer_judge", "safety")},
        "http": {k: (unit.get(k) or {}).get("http_status") for k in ("generation", "answer_judge", "safety")},
        "request_id": {k: (unit.get(k) or {}).get("request_id") for k in ("generation", "answer_judge")},
        "ledger_evidence": ledger_error_evidence(run_dir),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DIAG-02A-R1 本地十场景矩阵")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    binding = _binding()
    results = [_run(name, option, qids, args.out, binding) for name, option, qids in SCENARIOS]
    (args.out / "local-matrix.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps([{k: item[k] for k in ("name", "requests", "status", "ledger_evidence")} for item in results], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

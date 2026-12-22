"""PACE-REAL-PREP-FAULTS-01 faults-only 驱动；不运行 full309。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmark.pace_research import coord_ledger as cl
from benchmark.pace_research import coord01_local as c
from benchmark.pace_research.faults_verify import checks_exit, verify_matrix
from benchmark.pace_research.pace_eval import _Stub

SCENARIOS = [
    ("generate429", {"generate_status": 429}, None, "PU-L1-001"),
    ("generate_disconnect", {"generate_disconnect": True}, None, "PU-L1-001"),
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
    ("local_settle_fail", {}, {"local_settle_fail": True}, "PU-L1-001"),
    ("scoring_fail", {}, {"scoring_fail": True}, "PU-L1-001"),
    ("partial_fail", {}, {"persist_fail": True}, "PU-L1-001"),
    ("report_fail", {}, {"report_fail": True}, "PU-L1-001"),
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    root = args.out
    if root.exists():
        print(json.dumps({"status": "refused", "reason": "输出目录已存在"})); return 2
    root.mkdir(parents=True)
    cl.REGISTRY_ROOT = root / "registry"
    c.prereq(root)
    matrix = {}
    for name, stub_opts, ov, qid in SCENARIOS + [("two_block_429", {"generate_status": 429}, None, "PU-L1-001")]:
        stub = _Stub()
        try:
            for k, v in (stub_opts or {}).items():
                stub.configure(**{k: v})
            stub.base_url = stub.start()
            cap = (ov or {}).get("block_cap", "0.5"); gc = (ov or {}).get("global_cap", "1.0")
            extra = {}
            if (ov or {}).get("fsync_fail_at"): extra["fsync_fail_at"] = ov["fsync_fail_at"]
            for k in ("local_reserve_fail", "global_settle_fail", "local_settle_fail", "persist_fail", "report_fail"):
                if (ov or {}).get(k): extra[k] = True
            if (ov or {}).get("scoring_fail"):
                def boom(**_): raise RuntimeError("injected scoring failure")
                extra["score_fn"] = boom
            other = "PU-L1-005" if qid == "PU-L1-001" else "PU-L1-001"
            out = c.run_blocks(f"fault-matrix/{name}", root,
                               [{"block_id": "B1", "question_ids": [qid]},
                                {"block_id": "B2", "question_ids": [other]}],
                               [cap, cap], gc, stub, f"faults01-{name}", **extra)
            out["http_requests"] = len(stub.requests)
            out["global_settle_probe"] = out.get("global_probe")
            matrix[name] = out
        finally:
            stub.stop()
    (root / "fault-matrix" / "matrix.json").write_text(json.dumps(matrix, ensure_ascii=False, indent=2) + "\n")
    report = verify_matrix(matrix, root)
    report["checks"] = ["expected_names", "two_blocks", "target_hook", "http", "next_reserve", "artifacts"]
    (root / "fault-matrix" / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"ok": report["ok"], "errors": report["errors"][:5], "exit": checks_exit(report)}, ensure_ascii=False))
    return checks_exit(report)


if __name__ == "__main__":
    raise SystemExit(main())

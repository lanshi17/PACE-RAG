"""Plan an experiment only after the offline protocol gate passes.

The gate is intentionally a planner, not a runner.  It makes an attempted
execution auditable and fail-closed without invoking a model, a network
service, or an arbitrary shell command.  A later executor may consume a
``ready`` plan only after the protocol has a real pre-registration and the
independent holdout bindings required by ``experiment_protocol_audit``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from benchmark.pace_research.experiment_protocol_audit import audit_protocol


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def plan_execution(protocol_path: Path, *, experiment_id: str, root: Path) -> dict[str, Any]:
    protocol_path = Path(protocol_path).resolve()
    root = Path(root).resolve()
    base = {
        "artifact": "pace-experiment-execution-gate-v1",
        "external_requests": 0,
        "executed": False,
        "execution_ready": False,
        "protocol": {
            "path": protocol_path.relative_to(root).as_posix()
            if protocol_path.is_relative_to(root)
            else str(protocol_path),
            "sha256": None,
        },
        "experiment_id": experiment_id,
    }
    if not protocol_path.is_file() or not protocol_path.is_relative_to(root):
        return {**base, "status": "blocked_local_offline", "reasons": ["protocol_unavailable"]}
    base["protocol"]["sha256"] = _sha(protocol_path)
    try:
        payload = json.loads(protocol_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {**base, "status": "blocked_local_offline", "reasons": ["protocol_invalid_json"]}
    audit = audit_protocol(payload, root=root)
    experiment = next(
        (item for item in payload.get("experiments", []) if isinstance(item, dict) and item.get("id") == experiment_id),
        None,
    )
    if experiment is None:
        return {**base, "status": "blocked_local_offline", "reasons": ["experiment_not_found"], "protocol_audit": audit}
    reasons: list[str] = []
    if audit["status"] != "passed_local_offline":
        reasons.append("protocol_audit_failed")
    if audit.get("execution_ready") is not True:
        reasons.append("execution_not_ready")
    if experiment.get("execution_allowed") is not True:
        reasons.append("execution_not_authorized")
    if experiment.get("registration", {}).get("state") != "pre_registered":
        reasons.append("registration_not_preregistered")
    if experiment.get("data", {}).get("status") != "independent_holdout":
        reasons.append("data_not_independent_holdout")
    return {
        **base,
        "status": "ready_local_offline" if not reasons else "blocked_local_offline",
        "execution_ready": not reasons,
        "reasons": reasons,
        "protocol_audit": audit,
        "policy": "Planning only; no command, model, network, or result write is performed.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = plan_execution(args.protocol, experiment_id=args.experiment_id, root=args.root)
    if args.out is not None:
        output = args.out.resolve()
        if not output.is_relative_to(args.root.resolve()):
            raise SystemExit("output path must remain inside repository root")
        if output.exists():
            raise FileExistsError(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "ready_local_offline" else 1


if __name__ == "__main__":
    raise SystemExit(main())

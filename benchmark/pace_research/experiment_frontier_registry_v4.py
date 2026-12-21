"""Bind the current frontier snapshot to the latest experiment ledger revision."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from benchmark.pace_research.experiment_frontier_registry_v3 import build_registry as build_v3

REPO = Path(__file__).resolve().parents[2]
CURRENT_INDEX = REPO / "docs/archive/2026-12-02/pace-current-experiment-index-v145.json"
CURRENT_AUDIT = REPO / "docs/archive/2026-12-02/pace-current-experiment-audit-v135.json"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_registry() -> dict[str, Any]:
    result = build_v3()
    audit = json.loads(CURRENT_AUDIT.read_text(encoding="utf-8"))
    if audit.get("status") != "passed_local_offline":
        raise ValueError("latest current audit is not passed_local_offline")
    result["artifact"] = "pace-experiment-frontier-registry-v4"
    result["current"] = {
        "index": {"path": CURRENT_INDEX.relative_to(REPO).as_posix(), "sha256": _sha(CURRENT_INDEX)},
        "audit": {"path": CURRENT_AUDIT.relative_to(REPO).as_posix(), "sha256": _sha(CURRENT_AUDIT)},
        "production_ready": False,
    }
    result["provenance"]["current_index"] = {
        "path": CURRENT_INDEX.relative_to(REPO).as_posix(),
        "sha256": _sha(CURRENT_INDEX),
    }
    result["provenance"]["current_audit"] = {
        "path": CURRENT_AUDIT.relative_to(REPO).as_posix(),
        "sha256": _sha(CURRENT_AUDIT),
    }
    result["limitations"].append("This snapshot is bound to current ledger v145; later source changes require a new registry revision.")
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = args.out.resolve()
    if output.exists():
        raise FileExistsError(output)
    payload = build_registry()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"artifact": payload["artifact"], "status": payload["status"]}, ensure_ascii=False))

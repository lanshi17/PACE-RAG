from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "docs/archive/2026-12-02/pace-current-experiment-state.md"


def test_current_goal_audit_evidence_hashes_recompute_from_declared_paths() -> None:
    import re

    text = STATE.read_text(encoding="utf-8")
    match = re.search(r"pace-current-experiment-index-v\d+\.json", text)
    assert match is not None
    index = json.loads((ROOT / "docs/archive/2026-12-02" / match.group(0)).read_text(encoding="utf-8"))
    goal = json.loads((ROOT / index["items"]["goal_audit"]).read_text(encoding="utf-8"))
    paths = goal.get("evidence_paths")
    assert isinstance(paths, dict), "goal audit must declare evidence_paths"
    for key, expected in goal["evidence_sha256"].items():
        if key.startswith("index_"):
            continue
        assert key in paths, key
        path = ROOT / paths[key]
        assert path.is_file(), (key, path)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, key


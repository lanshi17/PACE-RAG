from __future__ import annotations

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "docs/archive/2026-12-02/pace-current-experiment-state.md"


def test_current_goal_audit_does_not_recursively_hash_current_index() -> None:
    text = STATE.read_text(encoding="utf-8")
    match = re.search(r"pace-current-experiment-index-v\d+\.json", text)
    assert match is not None
    index_name = match.group(0)
    index = json.loads((ROOT / "docs/archive/2026-12-02" / index_name).read_text(encoding="utf-8"))
    goal_path = ROOT / index["items"]["goal_audit"]
    goal = json.loads(goal_path.read_text(encoding="utf-8"))
    evidence = goal.get("evidence_sha256", {})
    assert index_name not in evidence
    assert "index_v" not in " ".join(str(key) for key in evidence)


from __future__ import annotations

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "docs/archive/2026-12-02/pace-current-experiment-state.md"


def test_current_state_references_current_index_validation_and_audit() -> None:
    text = STATE.read_text(encoding="utf-8")
    match = re.search(r"pace-current-experiment-index-v(\d+)\.json", text)
    assert match is not None
    index = ROOT / f"docs/archive/2026-12-02/pace-current-experiment-index-v{match.group(1)}.json"
    payload = json.loads(index.read_text(encoding="utf-8"))
    validation = ROOT / payload["items"]["goal_audit_validation"]
    audit = ROOT / payload["items"]["current_experiment_audit"]
    assert validation.is_file()
    assert audit.is_file()
    validation_payload = json.loads(validation.read_text(encoding="utf-8"))
    audit_payload = json.loads(audit.read_text(encoding="utf-8"))
    assert validation_payload["status"] == "passed_local_offline"
    assert audit_payload["status"] == "passed_local_offline"
    assert str(index.name) in text
    assert Path(payload["items"]["goal_audit"]).name in text
    assert payload["items"]["goal_audit_validation"].split("/")[-1] in text
    assert payload["items"]["current_experiment_audit"].split("/")[-1] in text


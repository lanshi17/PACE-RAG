from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "docs/archive/2026-12-02/pace-reme-context-binding-audit-v2.json"


def test_reme_context_binding_audit_passes_for_all_frozen_arms() -> None:
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert payload["status"] == "passed_local_offline"
    assert payload["external_requests"] == 0
    assert payload["row_count"] == 48
    assert payload["checked_rows"] == 48
    assert payload["failed_rows"] == 0
    assert payload["policy"]["canonical_prompt_labels"].startswith("render_context")


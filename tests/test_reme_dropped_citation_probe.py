from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "docs/archive/2026-12-02/pace-reme-dropped-citation-probe-v1.json"


def test_dropped_evidence_citation_is_blocked_but_kept_citation_maps() -> None:
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert payload["status"] == "passed_local_offline"
    assert payload["external_requests"] == 0
    assert payload["outcomes"]["dropped_e1"]["optimized_indices"] == [2]
    assert payload["outcomes"]["dropped_e1"]["citation_status"] == "out_of_range"
    assert payload["outcomes"]["dropped_e1"]["published"] is False
    assert payload["outcomes"]["kept_e2"]["citation_status"] == "mapped"
    assert payload["outcomes"]["kept_e2"]["published"] is True
    assert payload["errors"] == []


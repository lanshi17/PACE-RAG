from __future__ import annotations

import json

from benchmark.pace_research.reme_graph_repair_offline_audit import audit


def test_graph_repair_audit_is_gold_blind_and_counts_linked_seeds(tmp_path) -> None:
    source = tmp_path / "reme.json"
    source.write_text(
        json.dumps(
            {
                "reme_version": "test",
                "rows": [
                    {
                        "question_id": "q1",
                        "results": [
                            {"path": "digest/a.md", "text": "See [[digest/b.md]].", "metadata": {}},
                            {"path": "digest/c.md", "text": "No link.", "metadata": {}},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    result = audit(reme_path=source)

    assert result["status"] == "graph_seeds_present"
    assert result["hit_count"] == 2
    assert result["eligible_seed_hit_count"] == 1
    assert result["external_requests"] == 0
    assert "gold" in result["selection_gold_isolation"]

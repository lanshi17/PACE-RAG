from __future__ import annotations

from benchmark.pace_research.reme_plus_pipeline_offline_audit import FrozenReMeBackend, audit


def test_frozen_reme_backend_is_read_only_and_respects_limit() -> None:
    backend = FrozenReMeBackend(
        [
            {"path": "digest/anchors/1.md", "text": "# Evidence 1\n\none"},
            {"path": "digest/anchors/2.md", "text": "# Evidence 2\n\ntwo"},
        ]
    )

    result = backend.search(query="question", limit=1)

    assert len(result.hits) == 1
    assert backend.queries == ["question"]


def test_gold_posthoc_audit_records_topic_filter_without_sending_requests() -> None:
    result = audit()

    assert result["external_requests"] == 0
    assert result["native_preservation_failure_count"] == 0
    assert result["differential_topic_gate_skipped_count"] > 0
    question = next(row for row in result["rows"] if row["question_id"] == "PU-L3-024")
    assert question["differential_topic_gate_skipped"] > 0
    assert any("CVR threshold hydrops" in query for query in question["supplemental_query_candidate_counts"])

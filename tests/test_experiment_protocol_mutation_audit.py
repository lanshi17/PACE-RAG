from __future__ import annotations

from pathlib import Path

from benchmark.pace_research.experiment_protocol_mutation_audit import audit_mutations


ROOT = Path(__file__).resolve().parents[1]


def test_protocol_mutations_fail_closed() -> None:
    result = audit_mutations(
        ROOT / "docs/archive/2026-12-02/pace-experiment-protocol-contract-v1.json",
        root=ROOT,
    )
    assert result["status"] == "passed_local_offline"
    assert result["mutation_count"] >= 10
    assert result["rejected_count"] == result["mutation_count"]
    assert result["external_requests"] == 0


"""Attempt counts. Use question-level aggregation separately for inference."""

from collections import Counter
from typing import Any


def coverage_metrics(valid: list[dict[str, Any]]) -> dict[str, Any]:
    """Only pass valid attempts. An abstention scores zero even with a draft choice."""
    answered = [r for r in valid if not r.get("abstained") and r.get("choice")]
    correct = sum(r["acc"] == 1 for r in answered)
    reasons = Counter((r.get("meta") or {}).get("abstention_reason", "unknown")
                      for r in valid if r.get("abstained"))
    metrics = {
        "n_abstentions": sum(reasons.values()),
        "abstention_rate": sum(reasons.values()) / len(valid) if valid else None,
        "n_answered": len(answered),
        "n_unparsed": len(valid) - len(answered) - sum(reasons.values()),
        "answer_coverage": len(answered) / len(valid) if valid else None,
        "answered_accuracy": correct / len(answered) if answered else None,
        "abstention_reasons": dict(sorted(reasons.items())),
    }
    if valid and all((r.get("meta") or {}).get("decision") for r in valid):
        cited = sum(r["meta"]["decision"] == "CitedChoice" for r in answered)
        metrics.update(
            n_cited_choices=cited, n_exam_choices=len(answered) - cited,
            cited_answer_coverage=cited / len(valid),
            primary_abstention_reasons=dict(sorted(Counter(
                r["meta"]["primary_reason"] for r in valid if "primary_reason" in r["meta"]
            ).items())),
        )
    return metrics

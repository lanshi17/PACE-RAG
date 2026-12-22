"""Build an offline decision ledger for PACE candidate interventions."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
DEFAULT_OUT = REPO / "tmp/pace-candidate-decision-ledger-20261115.json"


def build() -> dict[str, Any]:
    candidates = [
        {
            "candidate": "pace-v4-evidence-linked-completeness",
            "scope": "50-question prompt ablation",
            "status": "kept_as_current_prompt_candidate",
            "evidence": "Near parity with ReMe; four-axis difference -0.0063 in the later gpt-4o-mini v6 comparison.",
            "promotion_decision": "not_proven_superior",
        },
        {
            "candidate": "pace-v6-atomic-evidence-coverage",
            "scope": "50-question prompt ablation",
            "status": "rejected_as_default",
            "evidence": "Four-axis difference -0.0063 versus frozen ReMe; no supported gain.",
            "promotion_decision": "reject",
        },
        {
            "candidate": "fragment_rerank_within_frozen_top16",
            "scope": "3-question gpt-4.1-mini PACE-vs-original-PACE diagnostic",
            "status": "diagnostic_only",
            "evidence": "Four-axis difference +0.0175, 95% CI [-0.0250, 0.0975]; excluding the single L4 question gives -0.0225; one unsupported claim; lexical audit -0.0110.",
            "promotion_decision": "do_not_promote",
        },
        {
            "candidate": "question_clause_rrf_fragment_order",
            "scope": "50-question offline gold-blind selector audit",
            "status": "offline_candidate_only",
            "evidence": "Lexical coverage +0.0123 overall, but heterogeneous; PU-L3-026 declines from 0.7746 to 0.7460 and no endpoint quality result exists.",
            "promotion_decision": "await_endpoint_diagnostic",
        },
        {
            "candidate": "pace-v9-source-comparison-completeness",
            "scope": "1-question prompt diagnostic",
            "status": "preflight_only",
            "evidence": "Same frozen PACE context; 4 requests reserved at $0.154018; zero requests sent. The question itself has an unresolved China-source coverage/gold alignment gap.",
            "promotion_decision": "await_rotated_credential_and_source_review",
        },
        {
            "candidate": "pace-v10-source-premise-fidelity",
            "scope": "zero-request prompt candidate derived from v9 failure analysis",
            "status": "static_candidate_only",
            "evidence": "Explicitly separates question premises from retrieved evidence and forbids turning a missing source into a factual verification claim; no endpoint result yet.",
            "promotion_decision": "await_endpoint_diagnostic",
        },
    ]
    return {
        "artifact": "pace-candidate-decision-ledger",
        "status": "completed_offline",
        "external_requests": 0,
        "current_default": "pace-v4-evidence-linked-completeness",
        "superiority_claim": False,
        "candidates": candidates,
        "global_constraints": [
            "No candidate has demonstrated superiority to ReMe on an independent held-out set.",
            "The 50-question development comparisons are not independent confirmation.",
            "The v9 endpoint diagnostic remains frozen but unexecuted until the relay credential is rotated.",
            "Five dataset questions are excluded from clean comparisons because gold sources are absent from the frozen inventory.",
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"output exists; refusing to overwrite: {args.out}")
    payload = build()
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"candidate_count": len(payload["candidates"]), "superiority_claim": payload["superiority_claim"]}, ensure_ascii=False))

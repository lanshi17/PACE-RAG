"""Gold-after-freeze audit for the current four-arm ReMe endpoint preflight."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from pathlib import Path
from typing import Any

from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from benchmark.report.bm25_vector_rrf_ablation import _paired_bootstrap

REPO = Path(__file__).resolve().parents[4]
DEFAULT_PREFLIGHT = REPO / "docs/archive/2026-12-02/pace-reme-endpoint-reserve-current-preflight-v1.json"
DEFAULT_DATASET = REPO / "eval/src/benchmark/qa/dataset/unified_62_seed42.json"
DEFAULT_OUT = REPO / "docs/archive/2026-12-02/pace-reme-endpoint-reserve-posthoc-audit-v2.json"
ARMS = ("baseline", "head_only", "tail_only", "head_and_tail")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source_recall(row: dict[str, Any], gold: dict[str, Any]) -> float:
    selected = {str(item.get("source_id", "")).casefold() for item in row["contexts"]}
    guides = [str(item.get("guide", "")).casefold() for item in gold.get("gold_sources", [])]
    if not guides:
        return 1.0
    return sum(any(guide and (guide in source or source in guide) for source in selected) for guide in guides) / len(guides)


def _metric(row: dict[str, Any], gold: dict[str, Any]) -> dict[str, Any]:
    evidence = [{"text": str(item.get("text", ""))} for item in row["contexts"]]
    claims = [str(value) for value in gold.get("must_have_statements", []) if str(value).strip()]
    scores = [float(lexical_coverage(claim, evidence)["matched_term_ratio"]) for claim in claims]
    return {
        "case_id": str(row["case_id"]),
        "arm": str(row["arm"]),
        "mean_claim_lexical_coverage": round(statistics.fmean(scores), 4) if scores else None,
        "gold_source_recall": round(_source_recall(row, gold), 4),
        "context_tokens": int(row["reme_context_tokens"]),
        "context_anchor_ids": [int(value) for value in row["reme_context_anchor_ids"]],
    }


def audit(*, preflight: Path = DEFAULT_PREFLIGHT, dataset: Path = DEFAULT_DATASET, out: Path | None = None) -> dict[str, Any]:
    preflight = Path(preflight)
    frozen = json.loads(preflight.read_text(encoding="utf-8"))
    if frozen.get("status") != "ready_no_requests" or frozen.get("external_requests") != 0:
        raise ValueError("preflight must be a local no-request freeze")
    rows = frozen.get("rows")
    if not isinstance(rows, list) or {str(row.get("arm")) for row in rows} != set(ARMS):
        raise ValueError("preflight must contain exactly the four endpoint arms")
    if len(rows) != 12 * len(ARMS):
        raise ValueError("expected 12 cases per endpoint arm")
    case_ids = {str(row["case_id"]) for row in rows}
    if any(sum(str(row["case_id"]) == case_id for row in rows) != len(ARMS) for case_id in case_ids):
        raise ValueError("each case must have exactly one row per arm")
    # Read gold only after the complete frozen four-arm context table is validated.
    gold = {str(row["question_id"]): row for row in json.loads(Path(dataset).read_text(encoding="utf-8"))}
    metrics = [_metric(row, gold[str(row["case_id"])]) for row in rows]
    summary: dict[str, Any] = {}
    baseline = {row["case_id"]: row for row in metrics if row["arm"] == "baseline"}
    for arm in ARMS:
        subset = [row for row in metrics if row["arm"] == arm]
        summary[arm] = {
            "cases": len(subset),
            "mean_claim_lexical_coverage": round(statistics.fmean(row["mean_claim_lexical_coverage"] for row in subset), 4),
            "mean_gold_source_recall": round(statistics.fmean(row["gold_source_recall"] for row in subset), 4),
            "mean_context_tokens": round(statistics.fmean(row["context_tokens"] for row in subset), 1),
            **({} if arm == "baseline" else {
                "paired_claim_lexical_coverage": _paired_bootstrap(
                    [row["mean_claim_lexical_coverage"] for row in subset],
                    [baseline[row["case_id"]]["mean_claim_lexical_coverage"] for row in subset],
                ),
                "paired_gold_source_recall": _paired_bootstrap(
                    [row["gold_source_recall"] for row in subset],
                    [baseline[row["case_id"]]["gold_source_recall"] for row in subset],
                ),
            }),
        }
    payload = {
        "artifact": "pace-reme-endpoint-reserve-posthoc-audit",
        "status": "completed_local_offline",
        "external_requests": 0,
        "gold_isolation": "All four frozen context arms were validated before the gold dataset was read.",
        "inputs_sha256": {str(preflight): _sha256(preflight), str(Path(dataset)): _sha256(Path(dataset))},
        "summary": summary,
        "decision": {
            "promote_head_only": False,
            "promote_tail_only": False,
            "promote_head_and_tail": False,
            "reason": "Endpoint reserve effects are context proxies only; no answer-level, semantic, safety or clinical evidence authorizes promotion.",
            "retain_candidate_limit": 8,
            "retain_rrf_k": 60,
            "mandatory_reme": True,
        },
        "rows": metrics,
        "limitations": [
            "Lexical claim overlap and source-ID recall are retrieval/context proxies, not entailment or answer quality.",
            "No answer generation, Judge, semantic review or safety verdict was performed.",
        ],
    }
    if out is not None:
        out = Path(out)
        if out.exists():
            raise FileExistsError(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preflight", type=Path, default=DEFAULT_PREFLIGHT)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    payload = audit(preflight=args.preflight, dataset=args.dataset, out=args.out)
    print(json.dumps({"status": payload["status"], "summary": payload["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


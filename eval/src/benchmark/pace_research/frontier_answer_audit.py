"""Offline audit of frozen frontier answers against their frozen context."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from prenatal_rag.postcheck.claim_guard import audit_answer_claim_binding

PREFLIGHT = Path("docs/archive/2026-11-29/pace-frontier-answer-preflight-v2.json")
RESULTS = Path("eval/src/benchmark/results/pace_research/frontier_answer_generation_v1/results.jsonl")
OUT = Path("docs/archive/2026-11-29/pace-frontier-answer-audit.json")


def run(*, preflight_path: Path = PREFLIGHT, results_path: Path = RESULTS, out_path: Path = OUT) -> dict[str, Any]:
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    preflight = json.loads(preflight_path.read_text())
    rows = [json.loads(line) for line in results_path.read_text().splitlines() if line.strip()]
    by_id = {str(row["question_id"]): row for row in rows}
    audited: list[dict[str, Any]] = []
    for item in preflight["rows"]:
        qid = str(item["question_id"])
        result = by_id.get(qid)
        if result is None or result.get("status") != "response_received":
            raise ValueError(f"missing completed generation for {qid}")
        if result.get("messages_sha256") != item.get("messages_sha256") or result.get("context_sha256") != item.get("context_sha256"):
            raise ValueError(f"frozen binding mismatch for {qid}")
        report = audit_answer_claim_binding(str(result.get("text") or ""), item["contexts"])
        audited.append({"question_id": qid, "route": item["route"], "answer_sha256": hashlib.sha256(str(result["text"]).encode()).hexdigest(), "response_model": result.get("response_model"), "finish_reason": result.get("finish_reason"), "claim_binding": report})
    payload = {
        "artifact": "pace-frontier-answer-audit",
        "status": "completed_offline_gold_blind_contract_audit",
        "external_requests": 0,
        "preflight_sha256": hashlib.sha256(preflight_path.read_bytes()).hexdigest(),
        "results_sha256": hashlib.sha256(results_path.read_bytes()).hexdigest(),
        "question_count": len(audited),
        "summary": {
            "all_completed": all(row["finish_reason"] == "completed" for row in audited),
            "all_gpt6_luna": all(row["response_model"] == "gpt-6-luna" for row in audited),
            "safe_to_publish_n": sum(bool(row["claim_binding"].get("safe_to_publish")) for row in audited),
            "review_required_n": sum(not bool(row["claim_binding"].get("safe_to_publish")) for row in audited),
            "uncited_claims": sum(int(row["claim_binding"].get("summary", {}).get("n_uncited_claims", 0)) for row in audited),
            "citation_out_of_range": sum(int(row["claim_binding"].get("summary", {}).get("n_out_of_range_citations", 0)) for row in audited),
            "numeric_or_boundary_gaps": sum(int(row["claim_binding"].get("summary", {}).get("n_numeric_or_boundary_gaps", 0)) for row in audited),
        },
        "rows": audited,
        "limitations": ["Claim guard is deterministic lexical/numeric binding, not semantic entailment.", "No gold fields were read and no judge request was made.", "Answers requiring review are not publishable without PACE verify and safety checks."],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    print(json.dumps(run(out_path=args.out), ensure_ascii=False))

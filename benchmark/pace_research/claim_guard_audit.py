"""Run the deterministic post-generation claim-binding audit."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from prenatal_rag.postcheck.claim_guard import audit_answer_claim_binding

REPO = Path(__file__).resolve().parents[2]


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def audit(run_dir: Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    cases = {row["question_id"]: row for row in _jsonl(run_dir / "cases.jsonl")}
    paired = json.loads((run_dir / "paired-results.json").read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    for item in paired["results"]:
        qid = str(item["question_id"])
        for system in ("PACE", "ReMe"):
            report = audit_answer_claim_binding(item[system]["answer"], cases[qid]["systems"][system])
            rows.append({"question_id": qid, "system": system, **report})
    summary: dict[str, Any] = {}
    for system in ("PACE", "ReMe"):
        selected = [row for row in rows if row["system"] == system]
        summary[system] = {
            "n_questions": len(selected),
            "review_required": sum(row["status"] == "review_required" for row in selected),
            "uncited_claims": sum(row["summary"]["n_uncited_claims"] for row in selected),
            "numeric_or_boundary_gaps": sum(row["summary"]["n_numeric_or_boundary_gaps"] for row in selected),
            "risky_claims": sum(row["summary"]["n_risky_claims"] for row in selected),
        }
    return {
        "artifact": "claim-guard-posthoc-audit",
        "status": "completed_no_model_requests",
        "run_dir": str(run_dir),
        "summary": summary,
        "rows": rows,
        "limitations": [
            "This is a deterministic lexical/boundary triage report, not semantic entailment.",
            "It never reads gold labels and never rewrites answers.",
            "A flagged claim requires review; it is not proof of a false claim.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    payload = audit(args.run_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Classify alternate-Judge contract failures without making requests.

This audit deliberately does not turn malformed or truncated Judge responses
into scores.  It separates transport/output truncation from quote-contract
violations so exploratory gpt-6-luna diagnostics cannot be mistaken for model
quality evidence.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any


def _classify(row: dict[str, Any]) -> str:
    if row.get("status") != "judge_contract_error":
        return str(row.get("status") or "unknown")
    finish = str(row.get("finish_reason") or "").casefold()
    error = str(row.get("error") or "").casefold()
    if finish == "max_output_tokens" or "jsondecodeerror" in error:
        return "truncated_or_malformed_json"
    if "answer_quote" in error or "context_quote" in error:
        return "quote_substring_contract"
    if "claim_assessments" in error:
        return "claim_assessment_contract"
    return "other_contract_error"


def audit(path: Path) -> dict[str, Any]:
    rows = [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    categories = Counter(_classify(row) for row in rows)
    model_pairs = sorted({(str(row.get("request_model") or ""), str(row.get("response_model") or "")) for row in rows})
    return {
        "artifact": "alternate-judge-contract-audit",
        "source": str(Path(path)),
        "n_rows": len(rows),
        "categories": dict(sorted(categories.items())),
        "scored_rows": categories.get("scored", 0),
        "contract_error_rows": sum(row.get("status") == "judge_contract_error" for row in rows),
        "request_error_rows": categories.get("request_error", 0),
        "request_response_models": [list(pair) for pair in model_pairs],
        "policy": "Only rows with status=scored are eligible for exploratory summaries; contract failures remain unscored.",
        "external_requests": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("results", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = audit(args.results)
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


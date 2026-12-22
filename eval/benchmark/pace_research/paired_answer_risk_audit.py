"""Offline risk audit for frozen paired answers; never makes model calls."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from benchmark.pace_research.paired_framework_run import render_context

REPO = Path(__file__).resolve().parents[3]
NUMBER_RE = re.compile(r"(?<![A-Za-z])\d+(?:\.\d+)?\s*(?:%|mm|毫米|周|周岁)?", re.I)


def audit(run_dir: Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    cases = {x["question_id"]: x for x in map(json.loads, (run_dir / "cases.jsonl").read_text().splitlines())}
    generations = {(x["question_id"], x["system"]): x for x in map(json.loads, (run_dir / "generation.jsonl").read_text().splitlines())}
    judges = {(x["question_id"], x["system"]): x for x in map(json.loads, (run_dir / "judge.jsonl").read_text().splitlines())}
    rows: list[dict[str, Any]] = []
    for (qid, system), generation in sorted(generations.items()):
        answer = str(generation.get("text", ""))
        context = render_context(cases[qid]["systems"][system], version="common-evidence-v1")
        numbers = sorted(set(m.group(0).strip() for m in NUMBER_RE.finditer(answer)))
        unsupported = [value for value in numbers if value not in context]
        judge = judges.get((qid, system), {})
        rows.append({
            "question_id": qid,
            "system": system,
            "answer_status": generation.get("answer_status"),
            "judge_status": judge.get("status", "missing"),
            "answer_numbers": numbers,
            "numbers_absent_from_context": unsupported,
            "risk_flag": bool(unsupported),
        })
    return {
        "artifact": "paired-answer-risk-audit",
        "run_dir": str(run_dir),
        "rows": rows,
        "summary": {
            "n_answers": len(rows),
            "n_with_numbers_absent_from_context": sum(row["risk_flag"] for row in rows),
            "n_judge_scored": sum(row["judge_status"] == "scored" for row in rows),
            "n_judge_contract_errors": sum(row["judge_status"] == "judge_contract_error" for row in rows),
        },
        "interpretation": "Lexical risk flag only; absence from context does not prove a claim is medically false.",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(args.run_dir)
    target = args.output or args.run_dir / "paired-answer-risk-audit.json"
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

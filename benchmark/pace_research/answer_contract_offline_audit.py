"""Audit ReMe+ citation/facet routing on a completed frozen answer batch.

This is a post-generation diagnostic: it reads the question, rendered context
and answers, but never changes a response or sends a model request.  It does
not claim semantic support; it only checks citation syntax and routing of
citations to lexical facet candidates.
"""

from __future__ import annotations

import argparse
import json
import statistics
from dataclasses import replace
from pathlib import Path
from typing import Any

from prenatal_rag.evidence.reme_plus import (
    RemePlusContext,
    RemePlusFragment,
    rerank_reme_context,
)
from prenatal_rag.evidence.reme_plus_pipeline import (
    ReMePlusPipelineResult,
    audit_reme_plus_answer,
)

REPO = Path(__file__).resolve().parents[2]
DEFAULT_RUN = REPO / "benchmark/results/pace_research/paired_framework/20261114-gpt41mini-judge-retry-v3"
DEFAULT_OUT = REPO / "tmp/reme-plus-answer-contract-audit-20261116.json"


def _read_cases(path: Path) -> dict[str, dict[str, Any]]:
    rows = []
    for line in (path / "cases.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return {str(row["question_id"]): row for row in rows}


def _synthetic_result(question: str, context: list[dict[str, Any]]) -> ReMePlusPipelineResult:
    fragments = tuple(
        RemePlusFragment(
            id=f"{index}:0",
            text=str(item.get("text", "")),
            source_id=str(item.get("source_id", "")),
            retrieval_rank=index,
        )
        for index, item in enumerate(context, 1)
    )
    # This audit replays a frozen pre-ReMe+ answer batch. Pin the historical
    # equal-weight, pre-source-identity routing semantics so production
    # improvements do not rewrite its baseline counts.
    ranked = rerank_reme_context(
        question,
        fragments,
        whole_question_weight=1.0,
        source_identity_guard=False,
    )
    # The answer's E labels refer to the order shown to the generator, not
    # the order produced by a subsequent facet rerank. Candidate IDs remain
    # stable, so only restore fragment ordering before resolving citations.
    ranked = replace(ranked, ordered_fragments=fragments)
    return ReMePlusPipelineResult(
        question=question,
        native_fragments=fragments,
        context=ranked,
        added_fragment_ids=(),
        replaced_fragment_ids=(),
        answer_contract="",
        budget={},
        trace=(),
        search_failures=(),
        status="complete",
        fingerprint="frozen-posthoc",
    )


def audit(*, run_dir: Path = DEFAULT_RUN) -> dict[str, Any]:
    run_dir = Path(run_dir)
    paired = json.loads((run_dir / "paired-results.json").read_text(encoding="utf-8"))
    if paired.get("status") != "completed" or not paired.get("all_answer_judges_scored"):
        raise ValueError("answer contract audit requires a complete paired answer batch")
    cases = _read_cases(run_dir)
    rows: list[dict[str, Any]] = []
    for item in paired["results"]:
        qid = str(item["question_id"])
        question = str(cases[qid].get("question", ""))
        if not question:
            raise ValueError(f"frozen case has no question: {qid}")
        for system in ("PACE", "ReMe"):
            result = _synthetic_result(question, cases[qid]["systems"][system])
            report = audit_reme_plus_answer(item[system]["answer"], result)
            rows.append({"question_id": qid, "system": system, **report})

    summary: dict[str, Any] = {}
    for system in ("PACE", "ReMe"):
        selected = [row for row in rows if row["system"] == system]
        statuses: dict[str, int] = {}
        for row in selected:
            statuses[row["status"]] = statuses.get(row["status"], 0) + 1
        summary[system] = {
            "status_counts": statuses,
            "mean_missing_facets": statistics.mean(len(row["missing_facets"]) for row in selected),
            "mean_cited_indices": statistics.mean(len(row["cited_indices"]) for row in selected),
            "n_questions": len(selected),
        }
    return {
        "artifact": "reme-plus-answer-contract-offline-audit",
        "status": "completed_posthoc_no_model_requests",
        "run_dir": str(run_dir),
        "question_count": len({row["question_id"] for row in rows}),
        "selection_gold_isolation": "gold fields were not read; only frozen question, context and answer text were audited",
        "summary": summary,
        "limitations": [
            "Facet routing is lexical and does not establish semantic entailment.",
            "The frozen batch was generated before this contract existed; this is a retrospective diagnostic.",
            "A complete citation route does not imply a correct answer.",
        ],
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"output exists; refusing overwrite: {args.out}")
    payload = audit(run_dir=args.run_dir)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

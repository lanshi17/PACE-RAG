"""Offline counterfactual audit for query-reranking frozen PACE fragments."""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

from benchmark.pace_research.gold_facet_evidence_coverage import (
    DEFAULT_DATASET,
    DEFAULT_PACE_STORE,
    DEFAULT_RUN,
    lexical_coverage,
    rebuild_frozen_pace_candidates,
    select_fragments,
)

REPO = Path(__file__).resolve().parents[3]
DEFAULT_OUT = DEFAULT_RUN / "fragment-rerank-counterfactual-audit.json"


def audit(*, run_dir: Path = DEFAULT_RUN, dataset_path: Path = DEFAULT_DATASET,
          store_path: Path = DEFAULT_PACE_STORE) -> dict:
    run_dir, dataset_path, store_path = Path(run_dir), Path(dataset_path), Path(store_path)
    protocol = json.loads((run_dir / "protocol.json").read_text(encoding="utf-8"))
    cases = {row["question_id"]: row for row in (json.loads(line) for line in (run_dir / "cases.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())}
    dataset = {row["question_id"]: row for row in json.loads(dataset_path.read_text(encoding="utf-8"))}
    comparison = json.loads((REPO / protocol["materials"]["comparison"]["path"]).read_text(encoding="utf-8"))
    rows = {row["question_id"]: row for row in comparison["records"]}
    if set(cases) != set(protocol["materials"]["question_ids"]) or not set(cases) <= set(rows):
        raise ValueError("frozen case/question IDs do not match")
    rerank_control = (
        protocol.get("diagnostic_context_design")
        == "pace_fragment_rerank_vs_original_pace_fragment_selection"
    )
    max_fragment_tokens = int(comparison["selector"]["fragment_max_tokens"])
    fragments, _ = rebuild_frozen_pace_candidates(list(cases), dataset, store_path=store_path, max_fragment_tokens=max_fragment_tokens)
    details = []
    baseline_values, reranked_values = [], []
    changed_questions = 0
    for qid in protocol["materials"]["question_ids"]:
        required_roles = rows[qid]["pace_selector"]["required_roles"]
        baseline = select_fragments(dataset[qid], fragments[qid], required_roles, rerank_fragments=False)
        reranked = select_fragments(dataset[qid], fragments[qid], required_roles, rerank_fragments=True)
        baseline_context = cases[qid]["systems"]["ReMe"] if rerank_control else cases[qid]["systems"]["PACE"]
        reranked_context = cases[qid]["systems"]["PACE"] if rerank_control else reranked

        def signature(items):
            return [
                (str(item["fragment_id"]), str(item["source_id"]), str(item["text"]).strip())
                for item in items
            ]

        if signature(baseline) != signature(baseline_context):
            raise ValueError(f"frozen baseline selector replay mismatch: {qid}")
        if signature(reranked) != signature(reranked_context):
            raise ValueError(f"frozen reranked selector replay mismatch: {qid}")
        if signature(baseline) != signature(reranked):
            changed_questions += 1
        for idx, claim in enumerate(dataset[qid]["must_have_statements"], 1):
            b = lexical_coverage(claim, baseline)
            r = lexical_coverage(claim, reranked)
            baseline_values.append(b["matched_term_ratio"])
            reranked_values.append(r["matched_term_ratio"])
            if b["matched_term_ratio"] != r["matched_term_ratio"]:
                details.append({"question_id": qid, "must_have_index": idx, "claim": claim,
                                "baseline": b, "reranked": r,
                                "delta": round(r["matched_term_ratio"] - b["matched_term_ratio"], 4)})
    deltas = [row["delta"] for row in details]
    return {
        "artifact": "pace-fragment-bm25-rerank-counterfactual-audit",
        "status": "completed_offline_no_model_requests",
        "external_requests": 0,
        "question_count": len(cases),
        "comparison_design": "reranked PACE against original PACE control" if rerank_control else "offline selector counterfactual against frozen original PACE selection",
        "must_have_count": len(baseline_values),
        "changed_question_count": changed_questions,
        "facet_delta_count": len(deltas),
        "baseline_mean_lexical_coverage": round(statistics.mean(baseline_values), 4),
        "reranked_mean_lexical_coverage": round(statistics.mean(reranked_values), 4),
        "overall_mean_facet_coverage_delta": round(statistics.mean(reranked_values) - statistics.mean(baseline_values), 4),
        "mean_changed_facet_coverage_delta": round(statistics.mean(deltas), 4) if deltas else 0.0,
        "positive_delta_facets": sum(delta > 0 for delta in deltas),
        "negative_delta_facets": sum(delta < 0 for delta in deltas),
        "zero_delta_facets": sum(delta == 0 for delta in deltas),
        "method": "rerank fragments within frozen BM25 top-16 anchors, then apply identical frozen joint selector",
        "limitations": ["Lexical overlap is not entailment or answer quality.", "No model request was made.", "Reranking is limited to the frozen BM25 top-16 anchor pool and can change selected fragment sets and counts; it does not add retrieved anchors or establish a production promotion."],
        "changed_facets": details,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    result = audit()
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("question_count", "must_have_count", "changed_question_count", "baseline_mean_lexical_coverage", "reranked_mean_lexical_coverage", "overall_mean_facet_coverage_delta", "mean_changed_facet_coverage_delta", "positive_delta_facets", "negative_delta_facets")}, ensure_ascii=False))


if __name__ == "__main__":
    main()

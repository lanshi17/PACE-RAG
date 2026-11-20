"""Compare ReMe+ and native ReMe deterministic fallback without model calls."""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from typing import Any

from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from benchmark.pace_research.reme_plus_pipeline_offline_audit import (
    DEFAULT_ANCHORS,
    DEFAULT_COMPARISON,
    DEFAULT_DATASET,
    DEFAULT_REME,
    DEFAULT_STORE,
    FrozenReMeBackend,
    _load,
)
from prenatal_rag.evidence.reme_plus_pipeline import (
    AnswerGateError,
    EvidenceStoreBackend,
    ReMePlusPipeline,
    ReMePlusPipelineConfig,
)
from prenatal_rag.evidence_store import EvidenceStore

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "tmp/reme-plus-v50-fallback-paired-audit.json"


def _anchor_id(hit: dict[str, Any]) -> int:
    return int(str(hit.get("path", "")).rsplit("/", 1)[-1].split(".", 1)[0])


def _strict_accepts(result: Any, answer: str) -> bool:
    try:
        return bool(result.finalize_answer(answer, strict=True).get("accepted"))
    except AnswerGateError:
        return False


def audit() -> dict[str, Any]:
    dataset = {str(row["question_id"]): row for row in _load(DEFAULT_DATASET)}
    reme_rows = {str(row["question_id"]): row for row in _load(DEFAULT_REME)["rows"]}
    comparison_rows = {
        str(row["question_id"]): row for row in _load(DEFAULT_COMPARISON)["records"]
    }
    manifest = {int(row["anchor_id"]): row for row in _load(DEFAULT_ANCHORS)}
    plus_claim_scores: list[float] = []
    reme_claim_scores: list[float] = []
    question_deltas: list[float] = []
    rows: list[dict[str, Any]] = []
    plus_accepted = 0
    reme_accepted = 0
    # The baseline deliberately disables ReMe+ facet additions and native
    # fragmentation, matching the native context fallback contract.
    baseline_config = ReMePlusPipelineConfig(
        facet_search=False,
        graph_repair_on_uncovered=False,
        native_fragmentation=False,
        native_budget_fraction=1.0,
    )
    with EvidenceStore(Path(DEFAULT_STORE), read_only=True) as store:
        supplemental = EvidenceStoreBackend(store)
        for qid, reme_row in reme_rows.items():
            question = str(dataset[qid]["question"])
            selected = {
                int(value)
                for value in comparison_rows[qid]["systems"][
                    "ReMe_expanded_ordered_pack"
                ]["selected_anchor_ids"]
            }
            hits = [
                hit
                for hit in reme_row.get("results", [])
                if _anchor_id(hit) in selected
            ]
            plus = ReMePlusPipeline(
                FrozenReMeBackend(hits),
                supplemental_backend=supplemental,
                source_manifest=manifest,
            ).run(question)
            baseline = ReMePlusPipeline(
                FrozenReMeBackend(hits),
                source_manifest=manifest,
                config=baseline_config,
            ).run(question)
            plus_final = plus.finalize_with_fallback(None)
            plus_answer = plus_final["answer"]
            reme_answer = baseline.extractive_answer()
            if plus_final["accepted"]:
                plus_accepted += 1
            if _strict_accepts(baseline, reme_answer):
                reme_accepted += 1

            # Gold is read only after both deterministic answers are built and
            # strict citation gates have run.
            claims = [str(item) for item in dataset[qid].get("must_have_statements", [])]
            plus_scores = [
                lexical_coverage(claim, [{"text": plus_answer}])["matched_term_ratio"]
                for claim in claims
            ]
            reme_scores = [
                lexical_coverage(claim, [{"text": reme_answer}])["matched_term_ratio"]
                for claim in claims
            ]
            plus_claim_scores.extend(plus_scores)
            reme_claim_scores.extend(reme_scores)
            question_delta = statistics.mean(plus_scores) - statistics.mean(reme_scores) if claims else 0.0
            question_deltas.append(question_delta)
            rows.append(
                {
                    "question_id": qid,
                    "plus_mean_claim_lexical_coverage": statistics.mean(plus_scores) if plus_scores else None,
                    "reme_mean_claim_lexical_coverage": statistics.mean(reme_scores) if reme_scores else None,
                    "delta_plus_minus_reme": question_delta,
                    "plus_accepted": plus_final["accepted"],
                    "reme_accepted": _strict_accepts(baseline, reme_answer),
                }
            )
    summary = {
        "question_count": len(rows),
        "plus_mean_claim_lexical_coverage": statistics.mean(plus_claim_scores),
        "reme_mean_claim_lexical_coverage": statistics.mean(reme_claim_scores),
        "aggregate_claim_delta_plus_minus_reme": statistics.mean(plus_claim_scores) - statistics.mean(reme_claim_scores),
        "mean_question_delta_plus_minus_reme": statistics.mean(question_deltas),
        "positive_questions": sum(delta > 1e-9 for delta in question_deltas),
        "negative_questions": sum(delta < -1e-9 for delta in question_deltas),
        "tied_questions": sum(abs(delta) <= 1e-9 for delta in question_deltas),
        "plus_strict_accepted": plus_accepted,
        "reme_strict_accepted": reme_accepted,
        "external_requests": 0,
    }
    return {
        "artifact": "reme-plus-v50-fallback-paired-audit",
        "status": "completed_offline_gold_posthoc",
        "selection_gold_isolation": "gold statements are read only after both fallback answers are constructed and gated",
        "summary": summary,
        "limitations": [
            "Claim lexical coverage is a text proxy, not semantic entailment or a model Judge score.",
            "This evaluates the deterministic failure fallback only; it does not establish promotion eligibility.",
            "No model, Judge, ReMe service or network request was used.",
        ],
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"output exists; refusing to overwrite: {args.out}")
    payload = audit()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

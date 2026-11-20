"""Audit ReMe+ extractive fallback on frozen retrieval inputs without model calls.

Selection and fallback construction receive only the question, frozen ReMe
hits, the source manifest and the local EvidenceStore.  Gold statements are
read only after the fallback has been finalized, so the lexical report is
posthoc evidence rather than a selector input.
"""

from __future__ import annotations

import argparse
import json
import re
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
DEFAULT_OUT = REPO / "tmp/reme-plus-v48-extractive-fallback-audit.json"


def _anchor_id(hit: dict[str, Any]) -> int:
    return int(str(hit.get("path", "")).rsplit("/", 1)[-1].split(".", 1)[0])


def audit(
    *,
    dataset_path: Path = DEFAULT_DATASET,
    reme_path: Path = DEFAULT_REME,
    comparison_path: Path = DEFAULT_COMPARISON,
    anchors_path: Path = DEFAULT_ANCHORS,
    store_path: Path = DEFAULT_STORE,
) -> dict[str, Any]:
    dataset = {str(row["question_id"]): row for row in _load(dataset_path)}
    reme_rows = {str(row["question_id"]): row for row in _load(reme_path)["rows"]}
    comparison_rows = {
        str(row["question_id"]): row for row in _load(comparison_path)["records"]
    }
    source_manifest = {
        int(row["anchor_id"]): row for row in _load(anchors_path)
    }
    if set(reme_rows) != set(comparison_rows) or not set(reme_rows).issubset(dataset):
        raise ValueError("frozen fallback materials have different question IDs")

    config = ReMePlusPipelineConfig()
    rows: list[dict[str, Any]] = []
    with EvidenceStore(Path(store_path), read_only=True) as store:
        supplemental = EvidenceStoreBackend(store)
        for qid, reme_row in reme_rows.items():
            question = str(dataset[qid]["question"])
            selected_ids = {
                int(value)
                for value in comparison_rows[qid]["systems"][
                    "ReMe_expanded_ordered_pack"
                ]["selected_anchor_ids"]
            }
            native_hits = [
                hit
                for hit in reme_row.get("results", [])
                if _anchor_id(hit) in selected_ids
            ]
            result = ReMePlusPipeline(
                FrozenReMeBackend(native_hits),
                supplemental_backend=supplemental,
                source_manifest=source_manifest,
                config=config,
            ).run(question)
            try:
                finalized = result.finalize_with_fallback(None, strict=True)
                answer = str(finalized.get("answer", ""))
                accepted = bool(finalized.get("accepted"))
                gate_status = str(finalized.get("audit", {}).get("status", ""))
            except AnswerGateError as exc:
                answer = result.extractive_answer()
                accepted = False
                gate_status = type(exc).__name__

            # Gold is intentionally accessed only after context and fallback
            # output have been produced and passed through the strict gate.
            claims = [str(item) for item in dataset[qid].get("must_have_statements", [])]
            coverage = lexical_coverage(claims[0], [{"text": answer}]) if claims else None
            claim_scores = [
                lexical_coverage(claim, [{"text": answer}])["matched_term_ratio"]
                for claim in claims
            ]
            rows.append(
                {
                    "question_id": qid,
                    "accepted": accepted,
                    "gate_status": gate_status,
                    "answer_chars": len(answer),
                    "citation_count": len({
                        int(value)
                        for value in re.findall(r"\[E(\d+)\]", answer)
                    }),
                    "uncovered_facets": len(result.uncovered_facets),
                    "claim_lexical_coverage": claim_scores,
                    "first_claim_coverage_probe": coverage["matched_term_ratio"] if coverage else None,
                }
            )

    scores = [score for row in rows for score in row["claim_lexical_coverage"]]
    accepted_count = sum(1 for row in rows if row["accepted"])
    return {
        "artifact": "reme-plus-v48-extractive-fallback-audit",
        "status": "completed_offline_gold_posthoc",
        "external_requests": 0,
        "selection_gold_isolation": "gold statements are read only after pipeline selection, fallback construction and strict finalization",
        "question_count": len(rows),
        "accepted_count": accepted_count,
        "failed_count": len(rows) - accepted_count,
        "questions_with_uncovered_facets": sum(row["uncovered_facets"] > 0 for row in rows),
        "mean_claim_lexical_coverage": statistics.mean(scores) if scores else None,
        "mean_answer_chars": statistics.mean(row["answer_chars"] for row in rows) if rows else None,
        "max_answer_chars": max((row["answer_chars"] for row in rows), default=0),
        "mean_citations": statistics.mean(row["citation_count"] for row in rows) if rows else None,
        "config": {
            "supplemental_sources_per_query": config.supplemental_sources_per_query,
            "max_items": 24,
            "sentences_per_facet": 16,
        },
        "rows": rows,
        "limitations": [
            "Claim lexical coverage is a retrieval/text proxy, not semantic entailment.",
            "The fallback copies selected evidence sentences and does not prove answer correctness.",
            "No model, Judge, ReMe service or network request was used.",
        ],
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
    print(json.dumps({
        key: payload[key]
        for key in ("question_count", "accepted_count", "failed_count", "mean_claim_lexical_coverage", "max_answer_chars", "external_requests")
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

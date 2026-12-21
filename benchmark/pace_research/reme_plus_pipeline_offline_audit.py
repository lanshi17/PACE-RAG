"""Gold-posthoc audit of the ReMe+ runtime on a frozen ReMe context.

The pipeline itself receives only the question, frozen native ReMe hits and an
optional local EvidenceStore supplemental backend.  Dataset gold fields are
read only after each context has been produced.  No model, ReMe service, or
network request is used.
"""

from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[2]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import json
import statistics
from pathlib import Path
from typing import Any

from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from reme_pace_adapter import (
    ReMePlusPipeline,
    ReMePlusPipelineConfig,
    ReMeSearchResponse,
    EvidenceStoreBackend,
)
from prenatal_rag.evidence_store import EvidenceStore

REPO = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_REME = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/reme-results.json"
DEFAULT_COMPARISON = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v3.json"
DEFAULT_ANCHORS = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/anchors.json"
DEFAULT_STORE = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store"
DEFAULT_OUT = REPO / "tmp/reme-plus-pipeline-offline-audit-20261116.json"


class FrozenReMeBackend:
    def __init__(self, hits: list[dict[str, Any]]) -> None:
        self.hits = tuple(hits)
        self.queries: list[str] = []

    def search(self, *, query: str, limit: int, **kwargs: Any) -> ReMeSearchResponse:
        self.queries.append(str(query))
        return ReMeSearchResponse(query=str(query), hits=self.hits[:limit])


def _load(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def audit(
    *,
    dataset_path: Path = DEFAULT_DATASET,
    reme_path: Path = DEFAULT_REME,
    comparison_path: Path = DEFAULT_COMPARISON,
    anchors_path: Path = DEFAULT_ANCHORS,
    store_path: Path = DEFAULT_STORE,
    coverage_repair: bool = False,
    repair_min_score: float = 0.25,
    repair_margin: float = 0.10,
) -> dict[str, Any]:
    dataset = {str(row["question_id"]): row for row in _load(dataset_path)}
    reme = _load(reme_path)
    comparison = _load(comparison_path)
    manifest = {int(row["anchor_id"]): row for row in _load(anchors_path)}
    comparison_rows = {str(row["question_id"]): row for row in comparison["records"]}
    reme_rows = {str(row["question_id"]): row for row in reme["rows"]}
    if set(dataset) < set(reme_rows) or set(reme_rows) != set(comparison_rows):
        raise ValueError("frozen dataset, ReMe results and comparison question IDs differ")
    if comparison.get("materials", {}).get("dataset_sha256"):
        import hashlib

        digest = hashlib.sha256(Path(dataset_path).read_bytes()).hexdigest()
        if digest != comparison["materials"]["dataset_sha256"]:
            raise ValueError("dataset hash differs from frozen comparison")

    config = ReMePlusPipelineConfig(
        search_limit=8,
        max_candidates=32,
        context_budget=8192,
        preserve_native=True,
        coverage_repair=coverage_repair,
        repair_min_score=repair_min_score,
        repair_margin=repair_margin,
    )
    rows: list[dict[str, Any]] = []
    baseline_scores: list[float] = []
    plus_scores: list[float] = []
    baseline_recall: list[float] = []
    plus_recall: list[float] = []
    preservation_failures: list[str] = []
    with EvidenceStore(Path(store_path), read_only=True) as store:
        supplemental = EvidenceStoreBackend(store)
        for qid, reme_row in reme_rows.items():
            question = str(dataset[qid]["question"])
            selected_ids = {
                int(anchor)
                for anchor in comparison_rows[qid]["systems"]["ReMe_expanded_ordered_pack"]["selected_anchor_ids"]
            }
            native_hits = [
                hit
                for hit in reme_row.get("results", [])
                if int(str(hit.get("path", "")).rsplit("/", 1)[-1].split(".", 1)[0]) in selected_ids
            ]
            primary = FrozenReMeBackend(native_hits)
            result = ReMePlusPipeline(
                primary,
                supplemental_backend=supplemental,
                source_manifest=manifest,
                config=config,
            ).run(question)
            # Only now read gold-derived fields for the audit report.
            claims = [str(item) for item in dataset[qid].get("must_have_statements", [])]
            native_cov = [
                lexical_coverage(claim, [{"text": item.text} for item in result.native_fragments])["matched_term_ratio"]
                for claim in claims
            ]
            plus_cov = [
                lexical_coverage(claim, [{"text": item.text} for item in result.ordered_fragments])["matched_term_ratio"]
                for claim in claims
            ]
            gold_sources = {
                str(item["guide"])
                for item in dataset[qid].get("gold_sources", [])
                if isinstance(item, dict) and item.get("guide")
            }
            native_sources = {item.source_id for item in result.native_fragments}
            plus_sources = {item.source_id for item in result.ordered_fragments}
            if gold_sources:
                baseline_recall.append(len(gold_sources & native_sources) / len(gold_sources))
                plus_recall.append(len(gold_sources & plus_sources) / len(gold_sources))
            baseline_scores.extend(native_cov)
            plus_scores.extend(plus_cov)
            def native_anchor_key(item: Any) -> str:
                metadata = getattr(item, "metadata", {}) or {}
                anchor = metadata.get("anchor_id")
                return str(anchor) if anchor is not None else f"path:{metadata.get('path', item.source_id)}"

            native_anchor_ids = {native_anchor_key(item) for item in result.native_fragments}
            selected_anchor_ids = {native_anchor_key(item) for item in result.ordered_fragments}
            if not native_anchor_ids.issubset(selected_anchor_ids):
                preservation_failures.append(qid)
            topic_gate_steps = [step for step in result.trace if step.get("stage") == "differential_topic_gate"]
            topic_gate_skipped = sum(
                sum(int(value) for value in step.get("skipped_by_query", {}).values())
                for step in topic_gate_steps
            )
            query_candidate_steps = [
                step for step in result.trace if step.get("stage") == "supplemental_query_candidates"
            ]
            query_candidate_counts: dict[str, int] = {}
            for step in query_candidate_steps:
                for query, count in step.get("queries", {}).items():
                    query_candidate_counts[str(query)] = query_candidate_counts.get(str(query), 0) + int(count)
            rows.append(
                {
                    "question_id": qid,
                    "native_count": len(result.native_fragments),
                    "selected_count": len(result.ordered_fragments),
                    "added_count": len(result.added_fragment_ids),
                    "read_repair_count": int(result.budget.get("read_repair_count", 0)),
                    "facet_count": len(result.context.facets),
                    "uncovered_facets": len(result.uncovered_facets),
                    "uncovered_facet_text": list(result.uncovered_facets),
                    "native_preserved": native_anchor_ids.issubset(selected_anchor_ids),
                    "native_mean_lexical_coverage": statistics.mean(native_cov) if native_cov else None,
                    "reme_plus_mean_lexical_coverage": statistics.mean(plus_cov) if plus_cov else None,
                    "native_source_recall": len(gold_sources & native_sources) / len(gold_sources) if gold_sources else None,
                    "reme_plus_source_recall": len(gold_sources & plus_sources) / len(gold_sources) if gold_sources else None,
                    "status": result.status,
                    "fingerprint": result.fingerprint,
                    "differential_topic_gate_skipped": topic_gate_skipped,
                    "supplemental_query_candidate_counts": query_candidate_counts,
                }
            )
    return {
        "artifact": "reme-plus-runtime-frozen-reme-pipeline-audit",
        "status": "completed_offline_gold_posthoc",
        "external_requests": 0,
        "selection_gold_isolation": "pipeline received question and frozen ReMe hits; gold read only after context production",
        "question_count": len(rows),
        "facet_count": sum(row["facet_count"] for row in rows),
        "uncovered_facet_count": sum(row["uncovered_facets"] for row in rows),
        "questions_with_uncovered_facets": sum(row["uncovered_facets"] > 0 for row in rows),
        "native_mean_lexical_coverage": statistics.mean(baseline_scores) if baseline_scores else None,
        "reme_plus_mean_lexical_coverage": statistics.mean(plus_scores) if plus_scores else None,
        "mean_lexical_coverage_delta": statistics.mean(plus_scores) - statistics.mean(baseline_scores) if baseline_scores else None,
        "native_mean_source_recall": statistics.mean(baseline_recall) if baseline_recall else None,
        "reme_plus_mean_source_recall": statistics.mean(plus_recall) if plus_recall else None,
        "native_preservation_failure_count": len(preservation_failures),
        "native_preservation_failure_ids": preservation_failures,
        "mean_added_fragments": statistics.mean([row["added_count"] for row in rows]) if rows else None,
        "read_repair_count": sum(row["read_repair_count"] for row in rows),
        "differential_topic_gate_skipped_count": sum(
            int(row.get("differential_topic_gate_skipped", 0)) for row in rows
        ),
        "config": {
            "search_limit": config.search_limit,
            "max_candidates": config.max_candidates,
            "context_budget": config.context_budget,
            "rrf_k": config.rrf_k,
            "whole_question_weight": config.whole_question_weight,
            "read_repair_on_parts": config.read_repair_on_parts,
            "max_read_repairs": config.max_read_repairs,
            "preserve_native": config.preserve_native,
            "native_fragmentation": config.native_fragmentation,
            "native_fragment_tokens": config.native_fragment_tokens,
            "native_budget_fraction": config.native_budget_fraction,
            "supplemental_sources_per_query": config.supplemental_sources_per_query,
            "differential_topic_gate": True,
            "coverage_repair": config.coverage_repair,
            "repair_min_score": config.repair_min_score,
            "repair_margin": config.repair_margin,
        },
        "limitations": [
            "Lexical coverage and source recall are retrieval proxies, not entailment or answer quality.",
            "The supplemental EvidenceStore is a frozen local diagnostic backend, not a live ReMe service.",
            "No gold field entered query planning, packing, or repair (repair disabled in this audit).",
        ],
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--coverage-repair", action="store_true")
    parser.add_argument("--repair-min-score", type=float, default=0.25)
    parser.add_argument("--repair-margin", type=float, default=0.10)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"output exists; refusing overwrite: {args.out}")
    result = audit(
        coverage_repair=args.coverage_repair,
        repair_min_score=args.repair_min_score,
        repair_margin=args.repair_margin,
    )
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("question_count", "native_mean_lexical_coverage", "reme_plus_mean_lexical_coverage", "mean_lexical_coverage_delta", "native_preservation_failure_count")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

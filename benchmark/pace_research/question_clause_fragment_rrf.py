"""Offline, gold-blind clause-RRF ordering ablation for frozen PACE fragments.

The selector sees only question text, question type, and the frozen top-16
fragment pool. Gold sources and must-have statements are read after each
selection is complete and are used only for an offline diagnostic report.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmark.pace_research.gold_facet_evidence_coverage import (  # noqa: E402
    DEFAULT_DATASET,
    DEFAULT_PACE_STORE,
    lexical_coverage,
    rebuild_frozen_pace_candidates,
    select_fragments,
)
from prenatal_rag.applicability import Applicability  # noqa: E402
from prenatal_rag.conditions import classify_text, parse_query_conditions  # noqa: E402
from prenatal_rag.evidence.joint_selection import (  # noqa: E402
    JointCandidate,
    JointSelectionConfig,
    select_joint,
)
from prenatal_rag.evidence.selection import EvidenceRole  # noqa: E402
from benchmark.pace_research.pace_offline import source_roles  # noqa: E402

DEFAULT_COMPARISON = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v3.json"
DEFAULT_OUT = REPO / "tmp/pace-question-clause-rrf-fragment-audit-20261115-v1.json"
CONJUNCTION_SPLIT = re.compile(
    r"\s+(?:and|but|whereas|while)\s+(?="
    r"how|what|which|when|where|whether|why|who|should|can|could|does|do|is|are|must|may\b)",
    flags=re.IGNORECASE,
)
TOKEN = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]", re.IGNORECASE)


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def question_facets(question: str) -> list[dict[str, Any]]:
    """Return the whole question plus sufficiently informative interrogative clauses."""
    full = re.sub(r"\s+", " ", str(question)).strip()
    if not full:
        return []
    parts = [re.sub(r"\s+", " ", p).strip(" ,;:?") for p in CONJUNCTION_SPLIT.split(full)]
    clauses = [part for part in parts if len(TOKEN.findall(part)) >= 4]
    deduped: list[str] = []
    seen: set[str] = set()
    for clause in clauses:
        key = clause.casefold()
        if key not in seen:
            deduped.append(clause)
            seen.add(key)
    facets = [{"kind": "whole_question", "text": full, "weight": 0.5}]
    facets.extend({"kind": "question_clause", "text": clause, "weight": 1.0} for clause in deduped if clause.casefold() != full.casefold())
    return facets


def clause_rrf_order(question: str, fragments: Sequence[Mapping[str, Any]], *, rrf_k: int = 60) -> list[dict[str, Any]]:
    """Fuse per-clause BM25 ranks; preserve baseline order for non-hits and ties."""
    if rrf_k <= 0:
        raise ValueError("rrf_k must be positive")
    from prenatal_rag.retrieval.bm25 import Bm25Index

    facets = question_facets(question)
    if not fragments or not facets:
        return [dict(item) for item in fragments]
    index = Bm25Index.build(
        (ordinal, str(item["source_id"]), str(item["text"]))
        for ordinal, item in enumerate(fragments)
    )
    scores = [0.0] * len(fragments)
    for facet in facets:
        hits = index.search(str(facet["text"]), k=len(fragments))
        for hit in hits:
            scores[int(hit.chunk_id)] += float(facet["weight"]) / (rrf_k + int(hit.rank))
    baseline_rank = {str(item["fragment_id"]): ordinal for ordinal, item in enumerate(fragments)}
    order = sorted(
        range(len(fragments)),
        key=lambda i: (-scores[i], baseline_rank[str(fragments[i]["fragment_id"])], str(fragments[i]["fragment_id"])),
    )
    return [dict(fragments[i]) for i in order]


def select_clause_rrf_fragments(
    question: Mapping[str, Any],
    fragments: Sequence[Mapping[str, Any]],
    required_roles: Sequence[str],
    *,
    rrf_k: int = 60,
) -> list[dict[str, Any]]:
    """Run the frozen joint selector over clause-RRF order without reading gold."""
    ordered = clause_rrf_order(str(question["question"]), fragments, rrf_k=rrf_k)
    if not ordered:
        return []
    required = frozenset(EvidenceRole(role) for role in required_roles)
    conditions = parse_query_conditions(str(question["question"]))
    n = len(ordered)
    candidates = [
        JointCandidate(
            id=str(row["fragment_id"]),
            text=str(row["text"]),
            source_id=str(row["source_id"]),
            retrieval_rank=rank,
            relevance=(n - rank + 1) / n,
            roles=source_roles(str(row["source_id"])),
            verdict=classify_text(str(row["text"]), conditions),
            anchor_valid=True,
        )
        for rank, row in enumerate(ordered, start=1)
    ]
    config = JointSelectionConfig(
        k=16,
        token_budget=8192,
        required_roles=required,
        comparison_intent=False,
        source_diversity_weight=0.4,
        source_penalty=0.5,
        stop_on_nonpositive=False,
    )
    selected = select_joint(
        candidates,
        k=16,
        token_budget=8192,
        required_roles=required,
        comparison_intent=False,
        config=config,
    )
    return [
        {
            "fragment_id": str(item.candidate.id),
            "anchor_id": str(item.candidate.id).split(":", 1)[0],
            "source_id": str(item.candidate.source_id),
            "text": str(item.candidate.text),
        }
        for item in selected.selected
    ]


def _selection_summary(question: Mapping[str, Any], selected: list[dict[str, Any]]) -> dict[str, Any]:
    statements = [str(item) for item in question.get("must_have_statements", [])]
    source_ids = {str(item.get("source_id", "")) for item in selected}
    gold_sources = {
        str(item["guide"])
        for item in question.get("gold_sources", [])
        if isinstance(item, dict) and item.get("guide")
    }
    coverage = [lexical_coverage(statement, selected)["matched_term_ratio"] for statement in statements]
    return {
        "n_selected": len(selected),
        "selected_source_count": len(source_ids),
        "gold_sources": sorted(gold_sources),
        "gold_sources_selected": sorted(gold_sources & source_ids),
        "gold_source_recall": len(gold_sources & source_ids) / len(gold_sources) if gold_sources else None,
        "facet_lexical_coverage": coverage,
        "mean_facet_lexical_coverage": statistics.mean(coverage) if coverage else None,
    }


def audit(
    *,
    comparison_path: Path = DEFAULT_COMPARISON,
    dataset_path: Path = DEFAULT_DATASET,
    store_path: Path = DEFAULT_PACE_STORE,
    rrf_k: int = 60,
) -> dict[str, Any]:
    comparison_path, dataset_path, store_path = Path(comparison_path), Path(dataset_path), Path(store_path)
    comparison = json.loads(comparison_path.read_text(encoding="utf-8"))
    dataset_rows = json.loads(dataset_path.read_text(encoding="utf-8"))
    if comparison.get("materials", {}).get("dataset_sha256") != sha256(dataset_path):
        raise ValueError("dataset differs from the frozen fragmented comparison")
    dataset = {str(row["question_id"]): row for row in dataset_rows}
    records = comparison.get("records", [])
    qids = [str(row["question_id"]) for row in records]
    if len(qids) != len(set(qids)) or set(qids) - set(dataset):
        raise ValueError("frozen comparison question IDs are invalid")
    max_fragment_tokens = int(comparison["selector"]["fragment_max_tokens"])
    pools, _ = rebuild_frozen_pace_candidates(
        qids, dataset, store_path=store_path, max_fragment_tokens=max_fragment_tokens
    )
    rows = []
    baseline_scores: list[float] = []
    clause_rrf_scores: list[float] = []
    changed_questions = 0
    for source_record in records:
        qid = str(source_record["question_id"])
        question = dataset[qid]
        required_roles = list(source_record["pace_selector"]["required_roles"])
        baseline = select_fragments(
            question,
            pools[qid],
            required_roles,
            rerank_fragments=False,
        )
        clause_rrf = select_clause_rrf_fragments(
            {"question": question["question"], "question_type": question.get("question_type", "")},
            pools[qid],
            required_roles,
            rrf_k=rrf_k,
        )
        baseline_ids = [str(item["fragment_id"]) for item in baseline]
        clause_ids = [str(item["fragment_id"]) for item in clause_rrf]
        if baseline_ids != [str(item["fragment_id"]) for item in source_record["pace_selector"]["selected_fragments"]]:
            raise ValueError(f"frozen baseline selector replay mismatch: {qid}")
        changed_questions += int(baseline_ids != clause_ids)
        # The selector has completed before the gold fields are read below.
        base_summary = _selection_summary(question, baseline)
        candidate_summary = _selection_summary(question, clause_rrf)
        baseline_scores.extend(base_summary["facet_lexical_coverage"])
        clause_rrf_scores.extend(candidate_summary["facet_lexical_coverage"])
        rows.append({
            "question_id": qid,
            "question_type": question.get("question_type", ""),
            "question_facets": question_facets(str(question["question"])),
            "baseline": {"selected_fragment_ids": baseline_ids, **base_summary},
            "clause_rrf": {"selected_fragment_ids": clause_ids, **candidate_summary},
        })
    facet_deltas = [right - left for left, right in zip(baseline_scores, clause_rrf_scores)]
    return {
        "artifact": "pace-question-clause-rrf-fragment-order-audit",
        "status": "completed_offline_gold_blind_selection_gold_posthoc",
        "external_requests": 0,
        "selection_inputs": ["question", "question_type", "frozen_BM25_top16_fragment_pool"],
        "dataset_sha256": sha256(dataset_path),
        "comparison_sha256": sha256(comparison_path),
        "fragment_store_sha256": sha256(store_path / "evidence.sqlite3"),
        "rrf_k": rrf_k,
        "question_count": len(rows),
        "must_have_count": len(facet_deltas),
        "changed_question_count": changed_questions,
        "baseline_mean_facet_lexical_coverage": statistics.mean(baseline_scores) if baseline_scores else None,
        "clause_rrf_mean_facet_lexical_coverage": statistics.mean(clause_rrf_scores) if clause_rrf_scores else None,
        "mean_lexical_coverage_delta": statistics.mean(facet_deltas) if facet_deltas else None,
        "positive_delta_facets": sum(delta > 0 for delta in facet_deltas),
        "negative_delta_facets": sum(delta < 0 for delta in facet_deltas),
        "zero_delta_facets": sum(delta == 0 for delta in facet_deltas),
        "limitations": [
            "Facet segmentation is deterministic and may split grammatical conjunctions imperfectly.",
            "Gold overlap and source recall are offline review metrics, not entailment, answer quality, or clinical correctness.",
            "The candidate reorders only the frozen BM25 top-16 fragment pool; it cannot recover sources absent from that pool.",
            "No model/provider requests were made and no gold values entered selection.",
        ],
        "records": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", type=Path, default=DEFAULT_COMPARISON)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--store", type=Path, default=DEFAULT_PACE_STORE)
    parser.add_argument("--rrf-k", type=int, default=60)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"output exists; refusing to overwrite: {args.out}")
    result = audit(
        comparison_path=args.comparison,
        dataset_path=args.dataset,
        store_path=args.store,
        rrf_k=args.rrf_k,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in (
        "question_count", "must_have_count", "changed_question_count",
        "baseline_mean_facet_lexical_coverage", "clause_rrf_mean_facet_lexical_coverage",
        "mean_lexical_coverage_delta", "positive_delta_facets", "negative_delta_facets",
    )}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

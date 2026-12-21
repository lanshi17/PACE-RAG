"""Build a gold-blind PACE context variant for transventricular questions.

The candidate pool is expanded with BM25 results from the deterministic,
question-shaped retrieval probe produced by ``plan_search_facets``. Selection
then fuses the whole question and probe rankings with RRF and runs the same
joint selector and token budget as the frozen comparison. Gold is read only
after selection to report post-hoc lexical/source metrics.
"""

from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[2]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import copy
import hashlib
import json
import re
import statistics
from pathlib import Path
from typing import Any, Mapping

from benchmark.pace_research.adaptive_fragmentation import fragment_rows
from benchmark.pace_research.evidence_budget import EVIDENCE_TOKEN_BUDGET, evidence_cost
from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from benchmark.pace_research.pace_offline import source_roles
from prenatal_rag.conditions import classify_text, parse_query_conditions
from prenatal_rag.evidence.joint_selection import JointCandidate, JointSelectionConfig, select_joint
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import Bm25Index, reciprocal_rank_fusion
from reme_pace_adapter.facets import plan_search_facets

REPO = Path(__file__).resolve().parents[2]
DEFAULT_COMPARISON = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v3.json"
DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_STORE = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store"
DEFAULT_OUT = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-transventricular-evidence-context-v1.json"
RRF_K = 60
SUPPLEMENTAL_ANCHOR_LIMIT = 12

_ATRIAL_TEN_MM = re.compile(r"\batri(?:al|um)\b[^.!?]{0,120}\b10\s*mm\b", re.IGNORECASE)


def _contains_atrial_threshold(text: str) -> bool:
    """Conservative lexical indicator; not a semantic or clinical assessment."""
    return bool(_ATRIAL_TEN_MM.search(" ".join(str(text).split())))


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _is_transventricular_question(question: str) -> bool:
    lowered = str(question).casefold()
    return "transventricular" in lowered and any(
        marker in lowered for marker in ("structure", "structures", "assess", "evaluat")
    )


def _select_context(
    question: str,
    base_fragments: list[dict[str, Any]],
    supplemental_fragments: list[dict[str, Any]],
    *,
    required_roles: frozenset[EvidenceRole],
    probe_head_bonus: float = 0.0,
) -> tuple[list[dict[str, Any]], int]:
    """RRF-rank baseline and probe candidates, then apply the frozen selector."""
    pool = copy.deepcopy(base_fragments)
    seen = {str(item["fragment_id"]) for item in pool}
    for fragment in supplemental_fragments:
        fragment_id = str(fragment["fragment_id"])
        if fragment_id not in seen:
            seen.add(fragment_id)
            pool.append(copy.deepcopy(fragment))
    if not pool:
        return [], 0

    index = Bm25Index.build(
        (position, str(item["source_id"]), str(item["text"]))
        for position, item in enumerate(pool)
    )
    search_queries = plan_search_facets(question)
    rankings = [
        [int(hit.chunk_id) for hit in index.search(query, k=len(pool))]
        for query in search_queries
    ]
    if not 0 <= probe_head_bonus <= 1:
        raise ValueError("probe_head_bonus must be between 0 and 1")
    probe_heads = {ranking[0] for ranking in rankings[1:] if ranking}
    scores = reciprocal_rank_fusion(rankings, k=RRF_K)
    score_by_index = {int(index): 1.0 / (RRF_K + rank) for rank, index in enumerate(scores, 1)}
    ordered_indices = sorted(
        range(len(pool)),
        key=lambda position: (-score_by_index.get(position, 0.0), position),
    )
    total = max(len(ordered_indices), 1)
    conditions = parse_query_conditions(question)
    candidates = [
        JointCandidate(
            id=str(pool[position]["fragment_id"]),
            text=str(pool[position]["text"]),
            source_id=str(pool[position]["source_id"]),
            retrieval_rank=rank,
            relevance=(total - rank + 1) / total + (probe_head_bonus if position in probe_heads else 0.0),
            roles=source_roles(str(pool[position]["source_id"])),
            verdict=classify_text(str(pool[position]["text"]), conditions),
            anchor_valid=True,
        )
        for rank, position in enumerate(ordered_indices, 1)
    ]
    config = JointSelectionConfig(
        k=16,
        token_budget=EVIDENCE_TOKEN_BUDGET,
        required_roles=required_roles,
        comparison_intent=False,
        source_diversity_weight=0.4,
        source_penalty=0.5,
        stop_on_nonpositive=False,
    )
    result = select_joint(
        candidates,
        k=16,
        token_budget=EVIDENCE_TOKEN_BUDGET,
        required_roles=required_roles,
        comparison_intent=False,
        config=config,
    )
    selected = [
        {
            "fragment_id": str(item.candidate.id),
            "anchor_id": int(str(item.candidate.id).split(":", 1)[0]),
            "source_id": str(item.candidate.source_id),
            "text": str(item.candidate.text),
        }
        for item in result.selected
    ]
    used_tokens = sum(evidence_cost(item["text"], item["source_id"]) for item in selected)
    if used_tokens > EVIDENCE_TOKEN_BUDGET:
        raise ValueError(f"selected transventricular context exceeds token budget: {used_tokens}")
    return selected, used_tokens


def _posthoc_gold_metrics(record: Mapping[str, Any], gold: Mapping[str, Any]) -> dict[str, Any]:
    """Evaluate a completed selection; never feeds back into candidate selection."""
    selected = list(record["pace_selector"]["selected_fragments"])
    selected_sources = {str(item["source_id"]) for item in selected}
    gold_sources = {
        str(item.get("guide") or item.get("source_id") or "")
        for item in gold.get("gold_sources", [])
        if isinstance(item, Mapping)
    }
    gold_sources.discard("")
    overlaps = [
        float(lexical_coverage(str(claim), selected)["matched_term_ratio"])
        for claim in gold.get("must_have_statements", [])
    ]
    return {
        "gold_source_ids": sorted(gold_sources),
        "gold_matched_source_ids": sorted(gold_sources & selected_sources),
        "gold_any": bool(gold_sources & selected_sources),
        "gold_recall": len(gold_sources & selected_sources) / len(gold_sources) if gold_sources else None,
        "claim_lexical_overlap": overlaps,
        "claims_overlap_ge_0_4": sum(value >= 0.4 for value in overlaps),
        "n_claims": len(overlaps),
        "n_selected": len(selected),
        "used_tokens": int(record["pace_selector"]["selector_tokens"]),
        "within_budget": int(record["pace_selector"]["selector_tokens"]) <= EVIDENCE_TOKEN_BUDGET,
        "skipped_for_budget": [],
        "selected_anchor_ids": [int(item["anchor_id"]) for item in selected],
    }


def build_variant(
    *,
    comparison_path: Path = DEFAULT_COMPARISON,
    dataset_path: Path = DEFAULT_DATASET,
    store_path: Path = DEFAULT_STORE,
    out_path: Path | None = DEFAULT_OUT,
    probe_head_bonus: float = 0.0,
) -> dict[str, Any]:
    comparison_path = Path(comparison_path)
    dataset_path = Path(dataset_path)
    store_path = Path(store_path)
    base = json.loads(comparison_path.read_text(encoding="utf-8"))
    dataset_rows = json.loads(dataset_path.read_text(encoding="utf-8"))
    if base.get("materials", {}).get("dataset_sha256") != _sha256(dataset_path):
        raise ValueError("dataset hash differs from base comparison")
    store_db = store_path / "evidence.sqlite3"
    expected_store_sha = base.get("materials", {}).get("pace_store_sha256")
    if not expected_store_sha or _sha256(store_db) != expected_store_sha:
        raise ValueError("evidence store differs from base comparison")
    dataset = {str(row["question_id"]): row for row in dataset_rows}
    store = EvidenceStore(store_path, read_only=True)
    try:
        chunks = {int(chunk.anchor_id): chunk for chunk in store.iter_chunks()}
        bm25 = Bm25Index.from_store(store)
        output = copy.deepcopy(base)
        changed: list[dict[str, Any]] = []
        selection_audit: dict[str, dict[str, Any]] = {}
        for record in output["records"]:
            qid = str(record["question_id"])
            question = str(dataset[qid]["question"])
            if not _is_transventricular_question(question):
                continue
            probes = plan_search_facets(question)[1:]
            if not probes:
                continue
            # Selection consumes only question text, the baseline selected
            # fragments, and probe-ranked source fragments. It never reads gold.
            retrieved: dict[int, int] = {}
            for probe in probes:
                for hit in bm25.search(probe, k=SUPPLEMENTAL_ANCHOR_LIMIT):
                    retrieved.setdefault(int(hit.chunk_id), int(hit.rank))
            new_anchor_rows = []
            selected_ids = {
                int(item["anchor_id"]) for item in record["pace_selector"]["selected_fragments"]
            }
            for anchor_id, rank in retrieved.items():
                if anchor_id in selected_ids or anchor_id not in chunks:
                    continue
                chunk = chunks[anchor_id]
                new_anchor_rows.append(
                    {
                        "anchor_id": anchor_id,
                        "source_id": str(chunk.source_id),
                        "retrieval_rank": rank,
                        "text": str(chunk.text),
                    }
                )
            supplemental = fragment_rows(
                new_anchor_rows,
                max_tokens=int(output.get("selector", {}).get("fragment_max_tokens", 900)),
            )
            before = list(record["pace_selector"]["selected_fragments"])
            selected, used_tokens = _select_context(
                question,
                before,
                supplemental,
                required_roles=frozenset(
                    EvidenceRole(str(role)) for role in record["pace_selector"]["required_roles"]
                ),
                probe_head_bonus=probe_head_bonus,
            )
            record["pace_selector"]["selected_fragments"] = selected
            record["pace_selector"]["n_selected"] = len(selected)
            record["pace_selector"]["selector_tokens"] = used_tokens
            record["pace_selector"]["specialized_retrieval"] = {
                "strategy": "bm25_question_probe_rrf_then_frozen_joint_selector",
                "probes": list(probes),
                "retrieved_anchor_ids": sorted(retrieved),
                "added_anchor_ids": [int(row["anchor_id"]) for row in new_anchor_rows],
                "added_candidate_fragment_count": len(supplemental),
                "rrf_k": RRF_K,
                "probe_head_bonus": probe_head_bonus,
                "external_requests": 0,
            }
            record["systems"]["PACE_fragmented_expanded_BM25"]["n_selected"] = len(selected)
            record["systems"]["PACE_fragmented_expanded_BM25"]["used_tokens"] = used_tokens
            record["systems"]["PACE_fragmented_expanded_BM25"]["within_budget"] = used_tokens <= EVIDENCE_TOKEN_BUDGET
            record["systems"]["PACE_fragmented_expanded_BM25"]["selected_anchor_ids"] = [
                int(item["anchor_id"]) for item in selected
            ]
            selection_audit[qid] = {
                "probe_count": len(probes),
                "supplemental_anchor_ids": sorted(retrieved),
                "added_anchor_ids": [int(row["anchor_id"]) for row in new_anchor_rows],
                "selected_anchor_ids": [int(item["anchor_id"]) for item in selected],
                "selected_fragment_ids": [str(item["fragment_id"]) for item in selected],
                "selected_contains_atrial_threshold": any(
                    _contains_atrial_threshold(str(item["text"]))
                    for item in selected
                ),
                "atrial_threshold_indicator_basis": "same-sentence atrial and 10 mm lexical match; not semantic support",
                "selector_tokens": used_tokens,
                "within_budget": used_tokens <= EVIDENCE_TOKEN_BUDGET,
            }
            changed.append({"question_id": qid, "before": before})
    finally:
        store.close()

    # Gold is read only after every selection has been completed and frozen.
    for item in changed:
        record = next(row for row in output["records"] if str(row["question_id"]) == item["question_id"])
        record["systems"]["PACE_fragmented_expanded_BM25"] = {
            **record["systems"]["PACE_fragmented_expanded_BM25"],
            **_posthoc_gold_metrics(record, dataset[item["question_id"]]),
        }
    metric_rows = [record["systems"]["PACE_fragmented_expanded_BM25"] for record in output["records"]]
    all_claim_overlap = [value for row in metric_rows for value in row.get("claim_lexical_overlap", [])]
    output.setdefault("summary", {})["PACE_fragmented_expanded_BM25"] = {
        "n_questions": len(metric_rows),
        "gold_any": sum(bool(row.get("gold_any")) for row in metric_rows),
        "mean_gold_recall": round(statistics.mean(float(row.get("gold_recall") or 0.0) for row in metric_rows), 4),
        "mean_tokens": round(statistics.mean(int(row.get("used_tokens") or 0) for row in metric_rows), 2),
        "mean_selected": round(statistics.mean(int(row.get("n_selected") or 0) for row in metric_rows), 2),
        "all_within_budget": all(bool(row.get("within_budget")) for row in metric_rows),
        "claims_overlap_ge_0_4": sum(int(row.get("claims_overlap_ge_0_4") or 0) for row in metric_rows),
        "n_claims": sum(int(row.get("n_claims") or 0) for row in metric_rows),
        "mean_claim_lexical_overlap": round(statistics.mean(all_claim_overlap), 4) if all_claim_overlap else None,
        "summary_basis": "gold read post-hoc only after all candidate selections completed",
    }
    output["experiment"] = "pace-transventricular-evidence-context-rrf-v1"
    output["external_requests"] = 0
    output["derived_from"] = {
        "comparison_path": str(comparison_path.resolve()),
        "comparison_sha256": _sha256(comparison_path),
        "dataset_sha256": _sha256(dataset_path),
        "evidence_store_sha256": _sha256(store_db),
    }
    output["selection_gold_isolation"] = (
        "Candidate retrieval and selection used only question text, the baseline PACE context, "
        "source text and deterministic BM25 probe rankings; gold was read after selection for metrics."
    )
    output["specialized_selection_audit"] = selection_audit
    if out_path is not None:
        out_path = Path(out_path)
        if out_path.exists():
            raise FileExistsError(f"refusing to overwrite specialized context variant: {out_path}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", type=Path, default=DEFAULT_COMPARISON)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    output = build_variant(
        comparison_path=args.comparison,
        dataset_path=args.dataset,
        store_path=args.store,
        out_path=args.out,
    )
    print(json.dumps({
        "path": str(args.out),
        "experiment": output["experiment"],
        "summary": output["summary"]["PACE_fragmented_expanded_BM25"],
        "specialized_selection_audit": output["specialized_selection_audit"],
        "external_requests": output["external_requests"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

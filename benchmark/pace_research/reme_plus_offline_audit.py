"""Zero-request audit of ReMe+ selection on the frozen ReMe result pool."""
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

from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from reme_pace_adapter.facets import RemePlusConfig, fragments_from_reme_hits, select_reme_plus
from prenatal_rag.evidence.selection import EvidenceRole

REPO = Path(__file__).resolve().parents[2]
DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
REME_RESULTS = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/reme-results.json"
ANCHORS = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/anchors.json"
COMPARISON = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v3.json"
DEFAULT_OUT = REPO / "tmp/reme-plus-offline-audit-20261116.json"


def audit() -> dict:
    dataset = {row["question_id"]: row for row in json.loads(DATASET.read_text(encoding="utf-8"))}
    reme = json.loads(REME_RESULTS.read_text(encoding="utf-8"))
    comparison = json.loads(COMPARISON.read_text(encoding="utf-8"))
    comparison_rows = {str(row["question_id"]): row for row in comparison["records"]}
    manifest = {row["anchor_id"]: row for row in json.loads(ANCHORS.read_text(encoding="utf-8"))}
    baseline_scores: list[float] = []
    plus_scores: list[float] = []
    baseline_source_recalls: list[float] = []
    plus_source_recalls: list[float] = []
    changed = 0
    rows = []
    config = RemePlusConfig(
        k=16,
        candidate_pool_limit=32,
        max_fragments_per_source=4,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
    )
    for row in reme["rows"]:
        qid = str(row["question_id"])
        question = dataset[qid]
        fragments = fragments_from_reme_hits(row["results"], manifest)
        selected_anchor_ids = {
            int(anchor_id)
            for anchor_id in comparison_rows[qid]["systems"]["ReMe_expanded_ordered_pack"]["selected_anchor_ids"]
        }
        baseline = [
            fragment
            for fragment in fragments
            if int(fragment.metadata.get("anchor_id", -1)) in selected_anchor_ids
        ]
        protected_ids = frozenset(
            fragment.id
            for fragment in fragments
            if int(fragment.metadata.get("anchor_id", -1)) in selected_anchor_ids
        )
        plus = select_reme_plus(question["question"], fragments, config=config, protected_ids=protected_ids).selected
        plus_ids = [item.id for item in plus]
        if plus_ids != [item.id for item in baseline]:
            changed += 1
        claims = [str(item) for item in question.get("must_have_statements", [])]
        base_cov = [lexical_coverage(claim, [{"text": item.text} for item in baseline])["matched_term_ratio"] for claim in claims]
        plus_cov = [lexical_coverage(claim, [{"text": item.text} for item in plus])["matched_term_ratio"] for claim in claims]
        gold = {str(item["guide"]) for item in question.get("gold_sources", []) if isinstance(item, dict) and item.get("guide")}
        base_sources = {item.source_id for item in baseline}
        plus_sources = {item.source_id for item in plus}
        base_recall = len(gold & base_sources) / len(gold) if gold else None
        plus_recall = len(gold & plus_sources) / len(gold) if gold else None
        baseline_scores.extend(base_cov); plus_scores.extend(plus_cov)
        if base_recall is not None: baseline_source_recalls.append(base_recall); plus_source_recalls.append(plus_recall)
        rows.append({"question_id": qid, "baseline_mean_coverage": statistics.mean(base_cov) if base_cov else None, "reme_plus_mean_coverage": statistics.mean(plus_cov) if plus_cov else None, "baseline_source_recall": base_recall, "reme_plus_source_recall": plus_recall, "changed": plus_ids != [item.id for item in baseline]})
    return {
        "artifact": "reme-plus-frozen-reme-pool-audit",
        "status": "completed_offline_selector_signal_only",
        "external_requests": 0,
        "question_count": len(rows),
        "changed_question_count": changed,
        "baseline_mean_facet_lexical_coverage": statistics.mean(baseline_scores),
        "reme_plus_mean_facet_lexical_coverage": statistics.mean(plus_scores),
        "mean_coverage_delta": statistics.mean(plus_scores) - statistics.mean(baseline_scores),
        "baseline_mean_source_recall": statistics.mean(baseline_source_recalls),
        "reme_plus_mean_source_recall": statistics.mean(plus_source_recalls),
        "limitations": ["Gold is read only after selection for this audit.", "Lexical coverage/source recall are not entailment or answer quality.", "No model/provider requests were made."],
        "rows": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(); parser.add_argument("--out", type=Path, default=DEFAULT_OUT); args = parser.parse_args()
    if args.out.exists(): raise SystemExit(f"output exists; refusing to overwrite: {args.out}")
    result = audit(); args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("question_count", "changed_question_count", "baseline_mean_facet_lexical_coverage", "reme_plus_mean_facet_lexical_coverage", "mean_coverage_delta", "baseline_mean_source_recall", "reme_plus_mean_source_recall")}, ensure_ascii=False))

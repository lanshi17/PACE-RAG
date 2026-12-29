"""Offline post-hoc ablation: replace one non-reserved candidate with a whole-query candidate."""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import random
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))
from benchmark.pace_research.facet_endpoint_reserve_factorial import EVIDENCE_STORE  # noqa: E402
from benchmark.pace_research.incomplete_view_retrieval_experiment import (  # noqa: E402
    DEFAULT_DATASET,
    DEFAULT_METADATA,
    _score_arm,
)
from benchmark.pace_research.selector_reserve_ablation import (  # noqa: E402
    _channel_rankings,
    _reserve_candidate_ids,
    _select_candidates,
)
from prenatal_rag.evidence.metadata import load_metadata  # noqa: E402
from prenatal_rag.service import DEFAULT_CANDIDATE_LIMIT  # noqa: E402
from prenatal_rag.evidence_store import EvidenceStore  # noqa: E402

SOURCE = REPO / "docs/archive/2026-12-01/pace-incomplete-view-retrieval-replay-v5-metadata.json"
FACTORIAL = REPO / "docs/archive/2026-12-01/pace-facet-endpoint-reserve-factorial-metadata-aware-v2.json"
METADATA_NAMES = ("schema.json", "anchor-metadata.jsonl", "relations.jsonl", "comparison-config.json")


def _input_hashes() -> dict[str, str]:
    files = {
        "source": SOURCE,
        "factorial": FACTORIAL,
        "dataset": DEFAULT_DATASET,
        "store": EVIDENCE_STORE / "evidence.sqlite3",
        "experiment": Path(__file__),
        "selector": REPO / "eval/src/benchmark/pace_research/selector_reserve_ablation.py",
        "candidate_builder": REPO / "src/prenatal_rag/service/candidates.py",
        "joint_selection": REPO / "src/prenatal_rag/evidence/joint_selection.py",
        "scoring": REPO / "eval/src/benchmark/pace_research/incomplete_view_retrieval_experiment.py",
        "lexical_scoring": REPO / "eval/src/benchmark/pace_research/gold_facet_evidence_coverage.py",
        "rrf": REPO / "src/prenatal_rag/retrieval/rrf.py",
        **{f"metadata:{name}": DEFAULT_METADATA / name for name in METADATA_NAMES},
    }
    return {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in files.items()}


def replace_one(baseline: list[int], reserves: set[int], whole_query: list[int]) -> tuple[list[int], int | None, int | None]:
    """Replace the last unselected, non-reserved item with the highest missing whole-query item."""
    missing = next((anchor for anchor in whole_query if anchor not in baseline), None)
    index = next((i for i in range(len(baseline) - 1, -1, -1) if baseline[i] not in reserves), None)
    result = list(baseline)
    if missing is None or index is None:
        return result, None, None
    removed = result[index]
    result[index] = missing
    return result, missing, removed


def run(output: Path | None = None) -> dict:
    if output is not None and output.exists():
        raise FileExistsError(f"refusing to overwrite {output}")
    input_hashes = _input_hashes()
    source = json.loads(SOURCE.read_text())
    factorial_report = json.loads(FACTORIAL.read_text())
    if factorial_report["replay_artifact_sha256"] != hashlib.sha256(SOURCE.read_bytes()).hexdigest():
        raise ValueError("factorial baseline is not bound to the replay")
    if source["dataset_sha256"] != hashlib.sha256(DEFAULT_DATASET.read_bytes()).hexdigest():
        raise ValueError("dataset differs from frozen replay")
    if any(report.get("evidence_store_sha256") != input_hashes["store"] for report in (source, factorial_report)):
        raise ValueError("evidence store differs from frozen replay or baseline")
    if source.get("status") != "completed_no_requests" or len(source.get("rows", [])) != 50:
        raise ValueError("expected the completed 50-question replay")
    factorial = {str(row["question_id"]): row for row in factorial_report["rows"]}
    frozen = []
    with EvidenceStore(EVIDENCE_STORE, read_only=True) as store:
        metadata = load_metadata(DEFAULT_METADATA, store=store)
        if metadata.version != factorial_report["metadata_version"]:
            raise ValueError("metadata version differs from baseline")
        for name in METADATA_NAMES:
            key = f"metadata_{name.replace('.', '_')}_sha256"
            if hashlib.sha256((DEFAULT_METADATA / name).read_bytes()).hexdigest() != factorial_report[key]:
                raise ValueError(f"metadata hash mismatch: {name}")
        chunks = {int(c.anchor_id): {"source_id": str(c.source_id), "text": str(c.text)} for c in store.iter_chunks()}
        for row in source["rows"]:
            trace = row["planned_facets"]["trace"]
            baseline = next(step["candidate_ids"] for step in trace if step.get("stage") == "query_rrf")
            rankings = _channel_rankings(trace)
            reconstructed, reserves = (
                _reserve_candidate_ids(rankings, DEFAULT_CANDIDATE_LIMIT)
                if len(rankings) > 1 else (list(rankings[0]), [])
            )
            if reconstructed != baseline:
                raise ValueError(f"candidate reconstruction mismatch: {row['question_id']}")
            whole_query = next(step["fused_candidate_ids"] for step in trace if step.get("stage") == "query_recall")
            baseline_selection = _select_candidates(baseline, set(reserves), store, metadata=metadata)
            protected = set(reserves) | set(baseline_selection["anchor_ids"])
            replacement, added, removed = replace_one(baseline, protected, whole_query)
            if len(replacement) != len(baseline) or not protected.issubset(replacement):
                raise ValueError("candidate pool or protected candidate invariant violated")
            selection = _select_candidates(replacement, set(reserves), store, metadata=metadata)
            known = factorial[str(row["question_id"])]["arms"]["baseline"]
            if baseline_selection["anchor_ids"] != known["anchor_ids"]:
                raise ValueError(f"baseline selection mismatch: {row['question_id']}")
            frozen.append((row, baseline, replacement, baseline_selection, selection, known, added, removed))
    gold = {str(row["question_id"]): row for row in json.loads(DEFAULT_DATASET.read_text())}
    rows = []
    for row, baseline, replacement, baseline_selection, selection, known, added, removed in frozen:
            score = _score_arm(selection, gold_record=gold[str(row["question_id"])], chunks_by_anchor=chunks)
            base_score = _score_arm(baseline_selection, gold_record=gold[str(row["question_id"])], chunks_by_anchor=chunks)
            if any(base_score[key] != known["metrics"][key] for key in ("macro_claim_overlap", "gold_source_recall", "selected_tokens")):
                raise ValueError(f"baseline metrics mismatch: {row['question_id']}")
            rows.append({
                "question_id": row["question_id"],
                "baseline_candidate_count": len(baseline),
                "replacement_candidate_count": len(replacement),
                "added_id": added,
                "removed_id": removed,
                "baseline_anchor_ids": known["anchor_ids"],
                "replacement_anchor_ids": score["anchor_ids"],
                "selected_set_changed": set(known["anchor_ids"]) != set(score["anchor_ids"]),
                "baseline_metrics": known["metrics"],
                "replacement_metrics": {key: score[key] for key in ("macro_claim_overlap", "gold_source_recall", "selected_tokens")},
            })
    replacement_tokens = [row["replacement_metrics"]["selected_tokens"] for row in rows]
    baseline_tokens = [row["baseline_metrics"]["selected_tokens"] for row in rows]

    def bootstrap(values: list[float], seed: int = 20261202) -> list[float]:
        rng = random.Random(seed)
        means = sorted(statistics.fmean(values[rng.randrange(len(values))] for _ in values) for _ in range(10000))
        return [round(means[250], 6), round(means[9750], 6)]

    overlap_deltas = [row["replacement_metrics"]["macro_claim_overlap"] - row["baseline_metrics"]["macro_claim_overlap"] for row in rows]
    recall_deltas = [row["replacement_metrics"]["gold_source_recall"] - row["baseline_metrics"]["gold_source_recall"] for row in rows]
    token_deltas = [row["replacement_metrics"]["selected_tokens"] - row["baseline_metrics"]["selected_tokens"] for row in rows]
    if _input_hashes() != input_hashes:
        raise ValueError("experiment inputs changed during replay")
    payload = {
        "artifact": "pace-facet-whole-query-protected-replacement-ablation",
        "status": "completed_posthoc_no_requests",
        "external_requests": 0,
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "factorial_sha256": hashlib.sha256(FACTORIAL.read_bytes()).hexdigest(),
        "experiment_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "input_sha256": input_hashes,
        "dataset_sha256": hashlib.sha256(DEFAULT_DATASET.read_bytes()).hexdigest(),
        "question_count": len(rows),
        "design": "Replace at most one last baseline candidate that is neither reserved nor selected by the baseline selector with the highest-ranked missing candidate from the first whole-query fused pool; preserve pool size, reserves, metadata and selector budget. Freeze both arms before gold scoring; no retrieval rerun or model call.",
        "summary": {
            "replacement_selected_set_changes": sum(row["selected_set_changed"] for row in rows),
            "mean_replacement_candidate_count": statistics.fmean(row["replacement_candidate_count"] for row in rows),
            "mean_baseline_candidate_count": statistics.fmean(row["baseline_candidate_count"] for row in rows),
            "mean_replacement_selected_tokens": statistics.fmean(replacement_tokens),
            "mean_baseline_selected_tokens": statistics.fmean(baseline_tokens),
            "macro_claim_overlap_delta": statistics.fmean(row["replacement_metrics"]["macro_claim_overlap"] - row["baseline_metrics"]["macro_claim_overlap"] for row in rows),
            "gold_source_recall_delta": statistics.fmean(row["replacement_metrics"]["gold_source_recall"] - row["baseline_metrics"]["gold_source_recall"] for row in rows),
            "selected_tokens_delta": statistics.fmean(token_deltas),
            "wins_ties_losses": {name: [sum(v > 0 for v in values), sum(v == 0 for v in values), sum(v < 0 for v in values)] for name, values in (("source_recall", recall_deltas), ("claim_overlap", overlap_deltas), ("tokens", token_deltas))},
            "paired_bootstrap_95_ci": {
                "macro_claim_overlap": bootstrap(overlap_deltas),
                "gold_source_recall": bootstrap(recall_deltas),
                "selected_tokens": bootstrap(token_deltas),
            },
        },
        "rows": rows,
        "limitations": [
            "Post-hoc development replay; not a holdout or production policy.",
            "Metrics are lexical/source proxies; no answer generation, Judge or expert review.",
            "Post-hoc policy selected after inspecting development-set failures and a previous ablation; no independent confirmation.",
        ],
    }
    if output is not None:
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.out)["summary"]))

"""Offline selector-profile ablation. Gold fields are read only after selection.

The lexical overlap metric is a review cue, not a semantic support judgment.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from benchmark.datasets import dataset_path  # noqa: E402

from benchmark.pace_research.pace_eval import DEFAULT_SNAPSHOT, build_candidates  # noqa: E402
from benchmark.pace_research.pace_offline import required_roles_for  # noqa: E402
from benchmark.pace_research.pool_cache import load_pool_inputs_cached  # noqa: E402
from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row  # noqa: E402
from prenatal_rag.evidence.joint_selection import JointSelectionConfig, select_joint  # noqa: E402

DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_V5_POOL = REPO / "tmp" / "pace-source-coordinate-v5c-20261113" / "pool.json"
DEFAULT_OUT = REPO / "tmp" / "pace-selector-experiment-v5-20261113-v1.json"
PROFILES = {
    "default": {"source_diversity_weight": 0.4, "source_penalty": 0.5},
    "mild_diversity_penalty": {"source_diversity_weight": 0.1, "source_penalty": 0.1},
    "no_diversity_penalty": {"source_diversity_weight": 0.0, "source_penalty": 0.0},
}
STOPWORDS = set(
    "a an and are as at be been being by can could did do does for from had has have "
    "how in into is it its may might must of on or should that the their them these "
    "this those to was were what when where which who why will with would".split()
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _claim_tokens(text: str) -> set[str]:
    return {
        token.casefold()
        for token in re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)?|\d+(?:\.\d+)?", text)
        if len(token) > 1 and token.casefold() not in STOPWORDS
    }


def _lexical_overlap(statement: str, evidence_texts: list[str]) -> float:
    tokens = _claim_tokens(statement)
    if not tokens:
        return 0.0
    return max(
        (len(tokens & _claim_tokens(text)) / len(tokens) for text in evidence_texts),
        default=0.0,
    )


def run(
    *,
    v5_pool_path: Path = DEFAULT_V5_POOL,
    v5_anchor_quality_policy: str = "allow",
    old_pool_path: Path = REPO / "eval/src/benchmark/results/pace_research/core/pace-core02-20261029-v1/pool-cache.json",
    dataset_path: Path = DEFAULT_DATASET,
    snapshot_path: Path = DEFAULT_SNAPSHOT,
) -> dict[str, Any]:
    if v5_anchor_quality_policy not in {"allow", "background_reference_only"}:
        raise ValueError(f"unknown v5 anchor quality policy: {v5_anchor_quality_policy!r}")
    old_inputs, old_cache_status = load_pool_inputs_cached(old_pool_path)
    v5_payload = json.loads(Path(v5_pool_path).read_text(encoding="utf-8"))
    pools = {
        "mfv-policy-20261113-v2": (old_inputs.anchor_text, old_inputs.vectors),
        "mfv-policy-20261113-v5": (
            {int(k): str(v) for k, v in v5_payload["anchor_text"].items()},
            {int(k): list(v) for k, v in v5_payload["vectors"].items()},
        ),
    }
    questions = {
        q["question_id"]: q
        for q in json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    }
    rows = [
        json.loads(line)
        for line in (Path(snapshot_path) / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    rows = {row["question_id"]: row for row in rows if row.get("vector", {}).get("ranking")}
    if len(rows) != 50:
        raise ValueError(f"expected 50 vector-backed questions, got {len(rows)}")

    records: list[dict[str, Any]] = []
    for question_id, retrieval_row in sorted(rows.items()):
        question = questions[question_id]
        # Selection is intentionally restricted to question text and type.
        selector_input = {
            "question": question.get("question", ""),
            "question_type": question.get("question_type", ""),
        }
        required_roles = required_roles_for(selector_input)
        fused, sources = fuse_row(retrieval_row)
        profile_results: dict[str, Any] = {}
        for pool_name, (anchor_text, vectors) in pools.items():
            candidates = build_candidates(
                selector_input,
                pool=eligible_pool(fused, vectors, sources),
                anchor_text=anchor_text,
                anchor_quality_policy=(
                    v5_anchor_quality_policy if pool_name == "mfv-policy-20261113-v5" else "allow"
                ),
            )
            for profile, weights in PROFILES.items():
                config = JointSelectionConfig(
                    k=16,
                    token_budget=8192,
                    required_roles=required_roles,
                    comparison_intent=False,
                    **weights,
                )
                selection = select_joint(
                    candidates,
                    k=16,
                    token_budget=8192,
                    required_roles=required_roles,
                    config=config,
                )
                selected_texts = [item.candidate.text for item in selection.selected]
                selected_sources = sorted({item.candidate.source_id for item in selection.selected})
                # Gold is accessed only after the selector has returned.
                gold_sources = {
                    str(item.get("guide"))
                    for item in question.get("gold_sources", [])
                    if item.get("guide")
                }
                statements = [str(item) for item in question.get("must_have_statements", [])]
                claim_overlap = [
                    _lexical_overlap(statement, selected_texts) for statement in statements
                ]
                matched = sorted(gold_sources & set(selected_sources))
                profile_results[f"{pool_name}|{profile}"] = {
                    "selected_anchors": [int(item.candidate.id) for item in selection.selected],
                    "selected_sources": selected_sources,
                    "gold_sources": sorted(gold_sources),
                    "gold_matched": matched,
                    "gold_any": bool(matched),
                    "gold_recall": len(matched) / len(gold_sources) if gold_sources else None,
                    "claim_lexical_overlap": claim_overlap,
                    "n_claims_overlap_ge_0_4": sum(score >= 0.4 for score in claim_overlap),
                    "n_claims": len(claim_overlap),
                    "tokens": int(selection.budget["used_tokens"]),
                    "n_selected": len(selection.selected),
                    "within_budget": bool(selection.budget["within_budget"]),
                }
        records.append(
            {
                "question_id": question_id,
                "question_type": question.get("question_type"),
                "n_must_have": len(question.get("must_have_statements", [])),
                "profiles": profile_results,
            }
        )

    summary: dict[str, Any] = {}
    for pool_name in pools:
        for profile in PROFILES:
            key = f"{pool_name}|{profile}"
            items = [record["profiles"][key] for record in records]
            source_eval = [item for item in items if item["gold_recall"] is not None]
            claim_scores = [
                score for item in items for score in item["claim_lexical_overlap"]
            ]
            summary[key] = {
                "n_questions": len(items),
                "n_with_gold_sources": len(source_eval),
                "gold_any": sum(item["gold_any"] for item in source_eval),
                "mean_gold_recall": round(
                    statistics.mean(item["gold_recall"] for item in source_eval), 4
                ),
                "mean_tokens": round(statistics.mean(item["tokens"] for item in items), 2),
                "mean_selected": round(
                    statistics.mean(item["n_selected"] for item in items), 2
                ),
                "all_within_budget": all(item["within_budget"] for item in items),
                "claims_overlap_ge_0_4": sum(score >= 0.4 for score in claim_scores),
                "n_claims": len(claim_scores),
                "mean_claim_lexical_overlap": round(statistics.mean(claim_scores), 4),
            }

    return {
        "experiment": "pace-selector-profile-ablation-20261113-v2",
        "selection_gold_isolation": "each profile selection uses question/question_type only; gold fields are read only after that profile selection returns",
        "dataset_sha256": _sha256(dataset_path),
        "snapshot_retrieval_sha256": _sha256(Path(snapshot_path) / "retrieval.jsonl"),
        "old_pool_path": str(old_pool_path),
        "old_pool_sha256": _sha256(old_pool_path),
        "old_pool_cache_status": old_cache_status,
        "v5_pool_path": str(v5_pool_path),
        "v5_pool_sha256": _sha256(v5_pool_path),
        "v5_pool_key": v5_payload.get("key"),
        "v5_anchor_quality_policy": v5_anchor_quality_policy,
        "implementation_sha256": {
            path.relative_to(REPO).as_posix(): _sha256(path)
            for path in (
                REPO / "eval/src/benchmark/pace_research/selector_ablation.py",
                REPO / "eval/src/benchmark/pace_research/pace_eval.py",
                REPO / "eval/src/benchmark/pace_research/pace_offline.py",
                REPO / "eval/src/benchmark/pace_research/pool_inputs.py",
                REPO / "eval/src/benchmark/pace_research/anchor_quality.py",
                REPO / "src/prenatal_rag/evidence/joint_selection.py",
            )
        },
        "selection": {"arm": "P", "k": 16, "token_budget": 8192},
        "profiles": PROFILES,
        "summary": summary,
        "records": records,
        "limitations": [
            "gold_any and gold_recall compare source IDs; they do not prove a selected anchor supports a claim.",
            "claim_lexical_overlap is a lexical proxy; it is not a semantic support judgment.",
            "all results are offline and make zero model/provider requests.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v5-pool", type=Path, default=DEFAULT_V5_POOL)
    parser.add_argument(
        "--v5-anchor-quality-policy",
        choices=("allow", "background_reference_only"),
        default="allow",
    )
    parser.add_argument(
        "--old-pool",
        type=Path,
        default=REPO / "eval/src/benchmark/results/pace_research/core/pace-core02-20261029-v1/pool-cache.json",
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"output exists; refusing to overwrite: {args.out}")
    result = run(
        v5_pool_path=args.v5_pool,
        v5_anchor_quality_policy=args.v5_anchor_quality_policy,
        old_pool_path=args.old_pool,
        dataset_path=args.dataset,
        snapshot_path=args.snapshot,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"output": str(args.out), "summary": result["summary"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

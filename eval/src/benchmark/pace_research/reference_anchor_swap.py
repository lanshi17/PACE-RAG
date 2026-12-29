"""Offline, hash-bound replacement of selected reference pages by non-reference anchors.

The selector runs normally first. A post-selection rule then replaces a
selected reference-only candidate with the highest-ranked eligible BM25
non-reference anchor from the same source, if it fits the shared token budget.
The operation uses no gold fields; gold is accessed only for post-selection
descriptive summaries.
"""

from __future__ import annotations

import argparse
import dataclasses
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

from benchmark.pace_research.anchor_quality import (  # noqa: E402
    REFERENCE_ONLY_POLICY_VERSION,
    is_reference_only_anchor,
)
from benchmark.pace_research.pace_eval import DEFAULT_DATASET, DEFAULT_SNAPSHOT, build_candidates  # noqa: E402
from benchmark.pace_research.pace_offline import required_roles_for  # noqa: E402
from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row  # noqa: E402
from prenatal_rag.evidence.joint_selection import (  # noqa: E402
    JointSelectionConfig,
    candidate_bucket,
    count_text_tokens,
    render_candidate_line,
    select_joint,
)

DEFAULT_POOL = REPO / "tmp/pace-source-coordinate-v5c-20261113/pool.json"
DEFAULT_OUT = REPO / "tmp/pace-reference-anchor-swap-v5c-20261113-v3.json"
TOKEN_BUDGET = 8192
K = 16
SOURCE_DIVERSITY_WEIGHT = 0.4
SOURCE_PENALTY = 0.5
STOPWORDS = set(
    "a an and are as at be been being by can could did do does for from had has have "
    "how in into is it its may might must of on or should that the their them these "
    "this those to was were what when where which who why will with would".split()
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _tokens(text: str) -> set[str]:
    return {
        token.casefold()
        for token in re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)?|\d+(?:\.\d+)?", text)
        if len(token) > 1 and token.casefold() not in STOPWORDS
    }


def _claim_overlap(statement: str, evidence: list[str]) -> float:
    claim = _tokens(statement)
    if not claim:
        return 0.0
    return max((len(claim & _tokens(text)) / len(claim) for text in evidence), default=0.0)


def _bm25_ranks(row: dict[str, Any]) -> dict[int, int]:
    ranking = row.get("bm25", {}).get("ranking", [])
    ranks = {int(anchor_id): index for index, anchor_id in enumerate(ranking, start=1)}
    ranks.update({
        int(item["anchor_id"]): int(item["rank"])
        for item in row.get("bm25", {}).get("scored", [])
        if item.get("anchor_id") is not None and item.get("rank") is not None
    })
    return ranks


def _selected_record(selection: Any) -> list[dict[str, Any]]:
    return [
        {
            "anchor_id": int(item.candidate.id),
            "source_id": item.candidate.source_id,
            "tokens": int(item.tokens),
            "bucket": item.bucket.value,
        }
        for item in selection.selected
    ]


def _swap_selected_references(
    selection: Any,
    *,
    candidates: list[Any],
    bm25_rank: dict[int, int],
    required_roles: frozenset[Any],
) -> tuple[list[Any], list[dict[str, Any]]]:
    selected = list(selection.selected)
    used_tokens = int(selection.budget["used_tokens"])
    changes: list[dict[str, Any]] = []

    # Use final rendered order. Require identical buckets so replacement does
    # not change the context ordering or invalidate other line token counts.
    for index, selected_item in enumerate(list(selected), start=1):
        old = selected_item.candidate
        if not is_reference_only_anchor(old.text):
            continue

        selected_ids = {item.candidate.id for item in selected}
        options = []
        for candidate in candidates:
            if candidate.id in selected_ids or candidate.source_id != old.source_id:
                continue
            if is_reference_only_anchor(candidate.text):
                continue
            bucket = candidate_bucket(candidate, required_roles=required_roles)
            if bucket is not selected_item.bucket:
                continue
            cost = count_text_tokens(render_candidate_line(candidate, index)) + 2
            new_total = used_tokens - int(selected_item.tokens) + cost
            if new_total > TOKEN_BUDGET:
                continue
            options.append(
                (
                    bm25_rank.get(int(candidate.id), 10**9),
                    -candidate.relevance,
                    candidate.retrieval_rank,
                    int(candidate.id),
                    candidate,
                    bucket,
                    cost,
                    new_total,
                )
            )
        if not options:
            continue

        rank, _, _, _, candidate, bucket, cost, new_total = min(options)
        new_item = dataclasses.replace(
            selected_item,
            candidate=candidate,
            bucket=bucket,
            render_line=render_candidate_line(candidate, index),
            tokens=cost,
        )
        selected[selected.index(selected_item)] = new_item
        changes.append(
            {
                "from_anchor_id": int(old.id),
                "to_anchor_id": int(candidate.id),
                "source_id": candidate.source_id,
                "bm25_rank": rank if rank < 10**9 else None,
                "from_tokens": int(selected_item.tokens),
                "to_tokens": cost,
            }
        )
        used_tokens = new_total

    return selected, changes


def run(
    *,
    pool_path: Path = DEFAULT_POOL,
    dataset_path: Path = DEFAULT_DATASET,
    snapshot_path: Path = DEFAULT_SNAPSHOT,
    source_diversity_weight: float = SOURCE_DIVERSITY_WEIGHT,
    source_penalty: float = SOURCE_PENALTY,
) -> dict[str, Any]:
    dataset = {
        item["question_id"]: item
        for item in json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    }
    retrieval_path = Path(snapshot_path) / "retrieval.jsonl"
    retrieval = {
        row["question_id"]: row
        for row in (
            json.loads(line)
            for line in retrieval_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        if row.get("vector", {}).get("ranking")
    }
    if len(retrieval) != 50:
        raise ValueError(f"expected 50 vector-backed questions, found {len(retrieval)}")

    pool_payload = json.loads(Path(pool_path).read_text(encoding="utf-8"))
    anchor_text = {int(key): str(value) for key, value in pool_payload["anchor_text"].items()}
    vectors = {int(key): value for key, value in pool_payload["vectors"].items()}
    pending: list[dict[str, Any]] = []

    for question_id, retrieval_row in sorted(retrieval.items()):
        question = dataset[question_id]
        selector_input = {
            "question": str(question.get("question", "")),
            "question_type": str(question.get("question_type", "")),
        }
        required_roles = required_roles_for(selector_input)
        fused, sources = fuse_row(retrieval_row)
        pool = eligible_pool(fused, vectors, sources)
        candidates = build_candidates(selector_input, pool=pool, anchor_text=anchor_text)
        config = JointSelectionConfig(
            k=K,
            token_budget=TOKEN_BUDGET,
            required_roles=required_roles,
            comparison_intent=False,
            source_diversity_weight=source_diversity_weight,
            source_penalty=source_penalty,
        )
        baseline = select_joint(
            candidates,
            k=K,
            token_budget=TOKEN_BUDGET,
            required_roles=required_roles,
            config=config,
        )
        swapped, changes = _swap_selected_references(
            baseline,
            candidates=candidates,
            bm25_rank=_bm25_ranks(retrieval_row),
            required_roles=required_roles,
        )
        pending.append(
            {
                "question_id": question_id,
                "baseline_selected": _selected_record(baseline),
                "swapped_selected": [
                    {
                        "anchor_id": int(item.candidate.id),
                        "source_id": item.candidate.source_id,
                        "tokens": int(item.tokens),
                        "bucket": item.bucket.value,
                    }
                    for item in swapped
                ],
                "replacement_changes": changes,
                "baseline_tokens": int(baseline.budget["used_tokens"]),
                "swapped_tokens": sum(int(item.tokens) for item in swapped),
                "within_budget": sum(int(item.tokens) for item in swapped) <= TOKEN_BUDGET,
                "question_type": question.get("question_type"),
                "_baseline_texts": [item.candidate.text for item in baseline.selected],
                "_swapped_texts": [item.candidate.text for item in swapped],
            }
        )

    # Post-selection evaluation starts here; no gold field has affected a swap.
    for record in pending:
        question = dataset[record["question_id"]]
        gold_sources = sorted(
            {
                str(item.get("guide"))
                for item in question.get("gold_sources", [])
                if isinstance(item, dict) and item.get("guide")
            }
        )
        statements = [str(x) for x in question.get("must_have_statements", [])]
        for variant, selected_key, texts_key in (
            ("baseline", "baseline_selected", "_baseline_texts"),
            ("reference_anchor_swap", "swapped_selected", "_swapped_texts"),
        ):
            selected_sources = {item["source_id"] for item in record[selected_key]}
            matched = sorted(set(gold_sources) & selected_sources)
            overlaps = [
                _claim_overlap(statement, record[texts_key]) for statement in statements
            ]
            record[variant] = {
                "gold_source_ids": gold_sources,
                "gold_matched_source_ids": matched,
                "gold_any": bool(matched),
                "gold_recall": len(matched) / len(gold_sources)
                if gold_sources
                else None,
                "claim_lexical_overlap": overlaps,
                "claims_overlap_ge_0_4": sum(value >= 0.4 for value in overlaps),
                "n_claims": len(overlaps),
            }
        for key in ("_baseline_texts", "_swapped_texts"):
            del record[key]

    summary: dict[str, Any] = {}
    for variant, token_key, selected_key in (
        ("baseline", "baseline_tokens", "baseline_selected"),
        ("reference_anchor_swap", "swapped_tokens", "swapped_selected"),
    ):
        rows = [record[variant] for record in pending]
        overlaps = [value for row in rows for value in row["claim_lexical_overlap"]]
        summary[variant] = {
            "n_questions": len(rows),
            "n_questions_with_replacements": sum(bool(x["replacement_changes"]) for x in pending)
            if variant == "reference_anchor_swap"
            else 0,
            "n_replacements": sum(len(x["replacement_changes"]) for x in pending)
            if variant == "reference_anchor_swap"
            else 0,
            "gold_any": sum(row["gold_any"] for row in rows),
            "mean_gold_recall": round(statistics.mean(row["gold_recall"] for row in rows if row["gold_recall"] is not None), 4),
            "mean_tokens": round(statistics.mean(record[token_key] for record in pending), 2),
            "mean_selected": round(statistics.mean(len(record[selected_key]) for record in pending), 2),
            "all_within_budget": all(record["within_budget"] for record in pending),
            "claims_overlap_ge_0_4": sum(value >= 0.4 for value in overlaps),
            "n_claims": len(overlaps),
            "mean_claim_lexical_overlap": round(statistics.mean(overlaps), 4),
        }

    return {
        "experiment": "pace-reference-anchor-swap-20261113-v3",
        "selection_gold_isolation": "all baseline selections and reference-anchor swaps complete before gold source IDs/statements are evaluated",
        "dataset_sha256": _sha256(dataset_path),
        "retrieval_sha256": _sha256(retrieval_path),
        "pool_sha256": _sha256(pool_path),
        "pool_key": pool_payload.get("key"),
        "reference_only_policy": REFERENCE_ONLY_POLICY_VERSION,
        "implementation_sha256": {
            path.relative_to(REPO).as_posix(): _sha256(path)
            for path in (
                Path(__file__),
                REPO / "eval/src/benchmark/pace_research/pace_eval.py",
                REPO / "eval/src/benchmark/pace_research/pace_offline.py",
                REPO / "eval/src/benchmark/pace_research/pool_inputs.py",
                REPO / "eval/src/benchmark/pace_research/anchor_quality.py",
                REPO / "src/prenatal_rag/evidence/joint_selection.py",
            )
        },
        "selection": {
            "arm": "P",
            "k": K,
            "token_budget": TOKEN_BUDGET,
            "source_diversity_weight": source_diversity_weight,
            "source_penalty": source_penalty,
        },
        "replacement_rule": "for each selected reference-only candidate, replace it with the eligible same-source non-reference candidate having the best frozen BM25 rank; ties use relevance, fused rank, then anchor ID; preserve bucket and budget",
        "summary": summary,
        "records": pending,
        "limitations": [
            "BM25 rank and reference-only classification are retrieval/text heuristics, not semantic support judgments",
            "the replacement postprocessor is an offline candidate and has not been enabled in production",
            "gold source-ID matches and lexical overlap are descriptive proxies only",
            "offline only; zero model/provider requests",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool", type=Path, default=DEFAULT_POOL)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--source-diversity-weight", type=float, default=SOURCE_DIVERSITY_WEIGHT)
    parser.add_argument("--source-penalty", type=float, default=SOURCE_PENALTY)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"output exists; refusing to overwrite: {args.out}")
    result = run(
        pool_path=args.pool,
        dataset_path=args.dataset,
        snapshot_path=args.snapshot,
        source_diversity_weight=args.source_diversity_weight,
        source_penalty=args.source_penalty,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.out), "summary": result["summary"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

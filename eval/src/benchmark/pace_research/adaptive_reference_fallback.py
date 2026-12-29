"""Offline adaptive fallback when the selected context contains a reference page.

For each question, all selection decisions depend only on question text/type,
retrieved candidates, and the frozen pool. Gold sources and must-have statements
are accessed after baseline and fallback selections have completed.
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

from benchmark.pace_research.anchor_quality import (  # noqa: E402
    REFERENCE_ONLY_POLICY_VERSION,
    is_reference_only_anchor,
)
from benchmark.pace_research.pace_eval import DEFAULT_DATASET, DEFAULT_SNAPSHOT, build_candidates  # noqa: E402
from benchmark.pace_research.pace_offline import required_roles_for  # noqa: E402
from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row  # noqa: E402
from prenatal_rag.evidence.joint_selection import JointSelectionConfig, select_joint  # noqa: E402

DEFAULT_POOL = REPO / "tmp/pace-source-coordinate-v5c-20261113/pool.json"
DEFAULT_OUT = REPO / "tmp/pace-adaptive-reference-fallback-v5c-20261113-v2.json"
VARIANTS = {
    "baseline": None,
    "adaptive_reference_background_default": (0.4, 0.5),
    "adaptive_reference_background_mild_diversity": (0.1, 0.1),
    "adaptive_reference_background_no_diversity": (0.0, 0.0),
}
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


def run(
    *,
    pool_path: Path = DEFAULT_POOL,
    dataset_path: Path = DEFAULT_DATASET,
    snapshot_path: Path = DEFAULT_SNAPSHOT,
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
    records: list[dict[str, Any]] = []

    for question_id, retrieval_row in sorted(retrieval.items()):
        question = dataset[question_id]
        selector_input = {
            "question": str(question.get("question", "")),
            "question_type": str(question.get("question_type", "")),
        }
        roles = required_roles_for(selector_input)
        fused, sources = fuse_row(retrieval_row)
        candidates_pool = eligible_pool(fused, vectors, sources)
        baseline_candidates = build_candidates(
            selector_input,
            pool=candidates_pool,
            anchor_text=anchor_text,
            anchor_quality_policy="allow",
        )
        baseline_config = JointSelectionConfig(
            k=16,
            token_budget=8192,
            required_roles=roles,
            comparison_intent=False,
            source_diversity_weight=0.4,
            source_penalty=0.5,
        )
        baseline = select_joint(
            baseline_candidates,
            k=16,
            token_budget=8192,
            required_roles=roles,
            config=baseline_config,
        )
        selected_reference = [
            int(item.candidate.id)
            for item in baseline.selected
            if is_reference_only_anchor(item.candidate.text)
        ]

        # Fallback trigger is the baseline selection metadata only. No gold is
        # read or used to decide whether to rerun, which candidates to rerun,
        # or which profile to apply.
        selections: dict[str, Any] = {"baseline": baseline}
        rerun_pool_sizes: dict[str, int] = {"baseline": 0}
        if selected_reference:
            for variant, weights in list(VARIANTS.items())[1:]:
                fallback_candidates = build_candidates(
                    selector_input,
                    pool=candidates_pool,
                    anchor_text=anchor_text,
                    anchor_quality_policy="background_reference_only",
                )
                config = JointSelectionConfig(
                    k=16,
                    token_budget=8192,
                    required_roles=roles,
                    comparison_intent=False,
                    source_diversity_weight=weights[0],
                    source_penalty=weights[1],
                )
                selections[variant] = select_joint(
                    fallback_candidates,
                    k=16,
                    token_budget=8192,
                    required_roles=roles,
                    config=config,
                )
                rerun_pool_sizes[variant] = len(fallback_candidates)
        else:
            # If the trigger is absent, the adaptive strategy returns the
            # baseline result exactly, without applying any fallback profile.
            for variant in list(VARIANTS)[1:]:
                selections[variant] = baseline
                rerun_pool_sizes[variant] = 0

        # Gold access begins only after all selection variants for this
        # question have completed.
        gold_sources = sorted(
            {
                str(item.get("guide"))
                for item in question.get("gold_sources", [])
                if isinstance(item, dict) and item.get("guide")
            }
        )
        statements = [str(item) for item in question.get("must_have_statements", [])]
        variants: dict[str, Any] = {}
        for name, selection in selections.items():
            selected = list(selection.selected)
            selected_sources = sorted({item.candidate.source_id for item in selected})
            selected_ids = [int(item.candidate.id) for item in selected]
            selected_texts = [item.candidate.text for item in selected]
            matched = sorted(set(gold_sources) & set(selected_sources))
            overlaps = [_claim_overlap(statement, selected_texts) for statement in statements]
            variants[name] = {
                "profile": VARIANTS[name],
                "fallback_triggered": bool(selected_reference),
                "selected_reference_only_baseline_anchors": selected_reference,
                "rerun_candidate_pool_size": rerun_pool_sizes[name],
                "selected_anchors": selected_ids,
                "selected_sources": selected_sources,
                "gold_source_ids": gold_sources,
                "gold_matched_source_ids": matched,
                "gold_any": bool(matched),
                "gold_recall": len(matched) / len(gold_sources) if gold_sources else None,
                "claim_lexical_overlap": overlaps,
                "claims_overlap_ge_0_4": sum(value >= 0.4 for value in overlaps),
                "n_claims": len(overlaps),
                "tokens": int(selection.budget["used_tokens"]),
                "within_budget": bool(selection.budget["within_budget"]),
            }
        records.append({"question_id": question_id, "variants": variants})

    summary: dict[str, Any] = {}
    for name in VARIANTS:
        rows = [record["variants"][name] for record in records]
        eligible = [row for row in rows if row["gold_recall"] is not None]
        overlaps = [value for row in rows for value in row["claim_lexical_overlap"]]
        summary[name] = {
            "n_questions": len(rows),
            "n_triggered": sum(row["fallback_triggered"] for row in rows),
            "gold_any": sum(row["gold_any"] for row in eligible),
            "mean_gold_recall": round(statistics.mean(row["gold_recall"] for row in eligible), 4),
            "mean_tokens": round(statistics.mean(row["tokens"] for row in rows), 2),
            "mean_selected": round(
                statistics.mean(len(row["selected_anchors"]) for row in rows), 2
            ),
            "all_within_budget": all(row["within_budget"] for row in rows),
            "claims_overlap_ge_0_4": sum(value >= 0.4 for value in overlaps),
            "n_claims": len(overlaps),
            "mean_claim_lexical_overlap": round(statistics.mean(overlaps), 4),
        }

    return {
        "experiment": "pace-adaptive-reference-fallback-20261113-v2",
        "selection_gold_isolation": "baseline selection triggers fallback only from selected reference-only metadata; all variant selections finish before gold fields are read",
        "dataset_sha256": _sha256(dataset_path),
        "retrieval_sha256": _sha256(retrieval_path),
        "pool_sha256": _sha256(pool_path),
        "pool_key": pool_payload.get("key"),
        "policy_version": REFERENCE_ONLY_POLICY_VERSION,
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
        "selection": {"arm": "P", "k": 16, "token_budget": 8192},
        "trigger": "baseline selected at least one candidate classified reference_only by pace-anchor-quality-20261113-v1",
        "variants": VARIANTS,
        "summary": summary,
        "records": records,
        "limitations": [
            "reference-only classification is a text heuristic and not expert section annotation",
            "gold source IDs and lexical overlap are post-selection proxies, not claim-support judgments",
            "this remains an offline development experiment with zero model/provider requests",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool", type=Path, default=DEFAULT_POOL)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"output exists; refusing to overwrite: {args.out}")
    result = run(pool_path=args.pool, dataset_path=args.dataset, snapshot_path=args.snapshot)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.out), "summary": result["summary"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

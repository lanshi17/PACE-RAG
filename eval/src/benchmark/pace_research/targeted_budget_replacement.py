"""Hash-bound, offline budget-replacement diagnostic for one PACE question.

Selection reads only question text/type, retrieved candidates, and the frozen
pool. Gold fields are opened only after every selector scenario has returned.
The output compares the default selector with generic reference-page and
source-diversity ablations; it does not label semantic support automatically.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmark.pace_research.anchor_quality import (  # noqa: E402
    REFERENCE_ONLY_POLICY_VERSION,
)
from benchmark.pace_research.pace_eval import (  # noqa: E402
    DEFAULT_DATASET,
    DEFAULT_SNAPSHOT,
    build_candidates,
)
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
DEFAULT_OUT = REPO / "tmp/pace-l2-031-budget-replacement-v5c-20261113-v1.json"
SCENARIOS = {
    "baseline_default": {"anchor_quality_policy": "allow", "source_diversity_weight": 0.4, "source_penalty": 0.5},
    "baseline_no_diversity": {"anchor_quality_policy": "allow", "source_diversity_weight": 0.0, "source_penalty": 0.0},
    "reference_background_default": {
        "anchor_quality_policy": "background_reference_only",
        "source_diversity_weight": 0.4,
        "source_penalty": 0.5,
    },
    "reference_background_no_diversity": {
        "anchor_quality_policy": "background_reference_only",
        "source_diversity_weight": 0.0,
        "source_penalty": 0.0,
    },
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(
    *,
    question_id: str,
    swap_out_anchor: int = 409,
    swap_in_anchor: int = 404,
    pool_path: Path = DEFAULT_POOL,
    dataset_path: Path = DEFAULT_DATASET,
    snapshot_path: Path = DEFAULT_SNAPSHOT,
) -> dict[str, Any]:
    dataset = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    question = next((row for row in dataset if row.get("question_id") == question_id), None)
    if question is None:
        raise ValueError(f"question not found: {question_id}")

    retrieval_path = Path(snapshot_path) / "retrieval.jsonl"
    retrieval = next(
        (
            json.loads(line)
            for line in retrieval_path.read_text(encoding="utf-8").splitlines()
            if line.strip() and json.loads(line).get("question_id") == question_id
        ),
        None,
    )
    if retrieval is None:
        raise ValueError(f"retrieval row not found: {question_id}")

    pool_payload = json.loads(Path(pool_path).read_text(encoding="utf-8"))
    anchor_text = {int(key): str(value) for key, value in pool_payload["anchor_text"].items()}
    vectors = {int(key): value for key, value in pool_payload["vectors"].items()}
    fused, sources = fuse_row(retrieval)
    candidates_pool = eligible_pool(fused, vectors, sources)
    selector_input = {
        "question": str(question.get("question", "")),
        "question_type": str(question.get("question_type", "")),
    }
    required_roles = required_roles_for(selector_input)

    # Complete all selections before opening any gold fields.
    scenarios: dict[str, dict[str, Any]] = {}
    for name, settings in SCENARIOS.items():
        candidates = build_candidates(
            selector_input,
            pool=candidates_pool,
            anchor_text=anchor_text,
            anchor_quality_policy=settings["anchor_quality_policy"],
        )
        config = JointSelectionConfig(
            k=16,
            token_budget=8192,
            required_roles=required_roles,
            comparison_intent=False,
            source_diversity_weight=settings["source_diversity_weight"],
            source_penalty=settings["source_penalty"],
        )
        selection = select_joint(
            candidates,
            k=16,
            token_budget=8192,
            required_roles=required_roles,
            config=config,
        )
        scenarios[name] = {
            "settings": settings,
            "selected": [
                {
                    "anchor_id": int(item.candidate.id),
                    "source_id": item.candidate.source_id,
                    "tokens": int(item.tokens),
                    "bucket": item.bucket.value,
                    "reference_only_heuristic": bool(item.candidate.metadata.get("reference_only")),
                }
                for item in selection.selected
            ],
            "used_tokens": int(selection.budget["used_tokens"]),
            "token_budget": int(selection.budget["token_budget"]),
            "within_budget": bool(selection.budget["within_budget"]),
            "contains_swap_in_anchor": any(item.candidate.id == str(swap_in_anchor) for item in selection.selected),
            "contains_swap_out_anchor": any(item.candidate.id == str(swap_out_anchor) for item in selection.selected),
        }

    # A controlled one-for-one counterfactual answers a concrete budget
    # question without letting gold fields influence selection. Both anchors
    # must already be in the retrieved candidate pool; keep all other baseline
    # choices fixed and replace only the requested candidate.
    baseline = scenarios["baseline_default"]
    if not baseline["contains_swap_out_anchor"]:
        raise ValueError(f"baseline does not select swap-out anchor {swap_out_anchor}")
    candidate_by_id = {
        candidate.id: candidate
        for candidate in build_candidates(
            selector_input,
            pool=candidates_pool,
            anchor_text=anchor_text,
            anchor_quality_policy="allow",
        )
    }
    if str(swap_in_anchor) not in candidate_by_id or str(swap_out_anchor) not in candidate_by_id:
        raise ValueError(f"expected retrieved anchors {swap_out_anchor} and {swap_in_anchor} for the controlled swap")
    removed = next(item for item in baseline["selected"] if item["anchor_id"] == swap_out_anchor)
    replacement = candidate_by_id[str(swap_in_anchor)]
    swap_position = next(
        index for index, item in enumerate(baseline["selected"], start=1)
        if item["anchor_id"] == swap_out_anchor
    )
    replacement_tokens = count_text_tokens(render_candidate_line(replacement, swap_position)) + 2
    swapped: list[dict[str, Any]] = []
    for item in baseline["selected"]:
        if item["anchor_id"] == swap_out_anchor:
            swapped.append(
                {
                    "anchor_id": swap_in_anchor,
                    "source_id": replacement.source_id,
                    "tokens": replacement_tokens,
                    "bucket": candidate_bucket(replacement, required_roles=required_roles).value,
                    "reference_only_heuristic": False,
                }
            )
        else:
            swapped.append(dict(item))
    swap_used = sum(int(item["tokens"]) for item in swapped)
    scenarios["manual_one_for_one_swap_no_refill"] = {
        "settings": {
            "intervention": f"replace selected anchor {swap_out_anchor} with retrieved anchor {swap_in_anchor} after baseline selection",
            "all_other_selected_anchors_held_fixed": True,
            "refill_remaining_budget": False,
            "uses_gold_for_selection": False,
        },
        "selected": swapped,
        "used_tokens": swap_used,
        "token_budget": 8192,
        "within_budget": swap_used <= 8192,
        "contains_swap_in_anchor": True,
        "contains_swap_out_anchor": False,
        "swap_out_anchor": swap_out_anchor,
        "swap_in_anchor": swap_in_anchor,
        "replaced_anchor_tokens": int(removed["tokens"]),
        "replacement_anchor_tokens": replacement_tokens,
        "released_tokens": int(removed["tokens"]) - replacement_tokens,
        "remaining_budget_headroom": 8192 - swap_used,
        "note": "counterfactual budget arithmetic, not a selector result or default policy",
    }

    # Gold is deliberately read after selection and is not fed back into ranking.
    gold_sources = sorted(
        {
            str(item.get("guide"))
            for item in question.get("gold_sources", [])
            if isinstance(item, dict) and item.get("guide")
        }
    )
    selected_source_eval = {}
    for name, result in scenarios.items():
        selected_sources = {item["source_id"] for item in result["selected"]}
        matched = sorted(set(gold_sources) & selected_sources)
        selected_source_eval[name] = {
            "gold_source_ids": gold_sources,
            "matched_source_ids": matched,
            "any_gold_source_matched": bool(matched),
            "warning": "source-ID match is not a claim-support judgment",
        }

    input_digest = hashlib.sha256(
        json.dumps(selector_input, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return {
        "experiment": "pace-targeted-budget-replacement-20261113-v1",
        "question_id": question_id,
        "selection_input_keys": ["question", "question_type"],
        "selection_input_sha256": input_digest,
        "selection_gold_isolation": "all selector scenarios and the one-for-one budget counterfactual completed before gold_sources were read",
        "materials": {
            "dataset_sha256": _sha256(dataset_path),
            "retrieval_sha256": _sha256(retrieval_path),
            "pool_sha256": _sha256(pool_path),
            "pool_key": pool_payload.get("key"),
            "pace_eval_sha256": _sha256(REPO / "eval/src/benchmark/pace_research/pace_eval.py"),
            "pace_offline_sha256": _sha256(REPO / "eval/src/benchmark/pace_research/pace_offline.py"),
            "pool_inputs_sha256": _sha256(REPO / "eval/src/benchmark/pace_research/pool_inputs.py"),
            "joint_selection_sha256": _sha256(REPO / "src/prenatal_rag/evidence/joint_selection.py"),
            "anchor_quality_sha256": _sha256(REPO / "eval/src/benchmark/pace_research/anchor_quality.py"),
            "experiment_script_sha256": _sha256(Path(__file__)),
        },
        "selector": {"arm": "P", "k": 16, "token_budget": 8192, "required_roles": sorted(role.value for role in required_roles)},
        "reference_only_policy": REFERENCE_ONLY_POLICY_VERSION,
        "reference_policy_note": "heuristic development label; not expert section annotation",
        "scenarios": scenarios,
        "post_selection_source_id_evaluation": selected_source_eval,
        "limitations": [
            "the reference-only rule is heuristic and has not been clinically validated",
            "source-ID matches do not establish that selected text supports each must-have claim",
            "this single-question diagnostic does not justify changing default selector weights",
            "offline only; zero model/provider requests",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--question-id", required=True)
    parser.add_argument("--swap-out-anchor", type=int, default=409)
    parser.add_argument("--swap-in-anchor", type=int, default=404)
    parser.add_argument("--pool", type=Path, default=DEFAULT_POOL)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"output exists; refusing to overwrite: {args.out}")
    result = run(
        question_id=args.question_id,
        swap_out_anchor=args.swap_out_anchor,
        swap_in_anchor=args.swap_in_anchor,
        pool_path=args.pool,
        dataset_path=args.dataset,
        snapshot_path=args.snapshot,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(args.out),
                "scenarios": {
                    name: {
                        "anchors": [item["anchor_id"] for item in data["selected"]],
                        "used_tokens": data["used_tokens"],
                        "within_budget": data["within_budget"],
                    }
                    for name, data in result["scenarios"].items()
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

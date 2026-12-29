"""Re-score frozen ReMe and PACE evidence sets on one corpus and token budget.

The ReMe search results and PACE selector output are already frozen. This
script validates their source text against the same 341-anchor manifest, packs
both in a common text-only renderer under the same tokenizer/budget, and then
computes post-selection source-ID and lexical-overlap diagnostics. It does not
run a model or make provider requests.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from benchmark.datasets import dataset_path  # noqa: E402

from benchmark.pace_research.evidence_budget import EVIDENCE_TOKEN_BUDGET, evidence_cost  # noqa: E402

DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_POOL = REPO / "tmp/pace-source-coordinate-v5c-20261113/pool.json"
DEFAULT_ANCHOR_MANIFEST = REPO / "tmp/pace-reme-retrieval-v1/anchors.json"
DEFAULT_REME_RESULTS = REPO / "tmp/pace-reme-retrieval-v1/reme-results.json"
DEFAULT_PACE_SELECTION = REPO / "tmp/pace-reference-anchor-swap-v5c-20261113-v4.json"
DEFAULT_PACE_MILD_SELECTION = REPO / "tmp/pace-reference-anchor-swap-v5c-20261113-v3.json"
DEFAULT_PACE_NO_DIVERSITY = REPO / "tmp/pace-selector-experiment-v5-20261113-v2.json"
DEFAULT_OUT = REPO / "tmp/pace-reme-common-budget-v5c-20261113-v7.json"
NO_DIVERSITY_PROFILE = "mfv-policy-20261113-v5|no_diversity_penalty"
ANCHOR_PATH_RE = re.compile(r"(?:^|/)anchors/(\d+)\.md$")
REME_HEADER_RE = re.compile(r"^# Evidence \d+\n(?:\n)?")
REME_PART_RE = re.compile(r"^\[Part \d+/\d+\]\s*")
NORMALIZED_WHITESPACE_RE = re.compile(r"\s+")
REME_TEXT_FIDELITY_MIN_RATIO = 0.98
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


def _claim_overlap(statement: str, texts: list[str]) -> float:
    claim = _tokens(statement)
    if not claim:
        return 0.0
    return max((len(claim & _tokens(text)) / len(claim) for text in texts), default=0.0)


def _normalize_text(text: str) -> str:
    return NORMALIZED_WHITESPACE_RE.sub(" ", str(text)).strip()


def _pack(contexts: list[dict[str, Any]]) -> dict[str, Any]:
    selected: list[dict[str, Any]] = []
    used = 0
    skipped: list[dict[str, Any]] = []
    for context in contexts:
        anchor_id = int(context["anchor_id"])
        source_id = str(context["source_id"])
        text = str(context["text"])
        cost = evidence_cost(text, source_id)
        if used + cost > EVIDENCE_TOKEN_BUDGET:
            skipped.append({"anchor_id": anchor_id, "tokens": cost, "reason": "budget_exceeded"})
            continue
        used += cost
        selected.append(
            {
                "anchor_id": anchor_id,
                "source_id": source_id,
                "text": text,
                "tokens": cost,
            }
        )
    return {
        "selected": selected,
        "skipped": skipped,
        "used_tokens": used,
        "within_budget": used <= EVIDENCE_TOKEN_BUDGET,
    }


def _source_eval(context: list[dict[str, Any]], gold_sources: list[str]) -> dict[str, Any]:
    selected_sources = {str(item["source_id"]) for item in context}
    matched = sorted(selected_sources & set(gold_sources))
    return {
        "selected_sources": sorted(selected_sources),
        "gold_source_ids": gold_sources,
        "gold_matched_source_ids": matched,
        "gold_any": bool(matched),
        "gold_recall": len(matched) / len(gold_sources) if gold_sources else None,
    }


def run(
    *,
    dataset_path: Path = DEFAULT_DATASET,
    pool_path: Path = DEFAULT_POOL,
    anchor_manifest_path: Path = DEFAULT_ANCHOR_MANIFEST,
    reme_results_path: Path = DEFAULT_REME_RESULTS,
    pace_selection_path: Path = DEFAULT_PACE_SELECTION,
    pace_mild_selection_path: Path = DEFAULT_PACE_MILD_SELECTION,
    pace_no_diversity_path: Path = DEFAULT_PACE_NO_DIVERSITY,
) -> dict[str, Any]:
    manifest_list = json.loads(Path(anchor_manifest_path).read_text(encoding="utf-8"))
    anchors = {int(item["anchor_id"]): item for item in manifest_list}
    if len(anchors) != 341:
        raise ValueError(f"expected 341 ReMe corpus anchors, found {len(anchors)}")

    pool_payload = json.loads(Path(pool_path).read_text(encoding="utf-8"))
    pool_sha256 = _sha256(pool_path)
    text_by_id = {int(key): str(value) for key, value in pool_payload["anchor_text"].items()}
    missing = sorted(set(anchors) - set(text_by_id))
    mismatched = []
    for anchor_id, row in anchors.items():
        digest = hashlib.sha256(text_by_id[anchor_id].encode("utf-8")).hexdigest()
        if digest != row["text_sha256"]:
            mismatched.append(anchor_id)
    if missing or mismatched:
        raise ValueError(f"common corpus text validation failed: missing={missing[:8]}, mismatched={mismatched[:8]}")
    corpus_sources = {str(item["source_id"]) for item in manifest_list}

    dataset = {
        item["question_id"]: item
        for item in json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    }
    reme_payload = json.loads(Path(reme_results_path).read_text(encoding="utf-8"))
    reme_rows = {row["question_id"]: row for row in reme_payload["rows"]}
    pace_payload = json.loads(Path(pace_selection_path).read_text(encoding="utf-8"))
    pace_rows = {row["question_id"]: row for row in pace_payload["records"]}
    pace_mild_payload = json.loads(Path(pace_mild_selection_path).read_text(encoding="utf-8"))
    pace_mild_rows = {row["question_id"]: row for row in pace_mild_payload["records"]}
    pace_no_diversity_payload = json.loads(Path(pace_no_diversity_path).read_text(encoding="utf-8"))
    pace_no_diversity_rows = {row["question_id"]: row for row in pace_no_diversity_payload["records"]}
    expected_dataset_sha = _sha256(dataset_path)
    expected_pool_key = pool_payload.get("key")
    for name, payload in (("PACE default", pace_payload), ("PACE mild", pace_mild_payload)):
        if payload.get("pool_sha256") != pool_sha256 or payload.get("pool_key") != expected_pool_key:
            raise ValueError(f"{name} selection uses a different pool")
        if payload.get("dataset_sha256") != expected_dataset_sha:
            raise ValueError(f"{name} selection uses a different dataset")
        if payload.get("implementation_sha256", {}).get(
            "eval/src/benchmark/pace_research/reference_anchor_swap.py"
        ) != _sha256(REPO / "eval/src/benchmark/pace_research/reference_anchor_swap.py"):
            raise ValueError(f"{name} reference-swap implementation hash is stale")
    if pace_no_diversity_payload.get("dataset_sha256") != expected_dataset_sha:
        raise ValueError("PACE no-diversity selection uses a different dataset")
    if pace_no_diversity_payload.get("v5_pool_sha256") != pool_sha256:
        raise ValueError("PACE no-diversity selection pool hash does not match common corpus pool")
    if pace_no_diversity_payload.get("v5_pool_key") != expected_pool_key:
        raise ValueError("PACE no-diversity selection pool key does not match common corpus pool")
    if pace_no_diversity_payload.get("implementation_sha256", {}).get(
        "eval/src/benchmark/pace_research/selector_ablation.py"
    ) != _sha256(REPO / "eval/src/benchmark/pace_research/selector_ablation.py"):
        raise ValueError("PACE no-diversity selector implementation hash is stale")
    for name, payload, expected_weights in (
        ("PACE default", pace_payload, (0.4, 0.5)),
        ("PACE mild", pace_mild_payload, (0.1, 0.1)),
    ):
        if payload.get("pool_sha256") != pool_sha256:
            raise ValueError(f"{name} selection pool hash does not match common corpus pool")
        selection = payload.get("selection", {})
        if (
            selection.get("k") != 16
            or selection.get("token_budget") != EVIDENCE_TOKEN_BUDGET
            or selection.get("source_diversity_weight") != expected_weights[0]
            or selection.get("source_penalty") != expected_weights[1]
        ):
            raise ValueError(f"{name} selector settings differ from the declared comparison profile")
    if pace_no_diversity_payload.get("v5_anchor_quality_policy") != "allow":
        raise ValueError("PACE no-diversity selection unexpectedly applies an anchor-quality policy")
    if pace_no_diversity_payload.get("profiles", {}).get("no_diversity_penalty") != {
        "source_diversity_weight": 0.0,
        "source_penalty": 0.0,
    }:
        raise ValueError("PACE no-diversity profile settings do not match the declared profile")
    if (
        set(reme_rows) != set(pace_rows)
        or set(reme_rows) != set(pace_mild_rows)
        or set(reme_rows) != set(pace_no_diversity_rows)
        or len(reme_rows) != 50
    ):
        raise ValueError("ReMe/PACE question sets must match exactly and contain 50 rows")

    # Validate every ReMe hit's source identity and compare returned body with
    # its canonical source anchor. ReMe may split an anchor into result parts;
    # line wrapping is normalized, and a small number of text-conversion
    # differences are accepted only above a fixed fuzzy-match threshold.
    fidelity = {"exact": 0, "contained_fragment": 0, "fuzzy_accepted": 0}
    fuzzy_rows: list[dict[str, Any]] = []
    for question_id, row in reme_rows.items():
        if question_id not in dataset:
            raise ValueError(f"unknown question in ReMe results: {question_id}")
        if len(row.get("results", [])) != int(reme_payload.get("limit", 16)):
            raise ValueError(f"unexpected ReMe hit count for {question_id}")
        for hit in row["results"]:
            match = ANCHOR_PATH_RE.search(str(hit.get("path", "")))
            if not match:
                raise ValueError(f"ReMe result path has no anchor id: {hit.get('path')}")
            anchor_id = int(match.group(1))
            if not str(hit.get("text", "")).startswith(f"# Evidence {anchor_id}\n"):
                raise ValueError(f"ReMe result header disagrees with source anchor {anchor_id}")
            body = REME_PART_RE.sub(
                "",
                REME_HEADER_RE.sub("", str(hit["text"]), count=1),
                count=1,
            )
            canonical = _normalize_text(text_by_id[anchor_id])
            returned = _normalize_text(body)
            if returned == canonical:
                fidelity["exact"] += 1
            elif returned in canonical:
                fidelity["contained_fragment"] += 1
            else:
                ratio = SequenceMatcher(None, canonical, returned, autojunk=False).ratio()
                if ratio < REME_TEXT_FIDELITY_MIN_RATIO:
                    raise ValueError(
                        f"ReMe result text is not a sufficiently close rendition of anchor {anchor_id}: {ratio:.4f}"
                    )
                fidelity["fuzzy_accepted"] += 1
                fuzzy_rows.append(
                    {"question_id": question_id, "anchor_id": anchor_id, "normalized_similarity": round(ratio, 6)}
                )

    records: list[dict[str, Any]] = []
    for question_id in sorted(reme_rows):
        question = dataset[question_id]
        gold_sources = sorted(
            {
                str(item.get("guide"))
                for item in question.get("gold_sources", [])
                if isinstance(item, dict) and item.get("guide")
            }
        )
        gold_sources_missing_from_corpus = sorted(set(gold_sources) - corpus_sources)
        statements = [str(x) for x in question.get("must_have_statements", [])]
        reme_contexts = []
        for hit in reme_rows[question_id]["results"]:
            anchor_id = int(ANCHOR_PATH_RE.search(str(hit["path"])).group(1))
            body = REME_HEADER_RE.sub("", str(hit["text"]), count=1)
            body = REME_PART_RE.sub("", body, count=1)
            reme_contexts.append(
                {
                    "anchor_id": anchor_id,
                    "source_id": str(anchors[anchor_id]["source_id"]),
                    "text": body,
                }
            )
        pace_baseline_items = pace_rows[question_id]["baseline_selected"]
        pace_mild_items = pace_mild_rows[question_id]["baseline_selected"]
        pace_mild_swap_items = pace_mild_rows[question_id]["swapped_selected"]
        no_diversity_profile = pace_no_diversity_rows[question_id]["profiles"][NO_DIVERSITY_PROFILE]
        pace_no_diversity_items = [
            {
                "anchor_id": int(anchor_id),
                "source_id": str(anchors[int(anchor_id)]["source_id"]),
            }
            for anchor_id in no_diversity_profile["selected_anchors"]
        ]
        if {item["source_id"] for item in pace_no_diversity_items} != set(
            no_diversity_profile["selected_sources"]
        ):
            raise ValueError("PACE no-diversity anchor/source lists disagree")
        for item in pace_baseline_items + pace_mild_items + pace_mild_swap_items + pace_no_diversity_items:
            anchor_id = int(item["anchor_id"])
            if str(item["source_id"]) != str(anchors[anchor_id]["source_id"]):
                raise ValueError(f"PACE source id disagrees with shared manifest for anchor {anchor_id}")
        reme_context = _pack(reme_contexts)
        pace_baseline_context = _pack(
            [
                {
                    "anchor_id": int(item["anchor_id"]),
                    "source_id": str(item["source_id"]),
                    "text": text_by_id[int(item["anchor_id"])],
                }
                for item in pace_baseline_items
            ]
        )
        pace_mild_context = _pack(
            [
                {
                    "anchor_id": int(item["anchor_id"]),
                    "source_id": str(item["source_id"]),
                    "text": text_by_id[int(item["anchor_id"])],
                }
                for item in pace_mild_items
            ]
        )
        pace_swap_context = _pack(
            [
                {
                    "anchor_id": int(item["anchor_id"]),
                    "source_id": str(item["source_id"]),
                    "text": text_by_id[int(item["anchor_id"])],
                }
                for item in pace_mild_swap_items
            ]
        )
        pace_no_diversity_context = _pack(
            [
                {
                    "anchor_id": int(item["anchor_id"]),
                    "source_id": str(item["source_id"]),
                    "text": text_by_id[int(item["anchor_id"])],
                }
                for item in pace_no_diversity_items
            ]
        )

        systems = {
            "ReMe": reme_context,
            "PACE_v5_default": pace_baseline_context,
            "PACE_v5_mild_diversity": pace_mild_context,
            "PACE_v5_mild_reference_swap": pace_swap_context,
            "PACE_v5_no_diversity": pace_no_diversity_context,
        }
        evaluations: dict[str, Any] = {}
        for system, context in systems.items():
            source_eval = _source_eval(context["selected"], gold_sources)
            claim_overlap = [
                _claim_overlap(statement, [item["text"] for item in context["selected"]])
                for statement in statements
            ]
            evaluations[system] = {
                **source_eval,
                "claim_lexical_overlap": claim_overlap,
                "claims_overlap_ge_0_4": sum(score >= 0.4 for score in claim_overlap),
                "n_claims": len(claim_overlap),
                "n_selected": len(context["selected"]),
                "used_tokens": context["used_tokens"],
                "skipped_for_budget": context["skipped"],
                "within_budget": context["within_budget"],
                "selected_anchor_ids": [item["anchor_id"] for item in context["selected"]],
            }
        records.append(
            {
                "question_id": question_id,
                "gold_sources": gold_sources,
                "gold_sources_missing_from_common_corpus": gold_sources_missing_from_corpus,
                "systems": evaluations,
            }
        )

    summary: dict[str, Any] = {}
    for system in (
        "ReMe",
        "PACE_v5_default",
        "PACE_v5_mild_diversity",
        "PACE_v5_mild_reference_swap",
        "PACE_v5_no_diversity",
    ):
        items = [row["systems"][system] for row in records]
        recall_rows = [item for item in items if item["gold_recall"] is not None]
        claim_scores = [score for item in items for score in item["claim_lexical_overlap"]]
        summary[system] = {
            "n_questions": len(items),
            "n_with_gold_sources": len(recall_rows),
            "gold_any": sum(item["gold_any"] for item in recall_rows),
            "mean_gold_recall": round(statistics.mean(item["gold_recall"] for item in recall_rows), 4),
            "mean_tokens": round(statistics.mean(item["used_tokens"] for item in items), 2),
            "mean_selected": round(statistics.mean(item["n_selected"] for item in items), 2),
            "all_within_budget": all(item["within_budget"] for item in items),
            "claims_overlap_ge_0_4": sum(score >= 0.4 for score in claim_scores),
            "n_claims": len(claim_scores),
            "mean_claim_lexical_overlap": round(statistics.mean(claim_scores), 4),
        }
    paired = {}
    for pace_system in (
        "PACE_v5_default",
        "PACE_v5_mild_diversity",
        "PACE_v5_mild_reference_swap",
        "PACE_v5_no_diversity",
    ):
        counts = {"both_hit": 0, "reme_only": 0, "pace_only": 0, "neither": 0}
        for row in records:
            reme_hit = row["systems"]["ReMe"]["gold_any"]
            pace_hit = row["systems"][pace_system]["gold_any"]
            key = "both_hit" if reme_hit and pace_hit else "reme_only" if reme_hit else "pace_only" if pace_hit else "neither"
            counts[key] += 1
        paired[pace_system] = counts

    return {
        "experiment": "pace-reme-common-budget-retrieval-20261113-v5",
        "common_context_protocol": "same 341 source-anchor records and source IDs; strip ReMe transport/part headers, retain returned fragment bodies vs selected PACE anchor bodies; apply identical evidence_cost renderer/tokenizer and 8192-token budget",
        "materials": {
            "dataset_sha256": _sha256(dataset_path),
            "v5_pool_sha256": _sha256(pool_path),
            "reme_anchor_manifest_sha256": _sha256(anchor_manifest_path),
            "reme_results_sha256": _sha256(reme_results_path),
            "pace_selection_sha256": _sha256(pace_selection_path),
            "pace_mild_reference_swap_sha256": _sha256(pace_mild_selection_path),
            "pace_no_diversity_selection_sha256": _sha256(pace_no_diversity_path),
            "evidence_budget_sha256": _sha256(REPO / "eval/src/benchmark/pace_research/evidence_budget.py"),
            "comparison_script_sha256": _sha256(Path(__file__)),
        },
        "common_corpus_validation": {
            "n_anchors": len(anchors),
            "n_source_ids": len(corpus_sources),
            "gold_source_coverage": {
                "n_questions_with_any_gold_source_missing": sum(
                    bool(row["gold_sources_missing_from_common_corpus"]) for row in records
                ),
                "missing_source_ids_by_question": {
                    row["question_id"]: row["gold_sources_missing_from_common_corpus"]
                    for row in records
                    if row["gold_sources_missing_from_common_corpus"]
                },
            },
            "all_pace_pool_anchor_hashes_match_reme_manifest": True,
            "reme_result_headers_match_anchor_paths": True,
            "reme_returned_text_fidelity": fidelity,
            "reme_fuzzy_acceptance_min_normalized_similarity": REME_TEXT_FIDELITY_MIN_RATIO,
            "reme_fuzzy_accepted_rows": fuzzy_rows,
            "reme_commit": reme_payload.get("commit"),
            "reme_version": reme_payload.get("reme_version"),
            "reme_embedding": reme_payload.get("embedding"),
            "reme_limit": reme_payload.get("limit"),
            "pace_pool_key": pool_payload.get("key"),
            "tokenizer": "o200k_base",
            "token_budget": EVIDENCE_TOKEN_BUDGET,
        },
        "summary": summary,
        "paired_source_hits": paired,
        "records": records,
        "limitations": [
            "this compares frozen retrieval evidence, not answer generation, citation entailment, safety, or long-term memory operations",
            "gold_any and gold_recall are exact source-ID metrics, not claim-support judgments",
            "claim_lexical_overlap is an uncalibrated lexical proxy and is not semantic support",
            "PACE selection came from a hash-bound experimental vector pool and a post-selection reference-anchor swap; it is not the production default",
            "zero model/provider requests were made by this comparison script",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--pool", type=Path, default=DEFAULT_POOL)
    parser.add_argument("--anchor-manifest", type=Path, default=DEFAULT_ANCHOR_MANIFEST)
    parser.add_argument("--reme-results", type=Path, default=DEFAULT_REME_RESULTS)
    parser.add_argument("--pace-default-selection", type=Path, default=DEFAULT_PACE_SELECTION)
    parser.add_argument("--pace-mild-selection", type=Path, default=DEFAULT_PACE_MILD_SELECTION)
    parser.add_argument("--pace-no-diversity-selection", type=Path, default=DEFAULT_PACE_NO_DIVERSITY)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"output exists; refusing to overwrite: {args.out}")
    result = run(
        dataset_path=args.dataset,
        pool_path=args.pool,
        anchor_manifest_path=args.anchor_manifest,
        reme_results_path=args.reme_results,
        pace_selection_path=args.pace_default_selection,
        pace_mild_selection_path=args.pace_mild_selection,
        pace_no_diversity_path=args.pace_no_diversity_selection,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.out), "summary": result["summary"], "paired": result["paired_source_hits"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

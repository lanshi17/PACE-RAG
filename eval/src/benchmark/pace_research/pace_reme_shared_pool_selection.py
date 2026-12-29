"""Apply PACE's gold-blind selector to ReMe's frozen top-16 candidate pool.

This offline ablation isolates context selection from retrieval: both systems
start with the same ReMe result fragments. ReMe packs them in rank order while
PACE's joint selector chooses a subset under its normal rendered-context
budget. It is not an end-to-end comparison and makes no model/provider calls.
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

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from benchmark.datasets import dataset_path  # noqa: E402

from benchmark.pace_research.evidence_budget import EVIDENCE_TOKEN_BUDGET, evidence_cost  # noqa: E402
from benchmark.pace_research.pace_eval import build_candidates  # noqa: E402
from benchmark.pace_research.pace_offline import required_roles_for  # noqa: E402
from prenatal_rag.evidence.joint_selection import JointSelectionConfig, select_joint  # noqa: E402

DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_POOL = REPO / "tmp/pace-source-coordinate-v5c-20261113/pool.json"
DEFAULT_ANCHOR_MANIFEST = REPO / "tmp/pace-reme-retrieval-v1/anchors.json"
DEFAULT_REME_RESULTS = REPO / "tmp/pace-reme-retrieval-v1/reme-results.json"
DEFAULT_COMMON_RESULT = REPO / "tmp/pace-reme-common-budget-v5c-20261113-v8.json"
DEFAULT_OUT = REPO / "tmp/pace-reme-shared-pool-selection-20261113-v2.json"

K = 16
TOKEN_BUDGET = EVIDENCE_TOKEN_BUDGET
REME_HEADER_RE = re.compile(r"^# Evidence (\d+)\n(?:\n)?")
REME_PART_RE = re.compile(r"^\[Part\s+(\d+)/(\d+)\]\s*")
ANCHOR_PATH_RE = re.compile(r"(?:^|/)anchors/(\d+)\.md$")
WHITESPACE_RE = re.compile(r"\s+")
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


def _claim_overlap(statement: str, texts: Sequence[str]) -> float:
    claim = _tokens(statement)
    if not claim:
        return 0.0
    return max((len(claim & _tokens(text)) / len(claim) for text in texts), default=0.0)


def _normalize_text(text: str) -> str:
    return WHITESPACE_RE.sub(" ", str(text)).strip()


def _parse_reme_hit(hit: Mapping[str, Any], manifest: Mapping[int, Mapping[str, Any]]) -> dict[str, Any]:
    path_match = ANCHOR_PATH_RE.search(str(hit.get("path", "")))
    if not path_match:
        raise ValueError(f"ReMe result path has no anchor id: {hit.get('path')}")
    anchor_id = int(path_match.group(1))
    if anchor_id not in manifest:
        raise ValueError(f"ReMe result references unknown shared anchor {anchor_id}")

    raw_text = str(hit.get("text", ""))
    header = REME_HEADER_RE.match(raw_text)
    if not header or int(header.group(1)) != anchor_id:
        raise ValueError(f"ReMe result header disagrees with anchor path {anchor_id}")
    body = raw_text[header.end():].strip()
    part = None
    part_match = REME_PART_RE.match(body)
    if part_match:
        part = (int(part_match.group(1)), int(part_match.group(2)))
        body = body[part_match.end():].strip()
    if not body:
        raise ValueError(f"ReMe result has an empty evidence body for anchor {anchor_id}")
    return {
        "anchor_id": anchor_id,
        "source_id": str(manifest[anchor_id]["source_id"]),
        "text": body,
        "part": part,
        "start_line": int(hit.get("start_line") or 0),
        "end_line": int(hit.get("end_line") or 0),
    }


def _group_reme_candidates(
    hits: Sequence[Mapping[str, Any]], manifest: Mapping[int, Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Collapse repeated ReMe fragments for one anchor into a single candidate.

    Result order determines the anchor's retrieval rank. Multiple returned
    fragments are stitched by their source line offsets, preserving only text
    ReMe actually returned.
    """
    grouped: dict[int, dict[str, Any]] = {}
    for result_rank, hit in enumerate(hits, start=1):
        parsed = _parse_reme_hit(hit, manifest)
        anchor_id = parsed["anchor_id"]
        entry = grouped.setdefault(
            anchor_id,
            {
                "anchor_id": anchor_id,
                "source_id": parsed["source_id"],
                "first_result_rank": result_rank,
                "fragments": [],
            },
        )
        if entry["source_id"] != parsed["source_id"]:
            raise ValueError(f"inconsistent source identity for ReMe anchor {anchor_id}")
        entry["fragments"].append({**parsed, "result_rank": result_rank})

    ordered = sorted(grouped.values(), key=lambda item: item["first_result_rank"])
    candidates: list[dict[str, Any]] = []
    for retrieval_rank, entry in enumerate(ordered, start=1):
        fragments = sorted(
            entry["fragments"],
            key=lambda item: (item["start_line"], item["result_rank"]),
        )
        unique_texts: list[str] = []
        seen_texts: set[str] = set()
        for fragment in fragments:
            text = str(fragment["text"])
            if text not in seen_texts:
                unique_texts.append(text)
                seen_texts.add(text)
        candidates.append(
            {
                "anchor_id": int(entry["anchor_id"]),
                "source_id": str(entry["source_id"]),
                "retrieval_rank": retrieval_rank,
                "first_result_rank": int(entry["first_result_rank"]),
                "result_ranks": [int(item["result_rank"]) for item in entry["fragments"]],
                "n_returned_fragments": len(entry["fragments"]),
                "part_numbers": [item["part"] for item in fragments],
                "text": "\n\n".join(unique_texts),
            }
        )
    return candidates


def _pack_common_budget(contexts: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    selected: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    used = 0
    for context in contexts:
        anchor_id = int(context["anchor_id"])
        source_id = str(context["source_id"])
        text = str(context["text"])
        cost = evidence_cost(text, source_id)
        if used + cost > TOKEN_BUDGET:
            skipped.append({"anchor_id": anchor_id, "tokens": cost, "reason": "budget_exceeded"})
            continue
        used += cost
        selected.append({**dict(context), "tokens": cost})
    return {
        "selected": selected,
        "skipped": skipped,
        "used_tokens": used,
        "within_budget": used <= TOKEN_BUDGET,
    }


def _gold_sources(question: Mapping[str, Any]) -> list[str]:
    return sorted(
        {
            str(item["guide"])
            for item in question.get("gold_sources", [])
            if isinstance(item, dict) and item.get("guide")
        }
    )


def _evaluate_context(
    context: Mapping[str, Any], *, question: Mapping[str, Any], gold_sources: Sequence[str]
) -> dict[str, Any]:
    selected = list(context["selected"])
    selected_sources = {str(item["source_id"]) for item in selected}
    statements = [str(item) for item in question.get("must_have_statements", [])]
    overlaps = [_claim_overlap(statement, [str(item["text"]) for item in selected]) for statement in statements]
    matched = sorted(selected_sources & set(gold_sources))
    return {
        "gold_source_ids": list(gold_sources),
        "gold_matched_source_ids": matched,
        "gold_any": bool(matched),
        "gold_recall": len(matched) / len(gold_sources) if gold_sources else None,
        "claim_lexical_overlap": overlaps,
        "claims_overlap_ge_0_4": sum(score >= 0.4 for score in overlaps),
        "n_claims": len(overlaps),
        "n_selected": len(selected),
        "used_tokens": int(context["used_tokens"]),
        "within_budget": bool(context["within_budget"]),
        "skipped_for_budget": context["skipped"],
        "selected_anchor_ids": [int(item["anchor_id"]) for item in selected],
    }


def _summary(records: Sequence[Mapping[str, Any]], system: str) -> dict[str, Any]:
    items = [row["systems"][system] for row in records]
    recall_rows = [item for item in items if item["gold_recall"] is not None]
    claim_scores = [score for item in items for score in item["claim_lexical_overlap"]]
    return {
        "n_questions": len(items),
        "n_with_gold_sources": len(recall_rows),
        "gold_any": sum(bool(item["gold_any"]) for item in recall_rows),
        "mean_gold_recall": round(statistics.mean(item["gold_recall"] for item in recall_rows), 4),
        "mean_tokens": round(statistics.mean(item["used_tokens"] for item in items), 2),
        "mean_selected": round(statistics.mean(item["n_selected"] for item in items), 2),
        "all_within_budget": all(item["within_budget"] for item in items),
        "claims_overlap_ge_0_4": sum(score >= 0.4 for score in claim_scores),
        "n_claims": len(claim_scores),
        "mean_claim_lexical_overlap": round(statistics.mean(claim_scores), 4),
    }


def _paired_hits(records: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    counts = {"both_hit": 0, "reme_only": 0, "pace_only": 0, "neither": 0}
    for row in records:
        reme_hit = bool(row["systems"]["ReMe_ordered_pack"]["gold_any"])
        pace_hit = bool(row["systems"]["PACE_selector_on_ReMe_pool"]["gold_any"])
        key = "both_hit" if reme_hit and pace_hit else "reme_only" if reme_hit else "pace_only" if pace_hit else "neither"
        counts[key] += 1
    return counts


def run(
    *,
    dataset_path: Path = DEFAULT_DATASET,
    pool_path: Path = DEFAULT_POOL,
    anchor_manifest_path: Path = DEFAULT_ANCHOR_MANIFEST,
    reme_results_path: Path = DEFAULT_REME_RESULTS,
    common_result_path: Path = DEFAULT_COMMON_RESULT,
) -> dict[str, Any]:
    common = json.loads(Path(common_result_path).read_text(encoding="utf-8"))
    common_materials = common.get("materials", {})
    expected_inputs = {
        "dataset_sha256": _sha256(dataset_path),
        "v5_pool_sha256": _sha256(pool_path),
        "reme_anchor_manifest_sha256": _sha256(anchor_manifest_path),
        "reme_results_sha256": _sha256(reme_results_path),
    }
    for key, digest in expected_inputs.items():
        if common_materials.get(key) != digest:
            raise ValueError(f"common-budget artifact has stale {key}")
    validation = common.get("common_corpus_validation", {})
    if validation.get("n_anchors") != 341 or not validation.get(
        "all_pace_pool_anchor_hashes_match_reme_manifest"
    ):
        raise ValueError("common-budget artifact does not certify the shared 341-anchor corpus")
    if validation.get("reme_result_headers_match_anchor_paths") is not True:
        raise ValueError("common-budget artifact does not certify ReMe result identity")

    manifest_rows = json.loads(Path(anchor_manifest_path).read_text(encoding="utf-8"))
    manifest = {int(row["anchor_id"]): row for row in manifest_rows}
    pool_payload = json.loads(Path(pool_path).read_text(encoding="utf-8"))
    anchor_text = {int(key): str(value) for key, value in pool_payload["anchor_text"].items()}
    if len(manifest) != 341 or len(anchor_text) != 341:
        raise ValueError("expected exactly 341 shared anchor records")
    for anchor_id, row in manifest.items():
        actual = hashlib.sha256(anchor_text.get(anchor_id, "").encode("utf-8")).hexdigest()
        if actual != row["text_sha256"]:
            raise ValueError(f"shared anchor text hash mismatch for anchor {anchor_id}")

    dataset_rows = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    dataset_all = {str(row["question_id"]): row for row in dataset_rows}
    reme_payload = json.loads(Path(reme_results_path).read_text(encoding="utf-8"))
    reme_rows = {str(row["question_id"]): row for row in reme_payload["rows"]}
    if len(reme_rows) != 50 or not set(reme_rows) <= set(dataset_all):
        raise ValueError("frozen ReMe result IDs must be a 50-question subset of the dataset")
    dataset = {question_id: dataset_all[question_id] for question_id in reme_rows}
    if int(reme_payload.get("limit", 0)) != K:
        raise ValueError("frozen ReMe candidate limit must be 16")

    records: list[dict[str, Any]] = []
    duplicate_anchor_records = 0
    for question_id in sorted(dataset):
        question = dataset[question_id]
        hits = list(reme_rows[question_id].get("results", []))
        if len(hits) != K:
            raise ValueError(f"expected {K} frozen ReMe hits for {question_id}, got {len(hits)}")

        # ReMe's own baseline preserves its result stream, including repeated
        # parts of one anchor. PACE receives one candidate per unique anchor;
        # repeated parts are stitched in source-line order, with no added text.
        parsed_hits = [_parse_reme_hit(hit, manifest) for hit in hits]
        reme_contexts = [
            {
                "anchor_id": parsed["anchor_id"],
                "source_id": parsed["source_id"],
                "text": parsed["text"],
            }
            for parsed in parsed_hits
        ]
        candidates = _group_reme_candidates(hits, manifest)
        duplicate_anchor_records += sum(item["n_returned_fragments"] > 1 for item in candidates)
        selector_pool = [
            {
                "anchor_id": int(item["anchor_id"]),
                "source_id": str(item["source_id"]),
                "retrieval_rank": int(item["retrieval_rank"]),
            }
            for item in candidates
        ]
        candidate_text = {int(item["anchor_id"]): str(item["text"]) for item in candidates}
        selector_input = {
            "question": str(question.get("question", "")),
            "question_type": str(question.get("question_type", "")),
        }
        required_roles = required_roles_for(selector_input)
        pace_candidates = build_candidates(
            selector_input,
            pool=selector_pool,
            anchor_text=candidate_text,
        )
        config = JointSelectionConfig(
            k=K,
            token_budget=TOKEN_BUDGET,
            required_roles=required_roles,
            comparison_intent=False,
            source_diversity_weight=0.4,
            source_penalty=0.5,
        )
        selection = select_joint(
            pace_candidates,
            k=K,
            token_budget=TOKEN_BUDGET,
            required_roles=required_roles,
            comparison_intent=False,
            config=config,
        )
        selected_anchor_ids = {int(item.candidate.id) for item in selection.selected}
        candidate_ids = {int(item["anchor_id"]) for item in candidates}
        if not selected_anchor_ids <= candidate_ids:
            raise ValueError(f"PACE selector selected outside the ReMe result pool for {question_id}")
        pace_contexts = [
            {
                "anchor_id": int(item.candidate.id),
                "source_id": str(item.candidate.source_id),
                "text": str(item.candidate.text),
                "retrieval_rank": int(item.candidate.retrieval_rank),
                "bucket": item.bucket.value,
                "selector_tokens": int(item.tokens),
            }
            for item in selection.selected
        ]

        reme_packed = _pack_common_budget(reme_contexts)
        pace_packed = _pack_common_budget(pace_contexts)
        if not pace_packed["within_budget"]:
            raise ValueError(f"PACE selected set exceeds common rendered budget for {question_id}")
        gold_sources = _gold_sources(question)
        systems = {
            "ReMe_ordered_pack": _evaluate_context(
                reme_packed, question=question, gold_sources=gold_sources
            ),
            "PACE_selector_on_ReMe_pool": _evaluate_context(
                pace_packed, question=question, gold_sources=gold_sources
            ),
        }
        records.append(
            {
                "question_id": question_id,
                "gold_sources": gold_sources,
                "candidate_pool": [
                    {
                        "anchor_id": int(item["anchor_id"]),
                        "source_id": str(item["source_id"]),
                        "retrieval_rank": int(item["retrieval_rank"]),
                        "first_reme_result_rank": int(item["first_result_rank"]),
                        "returned_fragments": int(item["n_returned_fragments"]),
                    }
                    for item in candidates
                ],
                "pace_selector": {
                    "required_roles": sorted(role.value for role in required_roles),
                    "missing_roles": sorted(role.value for role in selection.missing_roles),
                    "n_candidates": len(pace_candidates),
                    "n_selected": len(selection.selected),
                    "rendered_selector_tokens": int(selection.budget["used_tokens"]),
                    "within_selector_budget": bool(selection.budget["within_budget"]),
                    "objective": float(selection.objective),
                    "selected_candidates": [
                        {
                            "anchor_id": int(item.candidate.id),
                            "source_id": str(item.candidate.source_id),
                            "retrieval_rank": int(item.candidate.retrieval_rank),
                            "bucket": item.bucket.value,
                            "selector_tokens": int(item.tokens),
                        }
                        for item in selection.selected
                    ],
                },
                "systems": systems,
            }
        )

    return {
        "experiment": "pace-selector-on-frozen-reme-top16-20261113-v1",
        "question_count": len(records),
        "comparison_scope": "same frozen ReMe top-16 result pool; ReMe uses rank-order packing and PACE applies gold-blind joint selection to one candidate per unique anchor under the same 8192-token budget",
        "materials": {
            **expected_inputs,
            "common_budget_result_sha256": _sha256(common_result_path),
            "pace_eval_sha256": _sha256(REPO / "eval/src/benchmark/pace_research/pace_eval.py"),
            "pace_offline_sha256": _sha256(REPO / "eval/src/benchmark/pace_research/pace_offline.py"),
            "joint_selection_sha256": _sha256(REPO / "src/prenatal_rag/evidence/joint_selection.py"),
            "evidence_budget_sha256": _sha256(REPO / "eval/src/benchmark/pace_research/evidence_budget.py"),
            "comparison_script_sha256": _sha256(Path(__file__)),
        },
        "selector": {
            "k": K,
            "token_budget": TOKEN_BUDGET,
            "source_diversity_weight": 0.4,
            "source_penalty": 0.5,
            "source_text": "only the fragments returned by ReMe; repeated fragments of the same anchor are stitched by source line offsets",
        },
        "selection_gold_isolation": {
            "selector_fields": ["question", "question_type"],
            "gold_read_after_selection": True,
            "relevance_basis": "frozen ReMe result rank only",
        },
        "shared_pool_validation": {
            "n_anchor_records": len(manifest),
            "all_pool_text_hashes_match_manifest": True,
            "reme_candidates_per_question": K,
            "pace_candidates_per_question_min": min(row["pace_selector"]["n_candidates"] for row in records),
            "pace_candidates_per_question_max": max(row["pace_selector"]["n_candidates"] for row in records),
            "questions_with_repeated_anchor_fragments": duplicate_anchor_records,
            "all_selected_pace_anchors_in_reme_pool": True,
            "all_within_common_budget": all(
                row["systems"]["PACE_selector_on_ReMe_pool"]["within_budget"] for row in records
            ),
        },
        "summary": {
            "ReMe_ordered_pack": _summary(records, "ReMe_ordered_pack"),
            "PACE_selector_on_ReMe_pool": _summary(records, "PACE_selector_on_ReMe_pool"),
        },
        "paired_source_hits": _paired_hits(records),
        "records": records,
        "limitations": [
            "this isolates candidate selection and budget packing; it does not compare PACE retrieval against ReMe retrieval",
            "ReMe is configured with embedding disabled; the experiment is limited to its frozen BM25 top-16 results",
            "gold_any and gold_recall are exact source-ID metrics, not claim-support judgments",
            "claim_lexical_overlap is an uncalibrated proxy, not semantic support",
            "duplicate ReMe fragments from one anchor are combined into one PACE candidate; ReMe's baseline preserves the returned fragments",
            "no answer generation, citation entailment, safety judgment, latency/cost run, or long-term-memory operation is evaluated",
            "zero model/provider requests were made",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--pool", type=Path, default=DEFAULT_POOL)
    parser.add_argument("--anchor-manifest", type=Path, default=DEFAULT_ANCHOR_MANIFEST)
    parser.add_argument("--reme-results", type=Path, default=DEFAULT_REME_RESULTS)
    parser.add_argument("--common-result", type=Path, default=DEFAULT_COMMON_RESULT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"output exists; refusing to overwrite: {args.out}")
    result = run(
        dataset_path=args.dataset,
        pool_path=args.pool,
        anchor_manifest_path=args.anchor_manifest,
        reme_results_path=args.reme_results,
        common_result_path=args.common_result,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.out), "summary": result["summary"], "paired": result["paired_source_hits"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

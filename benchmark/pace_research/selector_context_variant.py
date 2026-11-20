"""Derive a paired-run input for the frozen PACE no-diversity selector.

This is a structural transformation only: it binds selected full-anchor text
from the hashed pool, keeps ReMe's exact frozen context IDs, and makes no
model/provider requests. Gold fields are not read.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from benchmark.pace_research.evidence_budget import EVIDENCE_TOKEN_BUDGET, evidence_cost


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def derive_no_diversity_comparison(
    *,
    base_comparison_path: Path,
    common_budget_path: Path,
    pool_path: Path,
    anchor_manifest_path: Path,
    baseline_cases_path: Path,
    out_path: Path | None = None,
) -> dict[str, Any]:
    """Build the comparison schema consumed by ``paired_framework_run``.

    PACE contexts come from ``PACE_v5_no_diversity`` in the frozen common-
    budget artifact. ReMe context IDs come from the original comparison and
    must match the completed ReMe baseline run byte-for-byte in order.
    """
    paths = {
        "base_comparison": Path(base_comparison_path),
        "common_budget": Path(common_budget_path),
        "pool": Path(pool_path),
        "anchor_manifest": Path(anchor_manifest_path),
        "baseline_cases": Path(baseline_cases_path),
    }
    base = _json(paths["base_comparison"])
    common = _json(paths["common_budget"])
    pool = _json(paths["pool"])
    manifest_rows = _json(paths["anchor_manifest"])
    baseline_cases = _jsonl(paths["baseline_cases"])

    dataset_sha = base.get("materials", {}).get("dataset_sha256")
    if not dataset_sha or common.get("materials", {}).get("dataset_sha256") != dataset_sha:
        raise ValueError("dataset hash mismatch across comparison inputs")
    common_materials = common.get("materials", {})
    if common_materials.get("v5_pool_sha256") != _sha256(paths["pool"]):
        raise ValueError("common-budget pool hash does not match the supplied pool")
    if common_materials.get("reme_anchor_manifest_sha256") != _sha256(paths["anchor_manifest"]):
        raise ValueError("common-budget anchor manifest hash does not match the supplied manifest")

    manifest: dict[int, dict[str, Any]] = {}
    for row in manifest_rows:
        anchor_id = int(row["anchor_id"])
        if anchor_id in manifest:
            raise ValueError(f"duplicate anchor ID in manifest: {anchor_id}")
        manifest[anchor_id] = dict(row)
    anchor_text = {int(key): str(value) for key, value in pool.get("anchor_text", {}).items()}
    base_rows = {str(row["question_id"]): row for row in base.get("records", [])}
    common_rows = {str(row["question_id"]): row for row in common.get("records", [])}
    baseline_rows = {str(row["question_id"]): row for row in baseline_cases}
    qids = set(base_rows)
    if not qids or qids != set(common_rows) or qids != set(baseline_rows):
        raise ValueError("base comparison, common-budget, and ReMe baseline question IDs differ")

    records: list[dict[str, Any]] = []
    for qid in [str(row["question_id"]) for row in base.get("records", [])]:
        base_row = base_rows[qid]
        base_reme_ids = [
            int(value)
            for value in base_row["systems"]["ReMe_expanded_ordered_pack"]["selected_anchor_ids"]
        ]
        baseline_reme_ids = [int(item["anchor_id"]) for item in baseline_rows[qid]["systems"]["ReMe"]]
        if base_reme_ids != baseline_reme_ids:
            raise ValueError(f"ReMe context differs from the frozen baseline for {qid}")

        selected = common_rows[qid]["systems"]["PACE_v5_no_diversity"]
        selected_ids = [int(value) for value in selected.get("selected_anchor_ids", [])]
        if not selected_ids or len(selected_ids) != len(set(selected_ids)):
            raise ValueError(f"PACE no-diversity selection is empty or duplicated for {qid}")
        if not selected.get("within_budget"):
            raise ValueError(f"PACE no-diversity selection is marked over budget for {qid}")

        fragments: list[dict[str, Any]] = []
        calculated_tokens = 0
        for anchor_id in selected_ids:
            manifest_row = manifest.get(anchor_id)
            text = anchor_text.get(anchor_id)
            if manifest_row is None or text is None:
                raise ValueError(f"selected PACE anchor is missing from manifest/pool for {qid}: {anchor_id}")
            if hashlib.sha256(text.encode("utf-8")).hexdigest() != manifest_row.get("text_sha256"):
                raise ValueError(f"selected PACE anchor text hash mismatch for {qid}/{anchor_id}")
            source_id = str(manifest_row["source_id"])
            fragments.append(
                {
                    "anchor_id": anchor_id,
                    "fragment_id": f"{anchor_id}:full",
                    "source_id": source_id,
                    "text": text,
                }
            )
            calculated_tokens += evidence_cost(text, source_id)

        selected_sources = sorted({str(item["source_id"]) for item in fragments})
        if selected_sources != sorted(str(value) for value in selected.get("selected_sources", [])):
            raise ValueError(f"PACE selected source IDs disagree with manifest for {qid}")
        if calculated_tokens != int(selected.get("used_tokens", -1)):
            raise ValueError(f"PACE no-diversity token count mismatch for {qid}")
        if calculated_tokens > EVIDENCE_TOKEN_BUDGET:
            raise ValueError(f"PACE no-diversity context exceeds token budget for {qid}")

        records.append(
            {
                "question_id": qid,
                "systems": {
                    "ReMe_expanded_ordered_pack": {"selected_anchor_ids": base_reme_ids}
                },
                "pace_selector": {
                    "selected_fragments": fragments,
                    "n_selected": len(fragments),
                    "selector_tokens": calculated_tokens,
                    "selection_profile": "PACE_v5_no_diversity",
                },
            }
        )

    payload = {
        "artifact": "paired-framework-no-diversity-context-variant",
        "status": "validated",
        "experiment": "pace-v5-no-diversity-context-on-frozen-reme-baseline",
        "selection_gold_isolation": "selection IDs are copied from the frozen no-diversity artifact; this transform reads no gold fields",
        "selector": {
            "profile": "PACE_v5_no_diversity",
            "common_budget_experiment": common.get("experiment"),
            "token_budget": EVIDENCE_TOKEN_BUDGET,
            "tokenizer": "o200k_base",
        },
        "materials": {
            "dataset_sha256": dataset_sha,
            "base_comparison_sha256": _sha256(paths["base_comparison"]),
            "common_budget_sha256": _sha256(paths["common_budget"]),
            "pool_sha256": _sha256(paths["pool"]),
            "anchor_manifest_sha256": _sha256(paths["anchor_manifest"]),
            "baseline_cases_sha256": _sha256(paths["baseline_cases"]),
        },
        "question_count": len(records),
        "records": records,
    }
    if out_path is not None:
        out_path = Path(out_path)
        if out_path.exists():
            raise FileExistsError(f"refusing to overwrite context variant: {out_path}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def derive_fragment_grouped_comparison(
    *,
    base_comparison_path: Path,
    out_path: Path | None = None,
) -> dict[str, Any]:
    """Return the frozen retrieval comparison with auditable per-anchor order.

    The content is unchanged; only the renderer may stitch same-anchor
    fragments in source order. This makes the context-shape experiment a
    renderer-only intervention over a byte-identical retrieval selection.
    """
    base_path = Path(base_comparison_path)
    payload = _json(base_path)
    records = payload.get("records", [])
    if len(records) != 50:
        raise ValueError("fragment grouped comparison must contain the frozen 50 questions")
    seen_qids: set[str] = set()
    total_fragments = 0
    for row in records:
        qid = str(row.get("question_id", ""))
        if not qid or qid in seen_qids:
            raise ValueError("fragment grouped comparison has a missing or duplicate question ID")
        seen_qids.add(qid)
        fragments = row.get("pace_selector", {}).get("selected_fragments")
        if not isinstance(fragments, list) or not fragments:
            raise ValueError(f"selected PACE fragments are missing for {qid}")
        total_fragments += len(fragments)
        for fragment in fragments:
            anchor_id = int(fragment["anchor_id"])
            fragment_id = str(fragment.get("fragment_id", ""))
            prefix, separator, suffix = fragment_id.partition(":")
            if not separator or prefix != str(anchor_id) or not suffix.isdigit():
                raise ValueError(f"fragment ID is malformed for {qid}/{anchor_id}")
            if not str(fragment.get("source_id", "")).strip() or not str(fragment.get("text", "")).strip():
                raise ValueError(f"fragment provenance or text is missing for {qid}/{anchor_id}")
    result = {
        "artifact": "fragment-grouped-context-renderer-input",
        "status": "validated",
        "experiment": "source-grouped-fragment-renderer-v1",
        "base_comparison_path": str(base_path),
        "base_comparison_sha256": _sha256(base_path),
        "dataset_sha256": payload.get("materials", {}).get("dataset_sha256"),
        "materials": {
            "dataset_sha256": payload.get("materials", {}).get("dataset_sha256"),
            "base_comparison_sha256": _sha256(base_path),
        },
        "question_count": len(records),
        "selected_fragment_count": total_fragments,
        "selection_unchanged": True,
        "records": records,
    }
    if out_path is not None:
        out_path = Path(out_path)
        if out_path.exists():
            raise FileExistsError(f"refusing to overwrite fragment context input: {out_path}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result

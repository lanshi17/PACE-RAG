"""Clean project-125 supplementary-family proposals: resolve placeholders and validate sources."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
MAPPING_DEFAULT = EVAL_DIR / "reports/development-pilot-stratum-mapping-result.json"
EVIDENCE_DEFAULT = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/evidence_candidates.json"
MANIFEST_DEFAULT = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
CONFLICT_DEFAULT = EVAL_DIR / "reports/development-pilot-true-conflict-result.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-batch-clean.json"
MD_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-batch-clean.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-batch-clean-v1"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _pretty(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)


def clean_batch(mapping_path: Path = MAPPING_DEFAULT, evidence_path: Path = EVIDENCE_DEFAULT, manifest_path: Path = MANIFEST_DEFAULT, conflict_path: Path = CONFLICT_DEFAULT) -> dict[str, Any]:
    mapping = _read(mapping_path)
    evidence = {r["evidence_id"]: r for r in _read(evidence_path)["records"]}
    manifest = _read(manifest_path)
    conflict = _read(conflict_path)
    docs = manifest.get("documents", [])
    active_sources = {d["source_id"] for d in docs if d.get("status") in {"ok", "partial"}}
    duplicate_records = [d for d in docs if d.get("status") == "duplicate"]
    conflict_groups = list(conflict.get("groups", []))
    conflict_index = 0
    cleaned_by_layer: dict[str, list[dict[str, Any]]] = {}
    resolutions = []
    for layer, row in sorted(mapping["tasks"].items()):
        cleaned = []
        for spec in row.get("supplementary_family_specs", []):
            fam = spec["proposed_family_id"]
            refs = list(spec.get("source_evidence_ids") or [])
            status = spec.get("status")
            record: dict[str, Any] = {
                "proposed_family_id": fam,
                "task_id": layer,
                "coverage_dimension": spec["coverage_dimension"],
                "intended_change_axis": spec["intended_change_axis"],
                "source_evidence_ids": [],
                "reference_kind": "evidence_candidate_id",
                "status": status,
                "authoring_status": "pending_formal_question_and_gold",
                "source_resolution": "existing_evidence_candidate",
            }
            if any(str(r).startswith("TBD_duplicate_source_pair") for r in refs):
                # Resolve from the frozen corpus duplicate record for invasive prenatal diagnosis.
                dup = next((d for d in duplicate_records if d.get("source_id") == "ISUOG_2016_invasive-prenatal-diagnosis"), None)
                if dup is None:
                    raise ValueError("duplicate_origin placeholder cannot be resolved in frozen manifest")
                ev_id = "E-AMNIO"
                if ev_id not in evidence:
                    raise ValueError("E-AMNIO missing for duplicate_origin resolution")
                record.update(
                    {
                        "source_evidence_ids": [ev_id],
                        "reference_kind": "evidence_candidate_id",
                        "status": "predeclared_source_resolved_pending_authoring",
                        "source_resolution": "resolved_from_frozen_duplicate_record",
                        "resolved_source_pair": {
                            "kept_pdf_file": dup.get("duplicate_of"),
                            "duplicate_pdf_file": dup.get("pdf_file"),
                            "page1_doi": dup.get("page1_doi"),
                            "duplicate_reason": dup.get("duplicate_reason"),
                            "source_id": dup.get("source_id"),
                        },
                    }
                )
                resolutions.append({"family": fam, "placeholder_kind": "duplicate_source_pair", "resolution": "frozen_duplicate_record+E-AMNIO", "status": record["status"]})
            elif any(str(r).startswith("TBD_two_sided_sources") for r in refs):
                if conflict_index >= len(conflict_groups):
                    raise ValueError("true-conflict placeholder exceeds confirmed conflict groups")
                group = conflict_groups[conflict_index]
                conflict_index += 1
                sources = [group["source_a"], group["source_b"]]
                if any(s not in active_sources for s in sources):
                    raise ValueError(f"{fam}: conflict sources missing from frozen corpus")
                record.update(
                    {
                        "source_evidence_ids": sources,
                        "reference_kind": "frozen_corpus_source_id",
                        "status": "predeclared_source_resolved_pending_authoring",
                        "source_resolution": "resolved_from_project134_true_conflict_group",
                        "true_conflict_group_id": group["group_id"],
                        "true_conflict_locators": {
                            "source_a": group["locator_a"],
                            "source_b": group["locator_b"],
                        },
                    }
                )
                resolutions.append({"family": fam, "placeholder_kind": "two_sided_sources", "resolution": group["group_id"], "status": record["status"]})
            elif any(str(r).startswith("TBD_missing_source_packet") for r in refs):
                record.update(
                    {
                        "source_evidence_ids": [],
                        "reference_kind": "none_blocked",
                        "status": "blocked_missing_source_packet",
                        "source_resolution": "blocked_requires_explicit_missing_source_packet",
                        "unresolved_requirement": "需要可定位的单侧可用原文与明确的缺失来源包/缺失来源行为说明；未提供前不得出题或虚构来源",
                    }
                )
                resolutions.append({"family": fam, "placeholder_kind": "missing_source_packet", "resolution": "blocked_explicit_requirement", "status": record["status"]})
            else:
                # Standard evidence candidates: validate every referenced evidence ID exists.
                if not refs:
                    raise ValueError(f"{fam}: empty source references")
                missing = [eid for eid in refs if eid not in evidence]
                if missing:
                    raise ValueError(f"{fam}: unknown evidence IDs {missing}")
                bad_sources = [eid for eid in refs if evidence[eid].get("source_id") not in active_sources]
                if bad_sources:
                    raise ValueError(f"{fam}: evidence source missing from frozen corpus: {bad_sources}")
                record["source_evidence_ids"] = refs
                record["status"] = "predeclared_source_resolved_pending_authoring"
                record["source_resolution"] = "existing_evidence_candidate"
            cleaned.append(record)
        cleaned_by_layer[layer] = cleaned
    total_specs = sum(len(v) for v in cleaned_by_layer.values())
    blocked = [r for rows in cleaned_by_layer.values() for r in rows if r["status"] == "blocked_missing_source_packet"]
    target_rows = []
    for layer, row in sorted(mapping["tasks"].items()):
        targets = {m["coverage_dimension"]: m for m in row.get("missing_coverage_dimensions", [])}
        proposed = cleaned_by_layer.get(layer, [])
        for dim, target in sorted(targets.items()):
            count = sum(1 for p in proposed if p["coverage_dimension"] == dim)
            target_rows.append(
                {
                    "task_id": layer,
                    "coverage_dimension": dim,
                    "needed_additional_families": target.get("needed_additional_families"),
                    "proposed_family_count": count,
                    "matches_target": count == target.get("needed_additional_families"),
                }
            )
    report = {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_supplementary_development_batch_proposal_cleaning",
        "status": "cleaned_with_missing_source_packet_blockers" if blocked else "cleaned_source_resolved",
        "total_proposals": total_specs,
        "source_resolved_proposals": sum(1 for rows in cleaned_by_layer.values() for r in rows if r["status"] == "predeclared_source_resolved_pending_authoring"),
        "blocked_proposals": len(blocked),
        "placeholder_remaining_count": 0,
        "by_task": cleaned_by_layer,
        "target_reconciliation": target_rows,
        "targets_reconciled": all(r["matches_target"] for r in target_rows),
        "resolutions": resolutions,
        "canonical_modified": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "mapping_result_sha256": __import__("hashlib").sha256(mapping_path.read_bytes()).hexdigest(),
            "evidence_candidates_sha256": __import__("hashlib").sha256(evidence_path.read_bytes()).hexdigest(),
            "corpus_manifest_sha256": __import__("hashlib").sha256(manifest_path.read_bytes()).hexdigest(),
            "true_conflict_result_sha256": __import__("hashlib").sha256(conflict_path.read_bytes()).hexdigest(),
        },
    }
    if "TBD_" in _pretty(report):
        raise ValueError("cleaned output still contains TBD token")
    return report


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 补充开发批 23 族提案清理结果",
        "",
        f"**状态：** `{report['status']}`；提案 {report['total_proposals']} 个，source-resolved {report['source_resolved_proposals']} 个，blocked {report['blocked_proposals']} 个，目标对账 {report['targets_reconciled']}。",
        "",
    ]
    for layer, rows in report["by_task"].items():
        lines.append(f"## {layer}")
        for r in rows:
            lines.append(f"- `{r['proposed_family_id']}` | `{r['coverage_dimension']}` | axis `{r['intended_change_axis']}` | status `{r['status']}` | refs {r['source_evidence_ids']}")
        lines.append("")
    lines += ["## 目标对账", ""]
    for t in report["target_reconciliation"]:
        lines.append(f"- `{t['task_id']}` / `{t['coverage_dimension']}`：需要 {t['needed_additional_families']}，提案 {t['proposed_family_count']}，匹配 {t['matches_target']}")
    lines += ["", "## 边界", "", "本文件只整理/校验预声明提案与来源解析；尚未生成正式题面、三变体、双审、仲裁或 gold。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mapping", type=Path, default=MAPPING_DEFAULT)
    parser.add_argument("--evidence", type=Path, default=EVIDENCE_DEFAULT)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_DEFAULT)
    parser.add_argument("--conflict", type=Path, default=CONFLICT_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    parser.add_argument("--md-out", type=Path, default=MD_DEFAULT)
    args = parser.parse_args(argv)
    report = clean_batch(args.mapping, args.evidence, args.manifest, args.conflict)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(_pretty(report) + "\n", encoding="utf-8")
    args.md_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "total": report["total_proposals"], "resolved": report["source_resolved_proposals"], "blocked": report["blocked_proposals"], "tbd_remaining": report["placeholder_remaining_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

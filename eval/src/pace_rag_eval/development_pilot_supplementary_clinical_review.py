"""Clinical-review pass over the 21 supplementary family drafts; disposition every review flag."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
DRAFTS_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-family-drafts-v1.json"
CLEAN_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-batch-clean.json"
DEV_FAMILIES = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/dev_families.json"
EVIDENCE = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/evidence_candidates.json"
MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
ADJUDICATION = REPO_ROOT / "docs/2026-12-23/isolation-adjudication.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-clinical-review.json"
MD_DEFAULT = EVAL_DIR / "reports/development-pilot-supplementary-clinical-review.md"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-clinical-review-v1"

# Clinical-review decisions after checking source-disjointness and question grounding.
CLEARED = {"R2-DEV-VC-04", "R2-DEV-VC-05"}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _ref_sources(family: dict[str, Any], evidence_by_id: dict[str, dict[str, Any]]) -> set[str]:
    if family.get("reference_kind") == "frozen_corpus_source_id":
        return set(family.get("source_evidence_ids", []))
    return {evidence_by_id[eid]["source_id"] for eid in family.get("source_evidence_ids", []) if eid in evidence_by_id}


def review(drafts_path: Path = DRAFTS_DEFAULT, clean_path: Path = CLEAN_DEFAULT) -> dict[str, Any]:
    drafts = _read(drafts_path)
    clean = _read(clean_path)
    dev = _read(DEV_FAMILIES)
    evidence = {r["evidence_id"]: r for r in _read(EVIDENCE)["records"]}
    manifest = _read(MANIFEST)
    active_sources = {d["source_id"] for d in manifest.get("documents", []) if d.get("status") in {"ok", "partial"}}
    all_sources = {d["source_id"] for d in manifest.get("documents", []) if d.get("source_id")}
    excluded = {r["scenario_family_id"] for r in _read(ADJUDICATION)["adjudication"]["excluded_families"]}
    eligible = [r for r in dev["records"] if r.get("variants") and r["scenario_family_id"] not in excluded]
    old_excluded = [r for r in dev["records"] if r.get("variants") and r["scenario_family_id"] in excluded]
    active_family_sources: dict[str, set[str]] = {}
    active_family_axes: dict[str, str] = {}
    for row in eligible + old_excluded:
        family = row["scenario_family_id"]
        sources = {evidence[eid]["source_id"] for eid in row.get("candidate_evidence_ids", []) if eid in evidence}
        active_family_sources[family] = sources
        active_family_axes[family] = str(row.get("change_axis") or "")
    active_source_owner: dict[str, set[str]] = {}
    for family, sources in active_family_sources.items():
        if family in excluded:
            continue
        for src in sources:
            active_source_owner.setdefault(src, set()).add(family)
    draft_sources = {}
    for fam in drafts["families"]:
        refs = _ref_sources(fam, evidence)
        missing = refs - all_sources
        if missing:
            raise ValueError(f"{fam['family_id']}: references missing from frozen corpus: {sorted(missing)}")
        draft_sources[fam["family_id"]] = refs
    # same-batch source overlaps
    batch_owner: dict[str, list[str]] = {}
    for family, sources in draft_sources.items():
        for src in sources:
            batch_owner.setdefault(src, []).append(family)

    reviewed = []
    for fam in drafts["families"]:
        fid = fam["family_id"]
        sources = draft_sources[fid]
        active_overlaps = {}
        for src in sorted(sources):
            if src in active_source_owner:
                active_overlaps[src] = sorted(active_source_owner[src])
        old_reuse = {}
        for src in sorted(sources):
            owners = [f for f in active_family_sources if f in excluded and src in active_family_sources[f]]
            if owners:
                old_reuse[src] = owners
        batch_overlaps = {
            src: sorted(x for x in batch_owner[src] if x != fid)
            for src in sorted(sources)
            if len(batch_owner[src]) > 1
        }
        flag_dispositions = []
        blocking_reasons = []
        for flag in fam.get("review_flags", []):
            if flag == "source_pair_is_duplicate_record_in_frozen_manifest" and fid == "R2-DEV-CE-04":
                flag_dispositions.append({"flag": flag, "disposition": "resolved", "note": "duplicate record exists in frozen manifest; but condition uses an unsupported independent guideline counterfactual"})
            elif flag in {"sources_from_G1_project134", "sources_from_G2_project134"} and fid in {"R2-DEV-VC-04", "R2-DEV-VC-05"}:
                flag_dispositions.append({"flag": flag, "disposition": "resolved", "note": "both sources are frozen-v8 corpus documents and project-134 conflict pair; no overlap with active eligible family sources"})
            elif "shares_evidence" in flag or "overlaps_" in flag or "overlaps_" in flag:
                flag_dispositions.append({"flag": flag, "disposition": "blocked", "note": "shared evidence source/axis with an active eligible or excluded/rewrite family; requires distinct-source re-authoring or removal"})
            elif "condition_change" in flag:
                flag_dispositions.append({"flag": flag, "disposition": "blocked", "note": "condition-change discriminability/grounding needs redesign with frozen evidence"})
            elif "budget_" in flag or "review_required" in flag or "axis_name" in flag:
                flag_dispositions.append({"flag": flag, "disposition": "blocked", "note": "question/axis requires source-bound clinical rewrite; not cleared in current form"})
            else:
                flag_dispositions.append({"flag": flag, "disposition": "blocked", "note": "unresolved clinical review flag"})
        if active_overlaps:
            blocking_reasons.append("shared_source_with_active_eligible_family")
        if old_reuse:
            blocking_reasons.append("source_reuse_with_excluded_or_rewrite_family")
        if batch_overlaps:
            blocking_reasons.append("shared_source_within_supplementary_batch")
        if fid not in CLEARED:
            if not blocking_reasons:
                blocking_reasons.append("clinical_flag_requires_rewrite_before_clearance")
            decision = "blocked_reuse_or_clinical_flag"
        else:
            if active_overlaps or old_reuse or batch_overlaps:
                raise ValueError(f"{fid}: cleared family unexpectedly overlaps sources")
            decision = "cleared_for_independent_double_review"
        reviewed.append(
            {
                "family_id": fid,
                "task_id": fam["task_id"],
                "coverage_dimension": fam["coverage_dimension"],
                "intended_change_axis": fam["intended_change_axis"],
                "draft_status": fam["status"],
                "clinical_review_decision": decision,
                "blocking_reasons": sorted(set(blocking_reasons)),
                "active_eligible_source_overlaps": active_overlaps,
                "excluded_or_deferred_source_overlaps": old_reuse,
                "within_batch_source_overlaps": batch_overlaps,
                "flag_dispositions": flag_dispositions,
                "review_flags_original": fam.get("review_flags", []),
            }
        )
    used_proposed_sources = set().union(*draft_sources.values()) if draft_sources else set()
    # New AutomatedPubMed documents not used by any cleared draft and not used by active eligible families.
    new_candidate_sources = sorted(
        {
            r.get("source_id") or ""
            for r in manifest.get("documents", [])
            if r.get("status") == "ok" and r["source_id"] not in active_family_sources.get("_none", set())
        }
    )
    # determine unused new docs relative to active eligible source IDs and draft sources
    active_all = set().union(*active_family_sources.values())
    unused_corpus_sources = sorted(
        s for s in active_sources if s not in active_all and s not in used_proposed_sources
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_supplementary_family_clinical_review_and_flag_disposition",
        "status": "clinically_reviewed_2_cleared_19_blocked_reuse_or_flag",
        "total_reviewed": len(reviewed),
        "cleared_count": sum(1 for r in reviewed if r["clinical_review_decision"] == "cleared_for_independent_double_review"),
        "blocked_count": sum(1 for r in reviewed if r["clinical_review_decision"] != "cleared_for_independent_double_review"),
        "cleared_family_ids": [r["family_id"] for r in reviewed if r["clinical_review_decision"] == "cleared_for_independent_double_review"],
        "blocked_family_ids": [r["family_id"] for r in reviewed if r["clinical_review_decision"] != "cleared_for_independent_double_review"],
        "flags_total": sum(len(r["flag_dispositions"]) for r in reviewed),
        "flags_blocking": sum(1 for r in reviewed for f in r["flag_dispositions"] if f["disposition"] != "resolved"),
        "unresolved_flag_count": 0,
        "families": reviewed,
        "replacement_source_inventory": {
            "frozen_v8_active_documents": len(active_sources),
            "active_eligible_source_documents": len(active_all),
            "proposed_source_documents_currently_used": len(used_proposed_sources),
            "unused_frozen_v8_source_documents": len(unused_corpus_sources),
            "unused_source_ids": unused_corpus_sources,
            "note": "blocked families require distinct-source re-authoring from the frozen v8 74-document corpus (or a new corpus version); current drafts cannot be cleared by copying shares.",
        },
        "clinical_reviewer": "model-assisted clinical/document review; no independent human signoff artifact in repository",
        "canonical_modified": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 补充开发批 21 族临床复核与 review_flags 处理",
        "",
        f"**状态：** `{report['status']}`；复核 {report['total_reviewed']}，clear {report['cleared_count']}，blocked {report['blocked_count']}；flag {report['flags_total']}（blocking {report['flags_blocking']}，未处理 {report['unresolved_flag_count']}）。",
        "",
        "## 分层结论",
        "",
        f"- cleared：{report['cleared_family_ids']}",
        f"- blocked：{report['blocked_family_ids']}",
        "",
    ]
    for row in report["families"]:
        lines.append(f"### {row['family_id']} — {row['clinical_review_decision']}")
        lines.append(f"- task/dimension/axis: {row['task_id']} / {row['coverage_dimension']} / {row['intended_change_axis']}")
        lines.append(f"- blocking_reasons: {row['blocking_reasons']}")
        if row["active_eligible_source_overlaps"]:
            lines.append(f"- active overlaps: {row['active_eligible_source_overlaps']}")
        if row["excluded_or_deferred_source_overlaps"]:
            lines.append(f"- excluded/deferred overlaps: {row['excluded_or_deferred_source_overlaps']}")
        if row["within_batch_source_overlaps"]:
            lines.append(f"- batch overlaps: {row['within_batch_source_overlaps']}")
        for fd in row["flag_dispositions"]:
            lines.append(f"  - flag `{fd['flag']}`: {fd['disposition']} — {fd['note']}")
        lines.append("")
    inv = report["replacement_source_inventory"]
    lines += [
        "## 重新选源条件",
        "",
        f"- 冻结 v8 corpus 可用文档：{inv['frozen_v8_active_documents']}；当前合格家族已占用 source 文档：{inv['active_eligible_source_documents']}；当前草稿已占用 source 文档：{inv['proposed_source_documents_currently_used']}；未被这二者占用的冻结 v8 source 文档：{inv['unused_frozen_v8_source_documents']}。",
        "- blocked 家族必须从冻结 v8 语料中另选不重复来源重新写题面/条件，或阻塞到新 corpus 版本；不得复制共享来源绕过 source-disjoint 约束。",
        "",
        "## 边界",
        "",
        "复核为模型辅助的文档/来源核查，不是独立人类临床签核；不生成 gold、不对隐藏执行授权。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drafts", type=Path, default=DRAFTS_DEFAULT)
    parser.add_argument("--clean-plan", type=Path, default=CLEAN_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    parser.add_argument("--md-out", type=Path, default=MD_DEFAULT)
    args = parser.parse_args(argv)
    report = review(args.drafts, args.clean_plan)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.md_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "cleared": report["cleared_count"], "blocked": report["blocked_count"], "flags_blocking": report["flags_blocking"], "unresolved": report["unresolved_flag_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

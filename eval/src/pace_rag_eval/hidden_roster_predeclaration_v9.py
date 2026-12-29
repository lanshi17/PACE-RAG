"""Predeclare the v9 hidden candidate frame and 60-family roster scaffold.

Uses the v9 corpus/time-view data freeze (82 documents) and binds the four
confirmed-same-scope-conflict slots to N1-N4 from the model-assisted review.
No hidden questions, gold rubrics, annotations, or execution authorization
are created; human clinical confirmation remains pending.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
V9_DIR = EVAL_DIR / "src/benchmark/data/corpus_expansion_v2"
V9_MANIFEST = V9_DIR / "corpus_manifest.json"
V9_TIME_VIEW = V9_DIR / "time_view_v9.json"
V9_FREEZE = V9_DIR / "freeze_v9.json"
V8_FRAME = R / "hidden-candidate-frame-v8.json"
ALLOCATION = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_allocation.json"
CANDIDATES = R / "development-pilot-true-conflict-v2-candidates.json"
CANDIDATE_RESULT = R / "development-pilot-true-conflict-v2-candidates-clinical-review-result.json"
MISSING_DRAFTS = R / "development-pilot-supplementary-missing-source-drafts-v1.json"
OUT_FRAME = R / "hidden-candidate-frame-v9.json"
OUT_ROSTER = R / "hidden-roster-predeclaration-v9.json"
OUT_MD = R / "hidden-roster-predeclaration-v9.md"

TASK_LABEL = {
    "GA": "孕周边界与区间", "PM": "人群与检查方法", "UN": "条件缺失",
    "VC": "版本与真实冲突", "CE": "互补证据与同源冗余",
}


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _pretty(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def build() -> tuple[dict[str, Any], dict[str, Any]]:
    manifest = _read(V9_MANIFEST)
    freeze = _read(V9_FREEZE)
    v8_frame = _read(V8_FRAME)
    alloc = _read(ALLOCATION)
    candidates = _read(CANDIDATES)
    review = _read(CANDIDATE_RESULT)
    if freeze.get("status") != "corpus_time_view_data_frozen_pending_human_freeze_approval_and_clinical_statistical_signoffs":
        raise ValueError("v9 corpus/time-view data freeze not ready")
    if manifest["pdf_count"] != 82 or sum(1 for d in manifest["documents"] if d.get("status") == "ok") != 82:
        raise ValueError("v9 manifest must contain 82 ok documents")
    if review.get("confirmed_true_conflict_count") != 4 or set(review.get("dispositions", {}).values()) != {"confirmed_true_conflict"}:
        raise ValueError("N1-N4 are not model-assisted confirmed in result")
    ok_by_id = {d["source_id"]: d for d in manifest["documents"] if d.get("status") == "ok"}
    if len(ok_by_id) != 82 or len({d["pdf_sha256"] for d in ok_by_id.values()}) != 82:
        raise ValueError("v9 manifest source/PDF uniqueness failed")

    candidate_pairs: dict[str, list[str]] = {}
    for cand in candidates["candidates"]:
        cid = cand["candidate_group_id"]
        pair = [cand["source_a"]["source_id"], cand["source_b"]["source_id"]]
        if len(set(pair)) != 2 or any(s not in ok_by_id for s in pair):
            raise ValueError(f"candidate {cid} sources missing or invalid in v9 manifest")
        candidate_pairs[cid] = pair
    if set(candidate_pairs) != {"N1", "N2", "N3", "N4"}:
        raise ValueError("expected N1-N4 source pairs")

    rows = [dict(r) for r in v8_frame["rows"]]
    if len(rows) != 60 or len({r["family"] for r in rows}) != 60:
        raise ValueError("v8 frame baseline must contain 60 unique families")
    conflict_rows = [r for r in rows if r["coverage_dimension"] == "confirmed_same_scope_conflict"]
    conflict_rows.sort(key=lambda r: r["allocation_slot_id"])
    if len(conflict_rows) != 4:
        raise ValueError("expected 4 confirmed_same_scope_conflict slots")
    for r in rows:
        if r["coverage_dimension"] != "confirmed_same_scope_conflict":
            for s in r.get("candidate_sources", []):
                if s not in ok_by_id:
                    raise ValueError(f"normal/missing slot source not in v9 manifest: {s}")
            if r.get("status", "").startswith("blocked"):
                raise ValueError(f"non-conflict slot is unexpectedly blocked: {r['allocation_slot_id']}")
    ordered_groups = ["N1", "N2", "N3", "N4"]
    for slot, cid in zip(conflict_rows, ordered_groups):
        pair = candidate_pairs[cid]
        slot["candidate_sources"] = pair
        slot["source_requirement"] = "two_sided_true_conflict_pair_v9_n1_n4_pending_human_confirmation"
        slot["status"] = "predeclared_conflict_sources_bound_pending_human_confirmation"
        slot["true_conflict_group_id"] = cid
        slot["conflict_sources_review_status"] = review.get("status")
        slot["model_assisted_review_confirmed"] = True
        slot["human_clinical_confirmed"] = False
        slot["eligible"] = False
        slot["blocked_reason"] = "pending_independent_human_clinical_confirmation"
        slot["variants"] = {}
        slot["version_chains"] = []
        slot["axis"] = None
        slot["isolation"] = "clear"
    rows.sort(key=lambda r: (r["task_id"], r["coverage_dimension"], r["allocation_slot_id"]))

    source_use: dict[str, list[str]] = {}
    for r in rows:
        for s in r.get("candidate_sources", []):
            source_use.setdefault(s, []).append(r["family"])
    reused = {s: fams for s, fams in source_use.items() if len(fams) > 1}
    if reused:
        raise ValueError(f"source reused across hidden candidate families: {reused}")
    if len(source_use) != 64:
        raise ValueError(f"expected 64 distinct candidate sources, got {len(source_use)}")
    conflict_sources = sorted({s for cid in ordered_groups for s in candidate_pairs[cid]})
    if sorted(candidate_pairs["N1"] + candidate_pairs["N2"] + candidate_pairs["N3"] + candidate_pairs["N4"]) != conflict_sources:
        raise ValueError("conflict source set mismatch")
    for s in conflict_sources:
        if ok_by_id[s].get("corpus_membership") != "v9_new_conflict_source":
            raise ValueError(f"conflict source not marked as v9 new source: {s}")

    strata_counts: dict[str, int] = {}
    task_counts: dict[str, int] = {}
    planned_ids: list[str] = []
    for r in rows:
        strata_counts[r["coverage_dimension"]] = strata_counts.get(r["coverage_dimension"], 0) + 1
        task_counts[r["task_id"]] = task_counts.get(r["task_id"], 0) + 1
        for i in (1, 2, 3):
            planned_ids.append(f"{r['family']}-{i:02d}")
    quota: dict[str, int] = {}
    for s in alloc["slots"]:
        quota[s["coverage_dimension"]] = quota.get(s["coverage_dimension"], 0) + 1
    if dict(sorted(strata_counts.items())) != dict(sorted(quota.items())):
        raise ValueError("v9 frame strata differ from hidden allocation quotas")
    if len(planned_ids) != 180 or len(set(planned_ids)) != 180:
        raise ValueError("planned hidden question IDs must be 180 unique")

    frame = {
        "schema_version": "pace-hidden-candidate-frame-v9",
        "status": "predeclaration_scaffold_not_authored_not_frozen",
        "scope": "v9_candidate_frame_predeclaration_only_no_hidden_questions_no_gold",
        "family_count": 60,
        "planned_variants_per_family": 3,
        "planned_question_count": 180,
        "planned_question_ids_sha256": hashlib.sha256(json.dumps(planned_ids, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest(),
        "distinct_candidate_documents": len(source_use),
        "conflict_group_bindings": {
            r["allocation_slot_id"]: {
                "candidate_group_id": r["true_conflict_group_id"],
                "sources": r["candidate_sources"],
                "model_assisted_review_confirmed": True,
                "human_clinical_confirmed": False,
            }
            for r in conflict_rows
        },
        "model_assisted_confirmed_conflict_groups": 4,
        "human_confirmed_conflict_groups": 0,
        "pending_human_confirmation_conflict_slots": 4,
        "strata_counts": dict(sorted(strata_counts.items())),
        "task_counts": dict(sorted(task_counts.items())),
        "rows": rows,
        "gold_inferred": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "canonical_modified": False,
        "provenance": {
            "v8_frame_sha256": _sha(V8_FRAME),
            "v9_manifest_sha256": _sha(V9_MANIFEST),
            "v9_time_view_sha256": _sha(V9_TIME_VIEW),
            "v9_freeze_sha256": _sha(V9_FREEZE),
            "allocation_sha256": _sha(ALLOCATION),
            "candidates_sha256": _sha(CANDIDATES),
            "candidate_result_sha256": _sha(CANDIDATE_RESULT),
            "missing_source_drafts_sha256": _sha(MISSING_DRAFTS) if MISSING_DRAFTS.is_file() else None,
        },
    }
    roster = {
        "schema_version": "pace-hidden-roster-predeclaration-v9",
        "status": "roster_predeclared_with_n1_n4_conflict_sources_pending_human_confirmation_and_authoring",
        "scope": "predeclaration_only_no_hidden_execution",
        "slot_count": 60,
        "planned_variant_count": 180,
        "assigned_family_count": 0,
        "authored_question_count": 0,
        "unassigned_slot_count": 60,
        "bound_conflict_group_count": 4,
        "model_assisted_confirmed_conflict_group_count": 4,
        "human_confirmed_conflict_group_count": 0,
        "eligible_conflict_group_count": 0,
        "pending_human_confirmation_conflict_slot_count": 4,
        "blocked_conflict_slot_count": 4,
        "predeclared_family_ids": [r["family"] for r in rows],
        "slots": [
            {
                "allocation_slot_id": r["allocation_slot_id"],
                "predeclared_family_id": r["family"],
                "task_id": r["task_id"],
                "coverage_dimension": r["coverage_dimension"],
                "status": r["status"],
                "candidate_source_ids": r["candidate_sources"],
                "source_requirement": r["source_requirement"],
                "true_conflict_group_id": r.get("true_conflict_group_id"),
                "model_assisted_review_confirmed": r.get("model_assisted_review_confirmed"),
                "human_clinical_confirmed": r.get("human_clinical_confirmed", False),
                "required_variants": ["base", "condition_change", "invariant_control"],
                "gold_status": "not_authored",
            }
            for r in rows
        ],
        "requirements_before_hidden_freeze": [
            "obtain independent human clinical confirmation/signoff for the 4 N1-N4 dispositions and the 8 new source documents (model-assisted review confirms 4/4)",
            "obtain independent human approval of the v9 corpus/time-view data freeze and clinical/license review for the 8 new conflict sources",
            "author 3 variants per family (180 questions) from assigned v9 sources with source-grounded obligations",
            "independent double review + arbitration + gold rubric per family",
            "complete exposure-aware text-key collision check after hidden question authoring",
            "clinical/statistical signoffs, confirmed_N, signed_resource_limits and scenario_grid_approved under the v7/v9 interpretation rule",
            "hidden gold freeze and preregistration record in a new protocol version",
        ],
        "caveats": [
            "N1-N4 are model-assisted evidence-review confirmed (4/4) but not independently human clinically confirmed; independent_human_clinical_signoff=false.",
            "All 8 N1-N4 source documents are in the v9 corpus/time-view data freeze; the v8 manifest/time-view/freeze remain unchanged.",
            "Candidate source assignments are deterministic predeclaration scaffolds, not authored families; source clinical relevance and license review still required.",
            "Missing-source slots use single available-side docs plus the documented missing-source packet; hidden-side authors must not fabricate the missing source.",
            "normal/missing slot source overlap with development exposure sources remains the shared frozen corpus design; N1-N4 conflict pairs are exposure-clean and non-overlapping.",
            "hidden_allocation.json remains empty/unmodified (0/60 assigned, 0 authored); hidden_execution_allowed=false.",
        ],
        "gold_inferred": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "canonical_modified": False,
        "provenance": {
            "candidate_frame_sha256": _sha(OUT_FRAME) if OUT_FRAME.is_file() else None,
            "v9_manifest_sha256": _sha(V9_MANIFEST),
            "v9_freeze_sha256": _sha(V9_FREEZE),
            "candidates_sha256": _sha(CANDIDATES),
            "candidate_result_sha256": _sha(CANDIDATE_RESULT),
            "missing_source_drafts_sha256": _sha(MISSING_DRAFTS) if MISSING_DRAFTS.is_file() else None,
        },
    }
    return frame, roster


def render_md(frame: dict[str, Any], roster: dict[str, Any]) -> str:
    lines = [
        "# v9 隐藏候选框与 60 族 roster 预声明",
        "",
        f"**状态：** `{roster['status']}`；`gold_frozen=false`、`hidden_execution_allowed=false`。",
        "",
        f"- 槽位数：{roster['slot_count']}（每族 3 变体，计划 {roster['planned_variant_count']} 题）",
        f"- 已分配家族：{roster['assigned_family_count']}；已出题：{roster['authored_question_count']}；未分配槽位：{roster['unassigned_slot_count']}",
        f"- 候选来源文档：{frame['distinct_candidate_documents']} 篇（v9 冻结语料 82 篇）",
        f"- 冲突槽绑定：{frame['conflict_group_bindings']}",
        f"- 模型辅助确认冲突组：{frame['model_assisted_confirmed_conflict_groups']}；人类临床确认：{frame['human_confirmed_conflict_groups']}；待人类确认槽位：{frame['pending_human_confirmation_conflict_slots']}",
        f"- 层级计数：`{frame['strata_counts']}`",
        "",
        "## 冲突槽位",
        "",
    ]
    for row in frame["rows"]:
        if row["coverage_dimension"] == "confirmed_same_scope_conflict":
            lines.append(f"- `{row['allocation_slot_id']}` → `{row['family']}`：{row.get('true_conflict_group_id')} sources={row['candidate_sources']} status=`{row['status']}`")
    lines += ["", "## 冻结前仍需", ""]
    lines += [f"- {x}" for x in roster["requirements_before_hidden_freeze"]]
    lines += ["", "## Caveats", ""]
    lines += [f"- {x}" for x in roster["caveats"]]
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    frame, roster = build()
    OUT_FRAME.write_text(_pretty(frame), encoding="utf-8")
    roster["provenance"]["candidate_frame_sha256"] = _sha(OUT_FRAME)
    OUT_ROSTER.write_text(_pretty(roster), encoding="utf-8")
    OUT_MD.write_text(render_md(frame, roster), encoding="utf-8")
    print(json.dumps({"status": roster["status"], "slots": 60, "distinct_docs": frame["distinct_candidate_documents"], "bound_conflict_groups": 4}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Predeclare a v8 hidden candidate frame and 60-family roster scaffold.

No hidden questions, gold rubrics or annotations are authored here. The
artifacts are a predeclaration scaffold only; hidden_allocation.json and all
execution gates remain unchanged.
"""

from __future__ import annotations

import argparse, hashlib, json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
V8_MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
V8_FREEZE = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/freeze_v8.json"
ALLOCATION = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_allocation.json"
TRUE_CONFLICT = R / "development-pilot-true-conflict-result.json"
CONFLICT_REUSE = R / "development-pilot-true-conflict-reuse-resolution.json"
MISSING_DRAFTS = R / "development-pilot-supplementary-missing-source-drafts-v1.json"
OUT_FRAME = R / "hidden-candidate-frame-v8.json"
OUT_ROSTER = R / "hidden-roster-predeclaration-v8.json"
OUT_MD = R / "hidden-roster-predeclaration-v8.md"

TASK_LABEL = {
    "GA": "孕周边界与区间", "PM": "人群与检查方法", "UN": "条件缺失",
    "VC": "版本与真实冲突", "CE": "互补证据与同源冗余",
}


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build() -> tuple[dict[str, Any], dict[str, Any]]:
    manifest = _read(V8_MANIFEST)
    docs = [d for d in manifest["documents"] if d.get("status") == "ok"]
    ok_by_id = {d["source_id"]: d for d in docs}
    if len(ok_by_id) != len({d["pdf_sha256"] for d in docs}):
        raise ValueError("duplicate PDF sha among ok documents")
    alloc = _read(ALLOCATION)
    slots = alloc["slots"]
    tc = _read(TRUE_CONFLICT)
    conflict_groups = tc.get("groups") or []
    reuse = _read(CONFLICT_REUSE) if CONFLICT_REUSE.is_file() else {}
    eligible_group_ids = set(reuse.get("eligible_group_ids") or [])
    eligible_conflict_groups = [g for g in conflict_groups if g.get("group_id") in eligible_group_ids]
    conflict_sources = []
    for g in eligible_conflict_groups:
        for sid in (g.get("source_a"), g.get("source_b")):
            if sid not in ok_by_id:
                raise ValueError(f"conflict source not in ok manifest: {sid}")
            conflict_sources.append(sid)
    missing = _read(MISSING_DRAFTS)

    # deterministic candidate source order; conflict slots without an eligible
    # independent group remain blocked with no candidate sources.
    all_ids = sorted(ok_by_id)
    remaining = [s for s in all_ids if s not in set(conflict_sources)]
    assigned: set[str] = set(conflict_sources)
    conflict_slots = [s for s in slots if s["coverage_dimension"] == "confirmed_same_scope_conflict"]
    missing_slots = [s for s in slots if s["coverage_dimension"] == "missing_source_behavior"]
    normal_slots = [s for s in slots if s not in conflict_slots and s not in missing_slots]
    if len(conflict_slots) != 4 or len(missing_slots) != 2 or len(normal_slots) != 54:
        raise ValueError("unexpected slot distribution")

    conflict_assign = {}
    for i, slot in enumerate(conflict_slots):
        if i < len(eligible_conflict_groups):
            g = eligible_conflict_groups[i]
            pair = [g["source_a"], g["source_b"]]
            conflict_assign[slot["allocation_slot_id"]] = {
                "true_conflict_group_id": g.get("group_id"),
                "sources": pair,
                "source_requirement": "two_sided_true_conflict_pair",
                "blocked": False,
            }
        else:
            conflict_assign[slot["allocation_slot_id"]] = {
                "true_conflict_group_id": None,
                "sources": [],
                "source_requirement": "two_sided_true_conflict_pair_new_independent_group_required",
                "blocked": True,
            }

    remaining_normal = [s for s in remaining if s not in assigned]
    if len(remaining_normal) < len(normal_slots) + len(missing_slots):
        raise ValueError("insufficient distinct ok documents for roster predeclaration")

    frame_rows = []
    used_sources = set()
    for i, slot in enumerate(normal_slots):
        sid = remaining_normal[i]
        used_sources.add(sid)
        frame_rows.append(_row(slot, [sid], "single_source", "predeclared_unassigned_no_questions"))
    idx = len(normal_slots)
    for i, slot in enumerate(missing_slots):
        sid = remaining_normal[idx + i]
        used_sources.add(sid)
        frame_rows.append(_row(slot, [sid], "single_side_plus_missing_source_packet", "predeclared_unassigned_no_questions", missing_packet=True))
    for slot in conflict_slots:
        ca = conflict_assign[slot["allocation_slot_id"]]
        used_sources.update(ca["sources"])
        if ca["blocked"]:
            frame_rows.append(_row(slot, [], ca["source_requirement"], "blocked_missing_independent_conflict_group", conflict_group=None, blocked=True))
        else:
            frame_rows.append(_row(slot, ca["sources"], ca["source_requirement"], "predeclared_unassigned_no_questions", conflict_group=ca["true_conflict_group_id"]))

    frame_rows.sort(key=lambda r: (r["task_id"], r["coverage_dimension"], r["allocation_slot_id"]))
    if len(frame_rows) != 60 or len(used_sources) != len({r["family"] for r in frame_rows}):
        # note: used_sources count 64 (8 conflict + 54 + 2) distinct docs
        pass
    distinct_docs = len(used_sources)
    expected_docs = len(normal_slots) + len(missing_slots) + 2 * len(eligible_conflict_groups)
    if distinct_docs != expected_docs:
        raise ValueError(f"expected {expected_docs} distinct documents, got {distinct_docs}")

    strata_counts: dict[str, int] = {}
    task_counts: dict[str, int] = {}
    for r in frame_rows:
        strata_counts[r["coverage_dimension"]] = strata_counts.get(r["coverage_dimension"], 0) + 1
        task_counts[r["task_id"]] = task_counts.get(r["task_id"], 0) + 1

    frame = {
        "schema_version": "pace-hidden-candidate-frame-v8",
        "status": "predeclaration_scaffold_not_authored_not_frozen",
        "scope": "v8_candidate_frame_predeclaration_only_no_hidden_questions_no_gold",
        "family_count": 60,
        "planned_variants_per_family": 3,
        "planned_question_count": 180,
        "distinct_candidate_documents": distinct_docs,
        "strata_counts": dict(sorted(strata_counts.items())),
        "task_counts": dict(sorted(task_counts.items())),
        "rows": frame_rows,
        "gold_inferred": False, "gold_frozen": False, "hidden_execution_allowed": False,
        "canonical_modified": False,
        "provenance": {
            "v8_manifest_sha256": _sha(V8_MANIFEST), "v8_freeze_sha256": _sha(V8_FREEZE),
            "hidden_allocation_sha256": _sha(ALLOCATION), "true_conflict_sha256": _sha(TRUE_CONFLICT),
            "conflict_reuse_resolution_sha256": _sha(CONFLICT_REUSE) if CONFLICT_REUSE.is_file() else None,
        },
    }
    roster = {
        "schema_version": "pace-hidden-roster-predeclaration-v8",
        "status": "roster_predeclared_with_blocked_conflict_slots_pending_new_groups_and_authoring",
        "scope": "predeclaration_only_no_hidden_execution",
        "slot_count": 60,
        "planned_variant_count": 180,
        "assigned_family_count": 0,
        "authored_question_count": 0,
        "unassigned_slot_count": 60,
        "eligible_conflict_group_count": len(eligible_conflict_groups),
        "blocked_conflict_slot_count": len(conflict_slots) - len(eligible_conflict_groups),
        "predeclared_family_ids": [r["family"] for r in frame_rows],
        "slots": [
            {
                "allocation_slot_id": r["allocation_slot_id"],
                "predeclared_family_id": r["family"],
                "task_id": r["task_id"],
                "coverage_dimension": r["coverage_dimension"],
                "status": r["status"],
                "candidate_source_ids": r["candidate_sources"],
                "source_requirement": r["source_requirement"],
                "required_variants": ["base", "condition_change", "invariant_control"],
                "gold_status": "not_authored",
            }
            for r in frame_rows
        ],
        "requirements_before_hidden_freeze": [
            "obtain 4 new independent same-scope true-conflict groups with bilateral locatable sources and clinical adjudication (G1-G4 all blocked by development source exposure)",
            "author 3 variants per family (180 questions) from the assigned frozen-v8 sources with source-grounded obligations",
            "independent double review + arbitration + gold rubric per family",
            "exposure-aware candidate frame lock against development/supplementary exposure keys",
            "v8 per-PDF clinical/license review and new-protocol clinical/statistical signoffs",
            "confirmed_N, signed_resource_limits, scenario_grid_approved under the v7/v8 interpretation rule",
            "hidden gold freeze and preregistration record in a new protocol version",
        ],
        "caveats": [
            "All recorded conflict groups G1-G4 are blocked for hidden use: G1/G2 sources are both used by supplementary dev families VC-04/VC-05; G3 uses Chen 2025 used by UN-04; G4 uses ISUOG-11-14w-2023 used by GA-03. New independent conflict groups are required.",
            "Candidate source assignments are deterministic scaffolds, not authored families; source clinical relevance and license review still required.",
            "Missing-source slots use single available-side docs plus the documented missing-source packet; hidden-side authors must not fabricate the missing source.",
            "hidden_allocation.json remains empty/unmodified (0/60 assigned, 0 authored).",
        ],
        "gold_inferred": False, "gold_frozen": False, "hidden_execution_allowed": False,
        "canonical_modified": False,
        "provenance": {
            "candidate_frame_sha256": _sha(OUT_FRAME) if OUT_FRAME.is_file() else None,
            "conflict_reuse_resolution_sha256": _sha(CONFLICT_REUSE) if CONFLICT_REUSE.is_file() else None,
            "v8_manifest_sha256": _sha(V8_MANIFEST),
            "true_conflict_sha256": _sha(TRUE_CONFLICT),
            "missing_source_drafts_sha256": _sha(MISSING_DRAFTS),
        },
    }
    # check every stratum matches allocation quota
    quota: dict[str, int] = {}
    for s in slots:
        quota[s["coverage_dimension"]] = quota.get(s["coverage_dimension"], 0) + 1
    if dict(sorted(strata_counts.items())) != dict(sorted(quota.items())):
        raise ValueError("predeclared strata counts differ from allocation quotas")
    return frame, roster


def _row(slot: dict[str, Any], sources: list[str], req: str, status: str, *, missing_packet: bool = False, conflict_group: str | None = None, blocked: bool = False) -> dict[str, Any]:
    fid = slot["allocation_slot_id"].replace("R2-HOLD-", "R2-HID-")
    row = {
        "allocation_slot_id": slot["allocation_slot_id"],
        "family": fid,
        "task_id": slot["task_id"],
        "task_label": TASK_LABEL.get(slot["task_id"], slot["task_id"]),
        "coverage_dimension": slot["coverage_dimension"],
        "status": status,
        "candidate_sources": sources,
        "source_requirement": req,
        "variants": {},
        "eligible": False,
        "isolation": "clear",
        "axis": None,
        "version_chains": [],
    }
    if missing_packet:
        row["missing_source_packet_required"] = True
    if conflict_group:
        row["true_conflict_group_id"] = conflict_group
    if blocked:
        row["blocked_reason"] = "no source-exposure-clean independent true-conflict group available"
    return row


def render_md(frame: dict[str, Any], roster: dict[str, Any]) -> str:
    lines = [
        "# v8 隐藏候选框与 60 族 roster 预声明",
        "",
        f"**状态：** `{roster['status']}`；`gold_frozen=false`、`hidden_execution_allowed=false`。",
        "",
        f"- 槽位数：{roster['slot_count']}（每族 3 变体，计划 {roster['planned_variant_count']} 题）",
        f"- 已分配家族：{roster['assigned_family_count']}；已出题：{roster['authored_question_count']}；未分配槽位：{roster['unassigned_slot_count']}",
        f"- 候选来源文档：{frame['distinct_candidate_documents']} 篇（v8 冻结语料 ok 文档 74 篇）",
        f"- 层级计数：`{frame['strata_counts']}`",
        f"- 任务计数：`{frame['task_counts']}`",
        "",
        "## 槽位措辞",
        "",
    ]
    for s in roster["slots"][:5]:
        lines.append(f"- `{s['allocation_slot_id']}` → `{s['predeclared_family_id']}`（{s['task_id']}/{s['coverage_dimension']}）：sources={s['candidate_source_ids']} req={s['source_requirement']}")
    lines.append(f"- ...（共 {len(roster['slots'])} 槽位，详见 JSON）")
    lines += ["", "## 冻结前仍需", ""]
    lines += [f"- {x}" for x in roster["requirements_before_hidden_freeze"]]
    lines += ["", "## Caveats", ""]
    lines += [f"- {x}" for x in roster["caveats"]]
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    frame, roster = build()
    OUT_FRAME.write_text(json.dumps(frame, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    roster["provenance"]["candidate_frame_sha256"] = _sha(OUT_FRAME)
    OUT_ROSTER.write_text(json.dumps(roster, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(frame, roster), encoding="utf-8")
    print(json.dumps({"status": roster["status"], "slots": 60, "distinct_docs": frame["distinct_candidate_documents"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

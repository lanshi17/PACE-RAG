"""Read-only v9 hidden-set preregistration preflight.

Checks the v9 corpus/time-view data freeze (82 documents = v8 frozen 74 +
8 N1-N4 sources), the v9 60-family candidate frame/roster with N1-N4 bound
to the four conflict slots, the structural exposure lock, the v9
preregistration draft, and remaining blocker gates.  Fail-closed: never
authors hidden questions, never infers gold, never records human clinical
confirmation, never opens hidden execution.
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
DEFAULT_OUT = R / "hidden-set-preregistration-preflight-v9"

V9_DIR = EVAL_DIR / "src/benchmark/data/corpus_expansion_v2"
V9_MANIFEST = V9_DIR / "corpus_manifest.json"
V9_TIME_VIEW = V9_DIR / "time_view_v9.json"
V9_FREEZE = V9_DIR / "freeze_v9.json"
V8_DIR = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1"
V8_MANIFEST = V8_DIR / "corpus_manifest.json"
V8_TIME_VIEW = V8_DIR / "time_view_v1.json"
V8_FREEZE = V8_DIR / "freeze_v8.json"
FRAME = R / "hidden-candidate-frame-v9.json"
ROSTER = R / "hidden-roster-predeclaration-v9.json"
EXPOSURE_LOCK = R / "hidden-candidate-frame-exposure-lock-v9.json"
PREREG = R / "hidden-set-preregistration-v9.json"
CANDIDATES = R / "development-pilot-true-conflict-v2-candidates.json"
CANDIDATE_RESULT = R / "development-pilot-true-conflict-v2-candidates-clinical-review-result.json"
HIDDEN_ALLOCATION = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_allocation.json"
V9_ALLOCATION = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_v9_allocation.json"
AUTHORING_VALIDATION = R / "hidden-authoring-validation-v9.json"
GOLD_FREEZE = R / "hidden-gold-freeze-v9.json"
FROZEN_GOLD = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_v9_gold_frozen.json"
SOURCE_PRE_REVIEW = R / "hidden-v9-new-source-clinical-license-pre-review.json"
HUMAN_PACKET = R / "hidden-v9-human-review-packet.json"
STATS_PACKET = R / "hidden-v9-statistical-planning-packet.json"
SUPP_GOLD_V2_CANDIDATE = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_supplementary_gold_v2_candidate.json"
SIZING = REPO_ROOT / "docs/2026-12-22/v7/sizing-control.json"
SCHEMA = "pace-hidden-set-preregistration-preflight-v9"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build() -> dict[str, Any]:
    manifest = _read(V9_MANIFEST)
    time_view = _read(V9_TIME_VIEW)
    freeze = _read(V9_FREEZE)
    frame = _read(FRAME)
    roster = _read(ROSTER)
    lock = _read(EXPOSURE_LOCK)
    prereg = _read(PREREG)
    candidates = _read(CANDIDATES)
    result = _read(CANDIDATE_RESULT)
    alloc = _read(V9_ALLOCATION) if V9_ALLOCATION.is_file() else _read(HIDDEN_ALLOCATION)
    authoring = _read(AUTHORING_VALIDATION) if AUTHORING_VALIDATION.is_file() else {}
    gold_freeze = _read(GOLD_FREEZE) if GOLD_FREEZE.is_file() else {}
    gold_v2 = _read(SUPP_GOLD_V2_CANDIDATE) if SUPP_GOLD_V2_CANDIDATE.is_file() else {}
    source_pre_review = _read(SOURCE_PRE_REVIEW) if SOURCE_PRE_REVIEW.is_file() else {}
    human_packet = _read(HUMAN_PACKET) if HUMAN_PACKET.is_file() else {}
    stats_packet = _read(STATS_PACKET) if STATS_PACKET.is_file() else {}
    sizing = _read(SIZING)
    v8_manifest = _read(V8_MANIFEST)
    v8_time_view = _read(V8_TIME_VIEW)
    v8_freeze = _read(V8_FREEZE)

    ok_docs = [d for d in manifest.get("documents", []) if d.get("status") == "ok"]
    distinct_ok = len({d["pdf_sha256"] for d in ok_docs})
    status_counts: dict[str, int] = {}
    for d in manifest.get("documents", []):
        status_counts[d.get("status", "unknown")] = status_counts.get(d.get("status", "unknown"), 0) + 1
    manifest_ids = {d["source_id"] for d in ok_docs}
    conflict_source_ids = sorted({s for c in candidates.get("candidates", []) for s in (c["source_a"]["source_id"], c["source_b"]["source_id"])})
    input_files_exist = all((V9_DIR / d["input_file"]).is_file() for d in ok_docs)
    input_hashes_match = all(_sha(V9_DIR / d["input_file"]) == d.get("input_sha256") for d in ok_docs)

    slots = alloc["slots"]
    planned_families = int(alloc["planned_family_slots"])
    strata_quota: dict[str, int] = {}
    for s in slots:
        strata_quota[s["coverage_dimension"]] = strata_quota.get(s["coverage_dimension"], 0) + 1
    auth_families = int(alloc.get("actual_assigned_families", 0))
    auth_questions = int(alloc.get("actual_authored_questions", 0))
    assigned_slots = [s for s in slots if s.get("status") != "unassigned" or s.get("scenario_family_id") or s.get("question_ids")]

    # frame/roster structural verification
    frame_rows = frame.get("rows", [])
    planned_ids: list[str] = []
    frame_strata: dict[str, int] = {}
    for row in frame_rows:
        frame_strata[row["coverage_dimension"]] = frame_strata.get(row["coverage_dimension"], 0) + 1
        for i in (1, 2, 3):
            planned_ids.append(f"{row['family']}-{i:02d}")
    conflict_rows = [r for r in frame_rows if r["coverage_dimension"] == "confirmed_same_scope_conflict"]
    candidate_pairs = {
        c["candidate_group_id"]: [c["source_a"]["source_id"], c["source_b"]["source_id"]]
        for c in candidates.get("candidates", [])
    }
    conflict_bindings_ok = len(conflict_rows) == 4
    for r in conflict_rows:
        cid = r.get("true_conflict_group_id")
        if cid not in candidate_pairs or r.get("candidate_sources") != candidate_pairs[cid]:
            conflict_bindings_ok = False
        if r.get("model_assisted_review_confirmed") is not True or r.get("human_clinical_confirmed") is not False:
            conflict_bindings_ok = False
    if set(r.get("true_conflict_group_id") for r in conflict_rows) != {"N1", "N2", "N3", "N4"}:
        conflict_bindings_ok = False

    prereg_hashes_ok = (
        prereg.get("provenance", {}).get("v9_manifest_sha256") == _sha(V9_MANIFEST)
        and prereg.get("provenance", {}).get("v9_time_view_sha256") == _sha(V9_TIME_VIEW)
        and prereg.get("provenance", {}).get("v9_freeze_sha256") == _sha(V9_FREEZE)
        and prereg.get("provenance", {}).get("frame_sha256") == _sha(FRAME)
        and prereg.get("provenance", {}).get("roster_sha256") == _sha(ROSTER)
        and prereg.get("provenance", {}).get("exposure_lock_sha256") == _sha(EXPOSURE_LOCK)
    )
    lock_hashes_ok = (
        lock.get("provenance", {}).get("v9_manifest_sha256") == _sha(V9_MANIFEST)
        and lock.get("provenance", {}).get("v9_time_view_sha256") == _sha(V9_TIME_VIEW)
        and lock.get("provenance", {}).get("v9_freeze_sha256") == _sha(V9_FREEZE)
        and lock.get("provenance", {}).get("frame_sha256") == _sha(FRAME)
        and lock.get("provenance", {}).get("roster_sha256") == _sha(ROSTER)
    )

    checks = {
        "v9_corpus_time_view_data_frozen": (
            freeze.get("status") == "corpus_time_view_data_frozen_pending_human_freeze_approval_and_clinical_statistical_signoffs"
            and freeze.get("distinct_ok_documents") == 82
            and freeze.get("time_view_documents") == 82
            and freeze.get("time_view_unknown_year_count") == 0
            and freeze.get("corpus_manifest_sha256") == _sha(V9_MANIFEST)
            and freeze.get("time_view_sha256") == _sha(V9_TIME_VIEW)
            and freeze.get("canonical_modified") is False
            and distinct_ok == 82
            and len(ok_docs) == 82
            and set(conflict_source_ids).issubset(manifest_ids)
            and time_view.get("time_view_documents") == 82
            and time_view.get("unknown_year_count") == 0
            and input_files_exist
            and input_hashes_match
        ),
        "v9_upstream_v8_hashes_preserved": (
            freeze.get("canonical_v8_manifest_sha256_preserved") == _sha(V8_MANIFEST)
            and freeze.get("canonical_v8_time_view_sha256_preserved") == _sha(V8_TIME_VIEW)
            and freeze.get("canonical_v8_freeze_sha256_preserved") == _sha(V8_FREEZE)
            and len([d for d in v8_manifest.get("documents", []) if d.get("status") == "ok"]) == 74
            and v8_time_view.get("time_view_documents") == 74
            and v8_freeze.get("distinct_ok_documents") == 74
        ),
        "v9_frame_predeclared_60_families": (
            frame.get("family_count") == 60
            and len(frame_rows) == 60
            and len({r["family"] for r in frame_rows}) == 60
            and len(planned_ids) == 180
            and len(set(planned_ids)) == 180
            and roster.get("slot_count") == 60
            and roster.get("planned_variant_count") == 180
            and dict(sorted(frame_strata.items())) == dict(sorted(strata_quota.items()))
        ),
        "v9_conflict_slots_bound_n1_n4": (
            conflict_bindings_ok
            and roster.get("bound_conflict_group_count") == 4
            and roster.get("model_assisted_confirmed_conflict_group_count") == 4
            and roster.get("pending_human_confirmation_conflict_slot_count") == 4
            and roster.get("human_confirmed_conflict_group_count") == 0
            and roster.get("eligible_conflict_group_count") == 0
        ),
        "v9_exposure_lock_structural": (
            str(lock.get("status", "")).startswith("frame_structurally_locked")
            and lock.get("locked_structural") is True
            and all(lock.get("checks", {}).values())
            and not lock.get("diagnostics")
            and lock.get("conflict_pair_source_overlap_with_development_exposure", {}).get("count") == 0
            and lock.get("planned_question_id_count") == 180
            and lock.get("conflict_slots_bound") == 4
            and lock_hashes_ok
        ),
        "v9_preregistration_draft_recorded": (
            prereg.get("status") == "preregistration_v9_technical_questions_and_gold_frozen_pending_human_confirmation_and_signoffs"
            and len(prereg.get("conflict_groups", [])) == 4
            and {g["candidate_group_id"] for g in prereg.get("conflict_groups", [])} == {"N1", "N2", "N3", "N4"}
            and prereg.get("hidden_execution_allowed") is False
            and prereg.get("gates", {}).get("hidden_execution_allowed") is False
            and prereg_hashes_ok
        ),
        "v9_independent_human_conflict_confirmation": prereg.get("gates", {}).get("independent_human_clinical_confirmation") is True,
        "v9_human_freeze_approval_recorded": prereg.get("gates", {}).get("human_freeze_approval_recorded") is True,
        "v9_clinical_statistical_signoffs": prereg.get("gates", {}).get("clinical_signoff") is True and prereg.get("gates", {}).get("statistical_signoff") is True,
        "v9_new_source_automated_pre_review_complete": (
            source_pre_review.get("status") == "automated_source_pre_review_complete_8_sources_pending_independent_human_clinical_license_signoff"
            and source_pre_review.get("source_count") == 8
            and {r.get("source_id") for r in source_pre_review.get("records", [])} == set(conflict_source_ids)
        ),
        "v9_human_review_packet_ready": (
            human_packet.get("status") == "human_review_packet_ready_pending_independent_human_signatures"
            and len(human_packet.get("items", [])) == 5
            and human_packet.get("independent_human_signoffs_recorded") is False
        ),
        "v9_statistical_planning_packet_ready": (
            stats_packet.get("status") == "statistical_planning_packet_ready_pending_signed_resource_limits_and_scenario_grid"
            and stats_packet.get("confirmed_N") is None
            and stats_packet.get("hidden_execution_allowed") is False
        ),
        "v9_new_source_clinical_license_review_recorded": prereg.get("gates", {}).get("new_source_clinical_license_review_recorded") is True,
        "v9_exposure_text_key_collision_check_completed": prereg.get("gates", {}).get("exposure_text_key_collision_check_completed") is True,
        "hidden_allocation_filled": auth_families >= planned_families and auth_questions > 0 and bool(slots) and all(s.get("status") != "unassigned" for s in slots),
        "external_hidden_authoring_submission_present": authoring.get("status") == "all_60_families_180_questions_validated_for_independent_review" and authoring.get("authored_question_count") == 180,
        "hidden_gold_frozen": gold_freeze.get("gold_frozen") is True and FROZEN_GOLD.is_file(),
        "confirmed_N_and_scenario_grid_ready": sizing.get("confirmed_N") is not None and bool(sizing.get("scenario_grid_approved")) and bool(sizing.get("signed_resource_limits")),
        "v9_hidden_execution_gate_open": bool(freeze.get("hidden_execution_allowed")) and bool(alloc.get("gold_frozen")),
    }
    data_level_keys = {
        "v9_corpus_time_view_data_frozen",
        "v9_upstream_v8_hashes_preserved",
        "v9_frame_predeclared_60_families",
        "v9_conflict_slots_bound_n1_n4",
        "v9_exposure_lock_structural",
        "v9_preregistration_draft_recorded",
    }
    data_freeze_and_lock_ready = all(checks[k] for k in data_level_keys)
    review_readiness_ready = all(checks[k] for k in ("v9_new_source_automated_pre_review_complete", "v9_human_review_packet_ready", "v9_statistical_planning_packet_ready"))

    blockers: list[str] = []
    if not checks["v9_corpus_time_view_data_frozen"]:
        blockers.append("v9 corpus/time-view data freeze missing, hash-mismatched or incomplete (expected 82 ok docs, 8 new N1-N4 sources)")
    if not checks["v9_frame_predeclared_60_families"]:
        blockers.append("v9 candidate frame/roster predeclaration incomplete or strata mismatch")
    if not checks["v9_conflict_slots_bound_n1_n4"]:
        blockers.append("v9 conflict slots are not correctly bound to N1-N4 bilateral source pairs")
    if not checks["v9_exposure_lock_structural"]:
        blockers.append("v9 structural exposure lock invalid or conflict-pair exposure overlap present")
    if not checks["v9_preregistration_draft_recorded"]:
        blockers.append("v9 preregistration draft missing/incomplete or hash binding mismatch")
    if not checks["v9_independent_human_conflict_confirmation"]:
        blockers.append("N1-N4 conflict groups are model-assisted-confirmed only; independent human clinical confirmation/signoff absent (human review packet ready: eval/reports/hidden-v9-human-review-packet.json)")
    if not checks["v9_human_freeze_approval_recorded"]:
        blockers.append("v9 corpus/time-view data freeze lacks independent human freeze approval (human review packet ready)")
    if not checks["v9_clinical_statistical_signoffs"]:
        blockers.append("v9 clinical/statistical signoffs absent; confirmed_N=None and scenario grid/resource limits unsigned (statistical planning packet ready: eval/reports/hidden-v9-statistical-planning-packet.json)")
    if not checks["v9_new_source_clinical_license_review_recorded"]:
        if source_pre_review.get("status") == "automated_source_pre_review_complete_8_sources_pending_independent_human_clinical_license_signoff":
            blockers.append("8 new N1-N4 source documents automated clinical/license pre-review complete; independent human clinical/license signoff not recorded (pre-review: eval/reports/hidden-v9-new-source-clinical-license-pre-review.json)")
        else:
            blockers.append("independent clinical/license review of the 8 new N1-N4 source documents is not recorded")
    if not checks["v9_exposure_text_key_collision_check_completed"]:
        blockers.append("exposure-aware text-key collision check is pending hidden question authoring")
    if not checks["hidden_allocation_filled"]:
        blockers.append(
            f"hidden allocation record unfilled: {auth_families}/{planned_families} assigned, allocation actual_authored_questions={auth_questions}; "
            f"v9 technical authoring report holds {authoring.get('authored_question_count', 0)}/180 questions"
        )
    if not checks["external_hidden_authoring_submission_present"]:
        blockers.append(f"external hidden authoring submission absent: {authoring.get('authored_question_count', 0)}/180 questions validated")
    if not checks["hidden_gold_frozen"]:
        blockers.append(f"hidden gold is not frozen (v9 gold freeze gate status: {gold_freeze.get('status', 'not_available')})")
    if not checks["confirmed_N_and_scenario_grid_ready"]:
        blockers.append(f"confirmed_N={sizing.get('confirmed_N')}, signed_resource_limits={sizing.get('signed_resource_limits')}, scenario_grid_approved={sizing.get('scenario_grid_approved')}")
    if not checks["v9_hidden_execution_gate_open"]:
        blockers.append("hidden execution is not allowed")

    ready = all(checks.values())
    status = "blocked_pre_hidden_set"
    next_actions = [
        "obtain independent human clinical confirmation/signoff for the 4 N1-N4 conflict groups and independent human freeze approval for the v9 corpus/time-view data freeze",
        "complete independent clinical/license review for the 8 new N1-N4 source documents",
        "author 60 hidden families x 3 variants (180 questions) via an independent external custodian and complete independent double review, arbitration and gold freeze",
        "complete the exposure-aware text-key collision check after hidden question authoring",
        "obtain clinical/statistical signoffs, confirmed_N, signed_resource_limits and scenario_grid_approved under the v7/v9 interpretation rule",
        "freeze hidden roster/gold and the final v9 preregistration record before any hidden execution",
    ]
    result = {
        "schema_version": SCHEMA,
        "scope": "read_only_v9_preflight_no_hidden_questions_no_gold_inference_no_execution",
        "status": status,
        "readiness": {
            "checks": checks,
            "data_freeze_and_structural_lock_complete": data_freeze_and_lock_ready,
            "review_readiness_packets_complete": review_readiness_ready,
            "review_readiness_packets_complete": review_readiness_ready,
            "ready_to_freeze_hidden_set_preregistration": ready,
            "blockers": blockers,
        },
        "corpus_time_view": {
            "version": freeze.get("version"),
            "status": freeze.get("status"),
            "distinct_ok_documents": distinct_ok,
            "baseline_v8_documents": freeze.get("baseline_v8_documents"),
            "new_conflict_source_documents": freeze.get("new_conflict_source_documents"),
            "time_view_documents": freeze.get("time_view_documents"),
            "time_view_unknown_year_count": freeze.get("time_view_unknown_year_count"),
            "conflict_source_ids": conflict_source_ids,
            "manifest_sha256": _sha(V9_MANIFEST),
            "time_view_sha256": _sha(V9_TIME_VIEW),
            "freeze_sha256": _sha(V9_FREEZE),
            "human_freeze_approval_recorded": freeze.get("human_freeze_approval_recorded"),
            "clinical_signoff": freeze.get("clinical_signoff"),
            "statistical_signoff": freeze.get("statistical_signoff"),
            "canonical_modified": freeze.get("canonical_modified"),
            "manifest_status_counts": status_counts,
        },
        "conflict_bindings": {
            "conflict_slots_bound": len(conflict_rows),
            "bindings": {
                r["allocation_slot_id"]: {
                    "candidate_group_id": r.get("true_conflict_group_id"),
                    "sources": r.get("candidate_sources"),
                    "model_assisted_review_confirmed": r.get("model_assisted_review_confirmed"),
                    "human_clinical_confirmed": r.get("human_clinical_confirmed"),
                }
                for r in conflict_rows
            },
            "review_status": result.get("status"),
            "independent_human_clinical_signoff": result.get("independent_human_clinical_signoff"),
        },
        "frame_and_exposure_lock": {
            "frame_status": frame.get("status"),
            "family_count": frame.get("family_count"),
            "planned_question_count": frame.get("planned_question_count"),
            "distinct_candidate_documents": frame.get("distinct_candidate_documents"),
            "frame_sha256": _sha(FRAME),
            "roster_sha256": _sha(ROSTER),
            "roster_status": roster.get("status"),
            "exposure_lock_status": lock.get("status"),
            "locked_structural": lock.get("locked_structural"),
            "lock_digest": lock.get("lock_digest"),
            "conflict_pair_source_overlap_with_development_exposure": lock.get("conflict_pair_source_overlap_with_development_exposure"),
            "text_key_collision_check_status": lock.get("text_key_collision_check_status"),
            "exposure_lock_sha256": _sha(EXPOSURE_LOCK),
        },
        "preregistration": {
            "status": prereg.get("status"),
            "protocol_version": prereg.get("protocol_version"),
            "sha256": _sha(PREREG),
            "gates": prereg.get("gates"),
            "required_before_hidden_execution": prereg.get("required_before_hidden_execution"),
        },
        "hidden_allocation": {
            "status": alloc.get("status"),
            "planned_family_slots": planned_families,
            "planned_variants_per_family": alloc.get("planned_variants_per_family"),
            "actual_assigned_families": auth_families,
            "actual_authored_questions": auth_questions,
            "gold_frozen": bool(alloc.get("gold_frozen")),
            "assigned_slot_count": len(assigned_slots),
            "path": str(V9_ALLOCATION.relative_to(REPO_ROOT)) if V9_ALLOCATION.is_file() else str(HIDDEN_ALLOCATION.relative_to(REPO_ROOT)),
        },
        "upstream_progress": {
            "supplementary_gold_v2_candidate_status": gold_v2.get("status"),
            "supplementary_gold_v2_candidate_family_count": gold_v2.get("family_count"),
            "supplementary_gold_v2_candidate_question_count": gold_v2.get("question_count"),
            "hidden_authoring_validation_status": authoring.get("status"),
            "hidden_authoring_validated_question_count": authoring.get("authored_question_count"),
            "hidden_gold_freeze_status": gold_freeze.get("status"),
            "hidden_gold_frozen": gold_freeze.get("gold_frozen"),
            "hidden_gold_freeze_required_fields": gold_freeze.get("required_review_fields"),
            "hidden_gold_technical_signoff": gold_freeze.get("technical_gold_quality_signoff"),
            "hidden_gold_frozen_path": gold_freeze.get("frozen_gold_path"),
            "hidden_gold_frozen_sha256": gold_freeze.get("frozen_gold_sha256"),
            "new_source_pre_review_status": source_pre_review.get("status"),
            "human_review_packet_status": human_packet.get("status"),
            "statistical_planning_packet_status": stats_packet.get("status"),
        },
        "statistical_planning": {
            "confirmed_N": sizing.get("confirmed_N"),
            "signed_resource_limits": sizing.get("signed_resource_limits"),
            "scenario_grid_approved": sizing.get("scenario_grid_approved"),
            "scope": sizing.get("scope"),
        },
        "decision": {
            "status": status,
            "hidden_execution_allowed": False,
            "confirmed_N": sizing.get("confirmed_N"),
            "hidden_questions_authored": 0,
            "data_freeze_and_structural_lock_complete": data_freeze_and_lock_ready,
            "review_readiness_packets_complete": review_readiness_ready,
            "model_assisted_confirmed_conflict_groups": result.get("confirmed_true_conflict_count"),
            "new_conflict_sources_in_v9_corpus": len(conflict_source_ids),
            "next_required_actions": next_actions,
        },
        "provenance": {
            "v9_manifest_sha256": _sha(V9_MANIFEST),
            "v9_time_view_sha256": _sha(V9_TIME_VIEW),
            "v9_freeze_sha256": _sha(V9_FREEZE),
            "frame_sha256": _sha(FRAME),
            "roster_sha256": _sha(ROSTER),
            "exposure_lock_sha256": _sha(EXPOSURE_LOCK),
            "preregistration_sha256": _sha(PREREG),
            "candidates_sha256": _sha(CANDIDATES),
            "candidate_result_sha256": _sha(CANDIDATE_RESULT),
            "hidden_authoring_validation_sha256": _sha(AUTHORING_VALIDATION) if AUTHORING_VALIDATION.is_file() else None,
            "hidden_gold_freeze_sha256": _sha(GOLD_FREEZE) if GOLD_FREEZE.is_file() else None,
            "hidden_gold_frozen_sha256": _sha(FROZEN_GOLD) if FROZEN_GOLD.is_file() else None,
            "v9_new_source_pre_review_sha256": _sha(SOURCE_PRE_REVIEW) if SOURCE_PRE_REVIEW.is_file() else None,
            "v9_human_review_packet_sha256": _sha(HUMAN_PACKET) if HUMAN_PACKET.is_file() else None,
            "v9_statistical_planning_packet_sha256": _sha(STATS_PACKET) if STATS_PACKET.is_file() else None,
            "v9_allocation_sha256": _sha(V9_ALLOCATION) if V9_ALLOCATION.is_file() else None,
            "canonical_v8_hidden_allocation_sha256": _sha(HIDDEN_ALLOCATION),
            "sizing_sha256": _sha(SIZING),
        },
    }
    return result


def render_readme(r: dict[str, Any]) -> str:
    c = r["corpus_time_view"]
    lines = [
        "# PACE-RAG v9 隐藏集 preregistration 预检",
        "",
        f"**状态：** `{r['status']}`。只读预检；不创建隐藏题、不推断 gold、不授权隐藏执行。",
        "",
        f"- 数据冻结/结构锁定已完成：`{str(r['readiness']['data_freeze_and_structural_lock_complete']).lower()}`；可冻结隐藏集预注册：`{str(r['readiness']['ready_to_freeze_hidden_set_preregistration']).lower()}`",
        f"- `hidden_execution_allowed=false`、`confirmed_N=null`、`gold_frozen=false`",
        "",
        "## 就绪矩阵",
        "",
        "| 检查 | 结果 |",
        "|---|---|",
    ]
    for k, v in r["readiness"]["checks"].items():
        lines.append(f"| `{k}` | `{v}` |")
    lines += [
        "",
        "## v9 语料与时间视图",
        "",
        f"- 可用文档：{c['distinct_ok_documents']}（v8 基线 {c['baseline_v8_documents']} + N1–N4 新来源 {c['new_conflict_source_documents']}）；时间视图 {c['time_view_documents']}；未知年份 {c['time_view_unknown_year_count']}",
        f"- 数据冻结状态：`{c['status']}`；人类冻结批准：`{c['human_freeze_approval_recorded']}`；临床/统计签核：`{c['clinical_signoff']}`/`{c['statistical_signoff']}`",
        f"- 新冲突来源：`{c['conflict_source_ids']}`",
        f"- Manifest SHA256：`{c['manifest_sha256']}`；Time-view SHA256：`{c['time_view_sha256']}`",
        "",
        "## N1–N4 冲突槽绑定",
        "",
    ]
    for slot, item in r["conflict_bindings"]["bindings"].items():
        lines.append(f"- `{slot}` ← {item['candidate_group_id']}：{item['sources']}（model-assisted={item['model_assisted_review_confirmed']}；human={item['human_clinical_confirmed']}）")
    lines += [
        "",
        "## 隐藏框与暴露锁",
        "",
        f"- 预声明 60 族 / {r['frame_and_exposure_lock']['planned_question_count']} 计划题；候选来源 {r['frame_and_exposure_lock']['distinct_candidate_documents']} 篇",
        f"- 暴露锁：`{r['frame_and_exposure_lock']['exposure_lock_status']}`；`locked_structural={r['frame_and_exposure_lock']['locked_structural']}`；冲突来源暴露重叠 {r['frame_and_exposure_lock']['conflict_pair_source_overlap_with_development_exposure']['count']}",
        f"- 锁摘要：`{r['frame_and_exposure_lock']['lock_digest']}`",
        "",
        "## 预注册草稿",
        "",
        f"- 状态：`{r['preregistration']['status']}`；文件 `eval/reports/hidden-set-preregistration-v9.json/.md`",
        f"- 预注册 SHA256：`{r['preregistration']['sha256']}`",
        "",
        "## 复核准备包",
        "",
        f"- 来源自动预审：`{r.get('upstream_progress', {}).get('new_source_pre_review_status')}`",
        f"- 人类复核包：`{r.get('upstream_progress', {}).get('human_review_packet_status')}`",
        f"- 统计规划包：`{r.get('upstream_progress', {}).get('statistical_planning_packet_status')}`",
        "",
        "## 阻塞",
        "",
    ]
    lines += [f"- {b}" for b in r["readiness"]["blockers"]]
    lines += ["", "## 下一步", ""]
    lines += [f"- {a}" for a in r["decision"]["next_required_actions"]]
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    result = build()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "preflight.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (args.out_dir / "README.md").write_text(render_readme(result), encoding="utf-8")
    (args.out_dir / "provenance.json").write_text(json.dumps(result["provenance"], ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "data_freeze_and_lock": result["decision"]["data_freeze_and_structural_lock_complete"], "ready": result["readiness"]["ready_to_freeze_hidden_set_preregistration"], "blockers": len(result["readiness"]["blockers"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

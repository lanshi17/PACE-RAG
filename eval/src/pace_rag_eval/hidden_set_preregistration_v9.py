"""Record the v9 preregistration draft for the N1-N4 conflict expansion.

This is a preregistration draft with bound N1-N4 source pairs and locked
structural frame/roster hashes. It is not a human clinical confirmation,
not a statistical/clinical signoff, does not author hidden questions or gold,
and does not open hidden execution.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
V9_DIR = EVAL_DIR / "src/benchmark/data/corpus_expansion_v2"
V9_MANIFEST = V9_DIR / "corpus_manifest.json"
V9_TIME_VIEW = V9_DIR / "time_view_v9.json"
V9_FREEZE = V9_DIR / "freeze_v9.json"
FRAME = R / "hidden-candidate-frame-v9.json"
ROSTER = R / "hidden-roster-predeclaration-v9.json"
EXPOSURE_LOCK = R / "hidden-candidate-frame-exposure-lock-v9.json"
CANDIDATES = R / "development-pilot-true-conflict-v2-candidates.json"
CANDIDATE_RESULT = R / "development-pilot-true-conflict-v2-candidates-clinical-review-result.json"
ALLOCATION = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_allocation.json"
V9_ALLOCATION = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_v9_allocation.json"
AUTHORING_VALIDATION = R / "hidden-authoring-validation-v9.json"
GOLD_FREEZE = R / "hidden-gold-freeze-v9.json"
FROZEN_GOLD = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_v9_gold_frozen.json"
OUT_JSON = R / "hidden-set-preregistration-v9.json"
OUT_MD = R / "hidden-set-preregistration-v9.md"
SCHEMA = "pace-hidden-set-preregistration-v9-draft"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _verify_hashes() -> dict[str, str]:
    freeze = _read(V9_FREEZE)
    if freeze.get("corpus_manifest_sha256") != _sha(V9_MANIFEST):
        raise ValueError("v9 manifest hash does not match freeze")
    if freeze.get("time_view_sha256") != _sha(V9_TIME_VIEW):
        raise ValueError("v9 time-view hash does not match freeze")
    return {
        "v9_manifest_sha256": _sha(V9_MANIFEST),
        "v9_time_view_sha256": _sha(V9_TIME_VIEW),
        "v9_freeze_sha256": _sha(V9_FREEZE),
    }


def build() -> dict[str, Any]:
    manifest = _read(V9_MANIFEST)
    time_view = _read(V9_TIME_VIEW)
    freeze = _read(V9_FREEZE)
    frame = _read(FRAME)
    roster = _read(ROSTER)
    lock = _read(EXPOSURE_LOCK)
    candidates = _read(CANDIDATES)
    result = _read(CANDIDATE_RESULT)
    alloc = _read(V9_ALLOCATION) if V9_ALLOCATION.is_file() else _read(ALLOCATION)
    authoring = _read(AUTHORING_VALIDATION) if AUTHORING_VALIDATION.is_file() else {}
    gold_freeze = _read(GOLD_FREEZE) if GOLD_FREEZE.is_file() else {}
    hashes = _verify_hashes()
    if freeze.get("distinct_ok_documents") != 82 or time_view.get("time_view_documents") != 82:
        raise ValueError("v9 corpus/time-view doc count mismatch")
    if frame.get("family_count") != 60 or roster.get("slot_count") != 60:
        raise ValueError("v9 frame/roster must have 60 slots")
    if lock.get("schema_version") != "pace-hidden-candidate-frame-exposure-lock-v9" or not lock.get("locked_structural"):
        raise ValueError("v9 exposure lock is not structurally locked")
    if lock.get("conflict_pair_source_overlap_with_development_exposure", {}).get("count") != 0:
        raise ValueError("N1-N4 conflict source overlaps development exposure")
    if result.get("confirmed_true_conflict_count") != 4 or set(result.get("dispositions", {}).values()) != {"confirmed_true_conflict"}:
        raise ValueError("N1-N4 result is not 4 model-assisted confirmed")
    candidate_by_id = {c["candidate_group_id"]: c for c in candidates["candidates"]}
    bindings = frame.get("conflict_group_bindings", {})
    if len(bindings) != 4:
        raise ValueError("v9 frame must bind 4 conflict slots")
    conflict_entries = []
    for slot_id, mapping in sorted(bindings.items()):
        cid = mapping["candidate_group_id"]
        cand = candidate_by_id[cid]
        pair = mapping["sources"]
        expected_pair = [cand["source_a"]["source_id"], cand["source_b"]["source_id"]]
        if pair != expected_pair:
            raise ValueError(f"binding source mismatch for {cid}")
        if mapping.get("human_clinical_confirmed") is not False:
            raise ValueError(f"human clinical confirmation must remain false for {cid}")
        conflict_entries.append({
            "candidate_group_id": cid,
            "allocation_slot_id": slot_id,
            "source_a": pair[0],
            "source_b": pair[1],
            "shared_scope": cand.get("shared_scope"),
            "disposition": result["dispositions"][cid],
            "model_assisted_review_confirmed": True,
            "independent_human_clinical_signoff": False,
            "candidate_review_result_status": result.get("status"),
        })
    strata_counts = frame.get("strata_counts", {})
    quota: dict[str, int] = {}
    for s in alloc["slots"]:
        quota[s["coverage_dimension"]] = quota.get(s["coverage_dimension"], 0) + 1
    if strata_counts != dict(sorted(quota.items())):
        raise ValueError("preregistration strata do not match hidden allocation quotas")
    authoring_ok = authoring.get("status") == "all_60_families_180_questions_validated_for_independent_review" and authoring.get("authored_question_count") == 180
    gold_ok = bool(gold_freeze.get("gold_frozen")) and FROZEN_GOLD.is_file()
    gates = {
        "hidden_execution_allowed": False,
        "gold_frozen": gold_ok,
        "confirmed_N": None,
        "hidden_questions_authored": authoring.get("authored_question_count", 0) if authoring_ok else 0,
        "hidden_families_authored": authoring.get("authored_family_count", 0) if authoring_ok else 0,
        "hidden_allocation_filled": bool(alloc.get("actual_assigned_families", 0) >= 60 and alloc.get("actual_authored_questions", 0) >= 180 and alloc.get("gold_frozen") is True),
        "independent_human_clinical_confirmation": False,
        "human_freeze_approval_recorded": False,
        "clinical_signoff": False,
        "statistical_signoff": False,
        "new_source_clinical_license_review_recorded": False,
        "exposure_text_key_collision_check_completed": bool(authoring_ok and authoring.get("checks", {}).get("no_exposure_text_key_collisions") and authoring.get("checks", {}).get("no_within_hidden_duplicate_texts")),
    }
    return {
        "schema_version": SCHEMA,
        "scope": "v9_preregistration_with_technical_questions_and_frozen_gold_pending_human_confirmation_and_signoffs",
        "status": "preregistration_v9_technical_questions_and_gold_frozen_pending_human_confirmation_and_signoffs",
        "protocol_version": "v9-draft",
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "corpus_time_view": {
            "version": freeze.get("version"),
            "freeze_status": freeze.get("status"),
            "data_frozen": True,
            "distinct_ok_documents": freeze.get("distinct_ok_documents"),
            "time_view_documents": freeze.get("time_view_documents"),
            "new_conflict_source_documents": freeze.get("new_conflict_source_documents"),
            "new_conflict_source_ids": freeze.get("new_conflict_source_ids"),
            "time_view_unknown_year_count": freeze.get("time_view_unknown_year_count"),
            "hashes": hashes,
            "human_freeze_approval_recorded": False,
            "clinical_signoff": False,
            "statistical_signoff": False,
            "canonical_modified": False,
        },
        "conflict_groups": conflict_entries,
        "hidden_frame": {
            "schema_version": frame.get("schema_version"),
            "status": frame.get("status"),
            "family_count": frame.get("family_count"),
            "planned_question_count": frame.get("planned_question_count"),
            "distinct_candidate_documents": frame.get("distinct_candidate_documents"),
            "strata_counts": strata_counts,
            "planned_question_ids_sha256": frame.get("planned_question_ids_sha256"),
            "frame_sha256": _sha(FRAME),
            "roster_sha256": _sha(ROSTER),
            "bound_conflict_group_count": roster.get("bound_conflict_group_count"),
            "model_assisted_confirmed_conflict_group_count": roster.get("model_assisted_confirmed_conflict_group_count"),
            "human_confirmed_conflict_group_count": roster.get("human_confirmed_conflict_group_count"),
            "eligible_conflict_group_count": roster.get("eligible_conflict_group_count"),
            "pending_human_confirmation_conflict_slot_count": roster.get("pending_human_confirmation_conflict_slot_count"),
        },
        "exposure_lock": {
            "schema_version": lock.get("schema_version"),
            "status": lock.get("status"),
            "locked_structural": lock.get("locked_structural"),
            "lock_digest": lock.get("lock_digest"),
            "text_key_collision_check_status": lock.get("text_key_collision_check_status"),
            "conflict_pair_source_overlap_with_development_exposure": lock.get("conflict_pair_source_overlap_with_development_exposure"),
            "checks": lock.get("checks"),
            "exposure_registry": lock.get("exposure_registry"),
            "lock_sha256": _sha(EXPOSURE_LOCK),
        },
        "allocation": {
            "planned_family_slots": alloc.get("planned_family_slots"),
            "planned_variants_per_family": alloc.get("planned_variants_per_family"),
            "actual_assigned_families": alloc.get("actual_assigned_families"),
            "actual_authored_questions": alloc.get("actual_authored_questions"),
            "gold_frozen": bool(alloc.get("gold_frozen")),
        },
        "gates": gates,
        "gold_freeze": {
            "status": gold_freeze.get("status"),
            "gold_frozen": gold_ok,
            "frozen_gold_path": gold_freeze.get("frozen_gold_path"),
            "frozen_gold_sha256": gold_freeze.get("frozen_gold_sha256"),
            "technical_gold_quality_signoff": gold_freeze.get("technical_gold_quality_signoff"),
            "independent_human_clinical_signoff": gold_freeze.get("independent_human_clinical_signoff"),
            "report_sha256": _sha(GOLD_FREEZE) if GOLD_FREEZE.is_file() else None,
        },
        "authoring_validation": {
            "status": authoring.get("status"),
            "authored_family_count": authoring.get("authored_family_count", 0),
            "authored_question_count": authoring.get("authored_question_count", 0),
            "report_sha256": _sha(AUTHORING_VALIDATION) if AUTHORING_VALIDATION.is_file() else None,
        },
        "required_before_hidden_execution": [
            "independent human clinical confirmation/signoff of N1-N4 conflict dispositions and the 180 question/gold set",
            "independent human freeze approval of v9 corpus/time-view data freeze",
            "independent clinical/license review of the 8 new N1-N4 source documents",
            "fill/finalize hidden allocation with the 60 v9 families and 180 question IDs",
            "clinical/statistical signoffs, confirmed_N, signed_resource_limits and scenario_grid_approved",
            "freeze hidden roster/gold allocation record before any hidden execution",
        ],
        "hidden_execution_allowed": False,
        "gold_frozen": False,
        "provenance": {
            **hashes,
            "candidates_sha256": _sha(CANDIDATES),
            "candidate_result_sha256": _sha(CANDIDATE_RESULT),
            "frame_sha256": _sha(FRAME),
            "roster_sha256": _sha(ROSTER),
            "exposure_lock_sha256": _sha(EXPOSURE_LOCK),
            "allocation_v9_sha256": _sha(V9_ALLOCATION) if V9_ALLOCATION.is_file() else None,
            "canonical_v8_allocation_sha256": _sha(ALLOCATION),
            "authoring_validation_sha256": _sha(AUTHORING_VALIDATION) if AUTHORING_VALIDATION.is_file() else None,
            "gold_freeze_report_sha256": _sha(GOLD_FREEZE) if GOLD_FREEZE.is_file() else None,
            "frozen_gold_sha256": _sha(FROZEN_GOLD) if FROZEN_GOLD.is_file() else None,
        },
    }


def render_md(r: dict[str, Any]) -> str:
    c = r["corpus_time_view"]
    lines = [
        "# v9 隐藏集预注册草稿（N1–N4）",
        "",
        f"**状态：** `{r['status']}`。技术题面与 gold 已冻结；`hidden_execution_allowed=false`、`confirmed_N=null`、独立人类临床签核=false。",
        "",
        "## 语料与时间视图",
        "",
        f"- 版本：`{c['version']}`；数据冻结：`{c['data_frozen']}`；状态：`{c['freeze_status']}`",
        f"- 可用文档 {c['distinct_ok_documents']}（v8 基线 74 + N1–N4 新来源 {c['new_conflict_source_documents']}）；时间视图 {c['time_view_documents']}；未知年份 {c['time_view_unknown_year_count']}",
        f"- Manifest SHA256：`{c['hashes']['v9_manifest_sha256']}`",
        f"- Time-view SHA256：`{c['hashes']['v9_time_view_sha256']}`",
        f"- 人类冻结批准：`{c['human_freeze_approval_recorded']}`；临床签核：`{c['clinical_signoff']}`；统计签核：`{c['statistical_signoff']}`",
        "",
        "## 冲突组绑定",
        "",
    ]
    for g in r["conflict_groups"]:
        lines.append(
            f"- **{g['candidate_group_id']}** → `{g['allocation_slot_id']}`：`{g['source_a']}` vs `{g['source_b']}`；"
            f"`{g['disposition']}`；model-assisted={g['model_assisted_review_confirmed']}；human={g['independent_human_clinical_signoff']}"
        )
    lines += [
        "",
        "## 隐藏框与暴露锁",
        "",
        f"- 60 族 / 180 计划题；候选来源文档 {r['hidden_frame']['distinct_candidate_documents']} 篇；冲突槽绑定 {r['hidden_frame']['bound_conflict_group_count']} 个，待人类确认 {r['hidden_frame']['pending_human_confirmation_conflict_slot_count']} 个",
        f"- 暴露锁结构状态：`{r['exposure_lock']['status']}`；`locked_structural={r['exposure_lock']['locked_structural']}`；锁摘要：`{r['exposure_lock']['lock_digest']}`",
        f"- 冲突来源与开发暴露重叠：`{r['exposure_lock']['conflict_pair_source_overlap_with_development_exposure']['count']}`；文本键碰撞检查：`{r['exposure_lock']['text_key_collision_check_status']}`",
        "",
        "## 当前门禁",
        "",
    ]
    for k, v in r["gates"].items():
        lines.append(f"- `{k}`: `{v}`")
    lines += ["", "## 隐藏执行前仍需", ""]
    lines += [f"- {x}" for x in r["required_before_hidden_execution"]]
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({"status": r["status"], "conflict_groups": len(r["conflict_groups"]), "hidden_execution_allowed": r["hidden_execution_allowed"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

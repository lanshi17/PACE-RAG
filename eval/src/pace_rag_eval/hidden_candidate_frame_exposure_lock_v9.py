"""Exposure-aware structural lock for the v9 hidden candidate frame.

Rebuilds the exposure-key registry from frozen development/supplementary
question texts, IDs, family IDs and template IDs; verifies the v9 60-slot
predeclared frame has no structural key collisions, its strata match the
hidden allocation quotas, its sources are in the v9 manifest and disjoint
within the hidden frame, and the four N1-N4 conflict pairs are bound to the
four conflict slots with no development-source exposure overlap.  Text-key
collision checking for hidden questions remains pending authoring; human
clinical confirmation of N1-N4 remains pending and this lock does not
authorize hidden execution.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from benchmark.datasets import normalize_question_text

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
R2 = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1"

FRAME = R / "hidden-candidate-frame-v9.json"
ROSTER = R / "hidden-roster-predeclaration-v9.json"
ALLOCATION = R2 / "hidden_allocation.json"
V9_MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v2/corpus_manifest.json"
V9_TIME_VIEW = EVAL_DIR / "src/benchmark/data/corpus_expansion_v2/time_view_v9.json"
V9_FREEZE = EVAL_DIR / "src/benchmark/data/corpus_expansion_v2/freeze_v9.json"
CANDIDATES = R / "development-pilot-true-conflict-v2-candidates.json"
CANDIDATE_RESULT = R / "development-pilot-true-conflict-v2-candidates-clinical-review-result.json"
AUTHORING_VALIDATION = R / "hidden-authoring-validation-v9.json"
EVIDENCE = R2 / "evidence_candidates.json"
DEV_FAMILIES = R2 / "dev_families.json"
DEV_GOLD = [
    R2 / "dev_pilot_gold_v1.json", R2 / "dev_pilot_gold_v2.json",
    R2 / "dev_pilot_supplementary_gold_v1.json",
]
DRAFT_FILES = [
    R / "development-pilot-supplementary-family-drafts-v1.json",
    R / "development-pilot-supplementary-resourced-drafts-v1.json",
    R / "development-pilot-supplementary-resourced-revisions-v1.json",
    R / "development-pilot-supplementary-resourced-revisions-v2.json",
    R / "development-pilot-supplementary-resourced-revisions-v2-fix.json",
    R / "development-pilot-cleared-gold-draft-v1.json",
    R / "development-pilot-supplementary-gold-draft-v1.json",
    R / "development-pilot-supplementary-gold-draft-v2.json",
    R / "development-pilot-supplementary-gold-draft-v2-fix.json",
    R / "development-pilot-supplementary-gold-draft-v2-fix2.json",
    R / "development-pilot-supplementary-gold-draft-v3.json",
    R / "development-pilot-supplementary-gold-draft-v3-fix.json",
    R / "development-pilot-supplementary-missing-source-drafts-v1.json",
]
OUT_LOCK = R / "hidden-candidate-frame-exposure-lock-v9.json"
OUT_MD = R / "hidden-candidate-frame-exposure-lock-v9.md"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _text_key(text: str) -> str:
    return "text:" + hashlib.sha256("".join(normalize_question_text(text).split()).encode()).hexdigest()


def _fingerprint(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def build_exposure() -> dict[str, Any]:
    keys: set[str] = set()
    source_ids: set[str] = set()
    text_count = 0
    ev = {r["evidence_id"]: r for r in _read(EVIDENCE)["records"]}
    dev = _read(DEV_FAMILIES)
    for f in dev["records"]:
        fid = f["scenario_family_id"]
        keys.add("family:" + fid)
        if f.get("clinical_template_id"):
            keys.add("template:" + f["clinical_template_id"])
        for eid in f.get("candidate_evidence_ids", []):
            src = ev.get(eid, {}).get("source_id")
            if src:
                source_ids.add(src)
        for v in f.get("variants", []):
            qid = v.get("draft_question_id")
            if qid:
                keys.add("id:" + qid)
            qtext = v.get("question")
            if qtext:
                knot = _text_key(qtext)
                if knot not in keys:
                    text_count += 1
                keys.add(knot)
    for path in DEV_GOLD + DRAFT_FILES:
        if not path.is_file():
            continue
        d = _read(path)
        for q in d.get("questions", []) or []:
            keys.add("family:" + q["family_id"])
            qid = q.get("draft_question_id")
            if qid:
                keys.add("id:" + qid)
            if q.get("question"):
                knot = _text_key(q["question"])
                if knot not in keys:
                    text_count += 1
                keys.add(knot)
            for s in q.get("source_evidence_ids", []):
                source_ids.add(s)
        fams = d.get("family_drafts") or d.get("families")
        if isinstance(fams, list):
            for f in fams:
                if isinstance(f, dict) and f.get("family_id"):
                    keys.add("family:" + f["family_id"])
                if isinstance(f, dict):
                    for s in f.get("source_evidence_ids", []):
                        source_ids.add(s)
                    if f.get("available_source_id"):
                        source_ids.add(f["available_source_id"])
                    for v in f.get("variants", []):
                        if v.get("question"):
                            knot = _text_key(v["question"])
                            if knot not in keys:
                                text_count += 1
                            keys.add(knot)
                        if v.get("draft_question_id"):
                            keys.add("id:" + v["draft_question_id"])
    return {
        "keys": keys,
        "exposed_source_ids": sorted(source_ids),
        "exposed_text_count": text_count,
        "keys_sha256": _fingerprint(sorted(keys)),
        "source_ids_sha256": _fingerprint(sorted(source_ids)),
    }


def _expected_conflict_pairs() -> dict[str, list[str]]:
    candidates = _read(CANDIDATES)
    review = _read(CANDIDATE_RESULT)
    if review.get("confirmed_true_conflict_count") != 4 or set(review.get("dispositions", {}).values()) != {"confirmed_true_conflict"}:
        raise ValueError("N1-N4 result is not 4 model-assisted confirmed")
    return {
        c["candidate_group_id"]: [c["source_a"]["source_id"], c["source_b"]["source_id"]]
        for c in candidates["candidates"]
    }


def build() -> dict[str, Any]:
    frame = _read(FRAME)
    roster = _read(ROSTER)
    alloc = _read(ALLOCATION)
    manifest = _read(V9_MANIFEST)
    freeze = _read(V9_FREEZE)
    exposure = build_exposure()
    authoring = _read(AUTHORING_VALIDATION) if AUTHORING_VALIDATION.is_file() else {}
    authoring_text_ok = (
        authoring.get("status") == "all_60_families_180_questions_validated_for_independent_review"
        and authoring.get("checks", {}).get("no_exposure_text_key_collisions") is True
        and authoring.get("checks", {}).get("no_within_hidden_duplicate_texts") is True
    )
    keys = exposure["keys"]
    exposed_sources = set(exposure["exposed_source_ids"])
    expected_pairs = _expected_conflict_pairs()
    ok_ids = {d["source_id"] for d in manifest["documents"] if d.get("status") == "ok"}
    rows = frame["rows"]

    quota: dict[str, int] = {}
    for s in alloc["slots"]:
        quota[s["coverage_dimension"]] = quota.get(s["coverage_dimension"], 0) + 1
    strata_counts: dict[str, int] = {}
    source_use: dict[str, list[str]] = {}
    diagnostics: list[str] = []
    conflict_source_use: dict[str, list[str]] = {}
    conflict_group_seen: dict[str, dict[str, Any]] = {}
    planned_ids: list[str] = []
    for r in rows:
        strata_counts[r["coverage_dimension"]] = strata_counts.get(r["coverage_dimension"], 0) + 1
        fid = r["family"]
        if ("family:" + fid) in keys:
            diagnostics.append(f"family key collision: {fid}")
        if ("id:" + r["allocation_slot_id"]) in keys:
            diagnostics.append(f"slot id collision: {r['allocation_slot_id']}")
        for i in (1, 2, 3):
            qid = f"{fid}-{i:02d}"
            planned_ids.append(qid)
            if ("id:" + qid) in keys:
                diagnostics.append(f"planned question id collision: {qid}")
        for s in r.get("candidate_sources", []):
            if s not in ok_ids:
                diagnostics.append(f"candidate source not in v9 ok manifest: {s}")
            source_use.setdefault(s, []).append(fid)
        if r["coverage_dimension"] == "confirmed_same_scope_conflict":
            cid = r.get("true_conflict_group_id")
            pair = r.get("candidate_sources", [])
            if len(pair) != 2 or len(set(pair)) != 2:
                diagnostics.append(f"conflict slot must carry 2 distinct sources: {r['allocation_slot_id']}")
            if cid not in expected_pairs:
                diagnostics.append(f"conflict slot group not N1-N4: {r['allocation_slot_id']} -> {cid}")
                continue
            if pair != expected_pairs[cid]:
                diagnostics.append(f"conflict slot source pair mismatch for {cid}: {pair}")
            if r.get("model_assisted_review_confirmed") is not True or r.get("human_clinical_confirmed") is True:
                diagnostics.append(f"conflict slot review status mismatch: {r['allocation_slot_id']}")
            if cid in conflict_group_seen:
                diagnostics.append(f"duplicate conflict group binding: {cid}")
            conflict_group_seen[cid] = r
            for s in pair:
                conflict_source_use.setdefault(s, []).append(r["allocation_slot_id"])
    reused = {s: fams for s, fams in source_use.items() if len(fams) > 1}
    for s, fams in reused.items():
        diagnostics.append(f"source reused across hidden families: {s} -> {fams}")
    if dict(sorted(strata_counts.items())) != dict(sorted(quota.items())):
        diagnostics.append("candidate frame strata counts differ from hidden allocation quotas")
    if len(rows) != 60 or len({r["family"] for r in rows}) != 60:
        diagnostics.append("candidate frame must contain 60 unique predeclared families")
    if len(planned_ids) != 180 or len(set(planned_ids)) != 180:
        diagnostics.append("planned question IDs must be 180 unique IDs")
    if set(conflict_group_seen) != set(expected_pairs):
        diagnostics.append("conflict slots do not bind all four N1-N4 groups")
    conflict_overlap = sorted(set(conflict_source_use) & exposed_sources)
    for s in conflict_overlap:
        diagnostics.append(f"conflict source overlaps development exposure: {s}")
    overlap = sorted(set(source_use) & exposed_sources)
    checks = {
        "candidate_frame_60_unique_families": len(rows) == 60 and len({r["family"] for r in rows}) == 60,
        "planned_question_ids_180_unique": len(planned_ids) == 180 and len(set(planned_ids)) == 180,
        "strata_match_hidden_allocation_quotas": dict(sorted(strata_counts.items())) == dict(sorted(quota.items())),
        "no_structural_exposure_key_collisions": not [d for d in diagnostics if "collision" in d],
        "candidate_sources_in_v9_manifest": not [d for d in diagnostics if "not in v9 ok manifest" in d],
        "source_disjoint_within_hidden_frame": not reused,
        "conflict_slots_have_two_distinct_sources": not [d for d in diagnostics if "conflict slot must carry 2 distinct sources" in d],
        "conflict_slots_bound_to_n1_n4": set(conflict_group_seen) == set(expected_pairs) and not [d for d in diagnostics if ("conflict slot" in d and "mismatch" in d) or "duplicate conflict group binding" in d],
        "conflict_pair_sources_not_in_development_exposure": not conflict_overlap,
        "v9_manifest_freeze_hash_bound": freeze.get("corpus_manifest_sha256") == _sha(V9_MANIFEST) and freeze.get("distinct_ok_documents") == 82,
    }
    locked = all(checks.values())
    result = {
        "schema_version": "pace-hidden-candidate-frame-exposure-lock-v9",
        "status": ("frame_structurally_locked_text_key_check_completed_pending_human_confirmation" if (locked and authoring_text_ok) else "frame_structurally_locked_pending_question_authoring_human_confirmation_and_text_key_check") if locked else "frame_lock_failed",
        "scope": "structural_exposure_aware_lock_only_no_hidden_questions_authored_no_execution",
        "locked_structural": locked,
        "text_key_collision_check_status": "completed_180_questions_no_exposure_or_hidden_text_collisions" if authoring_text_ok else "pending_question_authoring",
        "conflict_clinical_confirmation_status": "pending_independent_human_confirmation_not_confirmed",
        "checks": checks,
        "diagnostics": diagnostics,
        "planned_question_id_count": len(planned_ids),
        "planned_question_ids_sha256": _fingerprint(planned_ids),
        "family_count": len(rows),
        "strata_counts": dict(sorted(strata_counts.items())),
        "distinct_candidate_source_count": len(source_use),
        "conflict_group_bindings": {
            cid: {
                "sources": expected_pairs[cid],
                "slot": conflict_group_seen[cid]["allocation_slot_id"],
                "model_assisted_review_confirmed": True,
                "human_clinical_confirmed": False,
            }
            for cid in sorted(expected_pairs)
        },
        "conflict_slots_bound": len(conflict_group_seen),
        "pending_human_confirmation_conflict_slots": len(conflict_group_seen),
        "conflict_pair_source_overlap_with_development_exposure": {
            "count": len(conflict_overlap),
            "sources": conflict_overlap,
        },
        "candidate_source_overlap_with_development_exposed_sources": {
            "count": len(overlap),
            "sources": overlap,
            "note": "normal/missing slot overlap is expected under the shared frozen corpus design; N1-N4 conflict pairs have zero overlap",
        },
        "exposure_registry": {
            "keys_sha256": exposure["keys_sha256"],
            "exposed_text_count": exposure["exposed_text_count"],
            "exposed_source_count": len(exposed_sources),
            "source_ids_sha256": exposure["source_ids_sha256"],
        },
        "lock_digest": _fingerprint({
            "v9_manifest_sha256": _sha(V9_MANIFEST),
            "v9_time_view_sha256": _sha(V9_TIME_VIEW),
            "v9_freeze_sha256": _sha(V9_FREEZE),
            "frame_sha256": _sha(FRAME),
            "roster_sha256": _sha(ROSTER),
            "exposure_keys_sha256": exposure["keys_sha256"],
            "planned_question_ids_sha256": _fingerprint(planned_ids),
        }),
        "gold_inferred": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "v9_manifest_sha256": _sha(V9_MANIFEST),
            "v9_time_view_sha256": _sha(V9_TIME_VIEW),
            "v9_freeze_sha256": _sha(V9_FREEZE),
            "frame_sha256": _sha(FRAME),
            "roster_sha256": _sha(ROSTER),
            "allocation_sha256": _sha(ALLOCATION),
            "candidates_sha256": _sha(CANDIDATES),
            "candidate_result_sha256": _sha(CANDIDATE_RESULT),
            "authoring_validation_sha256": _sha(AUTHORING_VALIDATION) if AUTHORING_VALIDATION.is_file() else None,
        },
    }
    OUT_LOCK.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(result), encoding="utf-8")
    return result


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# v9 隐藏候选框暴露感知结构锁定",
        "",
        f"**状态：** `{r['status']}`；`locked_structural={r['locked_structural']}`；文本键碰撞检查：`{r['text_key_collision_check_status']}`；冲突临床确认：`{r['conflict_clinical_confirmation_status']}`。",
        "",
        f"- 锁摘要：`{r['lock_digest']}`",
        f"- 预声明家族：{r['family_count']}；规划题目 ID：{r['planned_question_id_count']}",
        f"- 候选来源文档：{r['distinct_candidate_source_count']}；冲突槽绑定：{r['conflict_slots_bound']}（待人类确认 {r['pending_human_confirmation_conflict_slots']}）",
        f"- N1–N4 冲突来源与开发暴露重叠：{r['conflict_pair_source_overlap_with_development_exposure']['count']}",
        "",
        "## 冲突槽绑定",
        "",
    ]
    for cid, item in r["conflict_group_bindings"].items():
        lines.append(f"- {cid} → `{item['slot']}`：sources={item['sources']}；model_assisted={item['model_assisted_review_confirmed']}；human_confirmed={item['human_clinical_confirmed']}")
    lines += ["", "## 检查", ""]
    for k, v in r["checks"].items():
        lines.append(f"- `{k}`: `{v}`")
    lines += ["", "## 诊断", ""]
    lines += [f"- {d}" for d in r["diagnostics"]] or ["- 无"]
    lines += ["", "## 说明", "", "- 仅完成结构层面的暴露键/来源互斥锁定与 N1–N4 双侧来源绑定；隐藏题面尚未编写，text-key 碰撞检查须在 180 题编写后完成；N1–N4 尚待独立人类临床确认。", "- `hidden_execution_allowed=false`、`gold_frozen=false`。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    print(json.dumps({"status": r["status"], "locked": r["locked_structural"], "diagnostics": len(r["diagnostics"]), "conflict_overlap": r["conflict_pair_source_overlap_with_development_exposure"]["count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

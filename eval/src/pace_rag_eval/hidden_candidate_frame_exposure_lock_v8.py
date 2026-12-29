"""Exposure-aware structural lock for the v8 hidden candidate frame.

Builds the exposure-key registry from all frozen development/supplementary
question texts, IDs, family IDs and template IDs, then verifies that the 60-slot
predeclared hidden candidate frame has no structural key collisions, that its
strata match the frozen hidden allocation quotas, and that candidate sources
are source-disjoint within the hidden frame.

Question texts are not yet authored, so text-key collision checking for hidden
questions is explicitly pending authoring; the lock cannot be promoted to a
full frame lock until questions and gold exist.
"""

from __future__ import annotations

import argparse, hashlib, json
from pathlib import Path
from typing import Any

from benchmark.datasets import normalize_question_text

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
R2 = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1"

FRAME = R / "hidden-candidate-frame-v8.json"
ROSTER = R / "hidden-roster-predeclaration-v8.json"
ALLOCATION = R2 / "hidden_allocation.json"
V8_MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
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
OUT_LOCK = R / "hidden-candidate-frame-exposure-lock-v8.json"
OUT_MD = R / "hidden-candidate-frame-exposure-lock-v8.md"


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


def build() -> dict[str, Any]:
    frame = _read(FRAME)
    roster = _read(ROSTER)
    alloc = _read(ALLOCATION)
    manifest = _read(V8_MANIFEST)
    ok_ids = {d["source_id"] for d in manifest["documents"] if d.get("status") == "ok"}
    exposure = build_exposure()
    keys = exposure["keys"]
    exposed_sources = set(exposure["exposed_source_ids"])
    rows = frame["rows"]

    quota: dict[str, int] = {}
    for s in alloc["slots"]:
        quota[s["coverage_dimension"]] = quota.get(s["coverage_dimension"], 0) + 1
    strata_counts: dict[str, int] = {}
    source_use: dict[str, list[str]] = {}
    diagnostics: list[str] = []
    blocked_conflict_slots = 0
    planned_ids = []
    for r in rows:
        strata_counts[r["coverage_dimension"]] = strata_counts.get(r["coverage_dimension"], 0) + 1
        fid = r["family"]
        if ("family:" + fid) in keys:
            diagnostics.append(f"family key collision: {fid}")
        if ("id:" + r["allocation_slot_id"]) in keys:
            diagnostics.append(f"slot id collision: {r['allocation_slot_id']}")
        if r.get("status", "").startswith("blocked"):
            blocked_conflict_slots += 1
        for i in (1, 2, 3):
            qid = f"{fid}-{i:02d}"
            planned_ids.append(qid)
            if ("id:" + qid) in keys:
                diagnostics.append(f"planned question id collision: {qid}")
        for s in r.get("candidate_sources", []):
            if s not in ok_ids:
                diagnostics.append(f"candidate source not in ok manifest: {s}")
            source_use.setdefault(s, []).append(fid)
        if r["source_requirement"] == "two_sided_true_conflict_pair" and len(set(r.get("candidate_sources", []))) != 2:
            diagnostics.append(f"conflict slot must carry 2 distinct sources: {r['allocation_slot_id']}")
        if r.get("status", "").startswith("blocked") and r.get("candidate_sources"):
            diagnostics.append(f"blocked conflict slot must not carry candidate sources: {r['allocation_slot_id']}")
    reused = {s: fams for s, fams in source_use.items() if len(fams) > 1}
    for s, fams in reused.items():
        diagnostics.append(f"source reused across hidden families: {s} -> {fams}")
    if dict(sorted(strata_counts.items())) != dict(sorted(quota.items())):
        diagnostics.append("candidate frame strata counts differ from hidden allocation quotas")
    if len(rows) != 60 or len({r["family"] for r in rows}) != 60:
        diagnostics.append("candidate frame must contain 60 unique predeclared families")
    if len(planned_ids) != 180 or len(set(planned_ids)) != 180:
        diagnostics.append("planned question IDs must be 180 unique IDs")
    overlap = sorted(set(source_use) & exposed_sources)
    checks = {
        "candidate_frame_60_unique_families": len(rows) == 60 and len({r["family"] for r in rows}) == 60,
        "planned_question_ids_180_unique": len(planned_ids) == 180 and len(set(planned_ids)) == 180,
        "strata_match_hidden_allocation_quotas": dict(sorted(strata_counts.items())) == dict(sorted(quota.items())),
        "no_structural_exposure_key_collisions": not [d for d in diagnostics if "collision" in d],
        "candidate_sources_in_v8_manifest": not [d for d in diagnostics if "not in ok manifest" in d],
        "source_disjoint_within_hidden_frame": not reused,
        "blocked_conflict_slots_have_no_sources": not [d for d in diagnostics if "blocked conflict slot must not" in d],
    }
    locked = all(checks.values())
    result = {
        "schema_version": "pace-hidden-candidate-frame-exposure-lock-v8",
        "status": "frame_structurally_locked_pending_question_authoring_and_text_key_check" if locked else "frame_lock_failed",
        "scope": "structural_exposure_aware_lock_only_no_hidden_questions_authored_no_execution",
        "locked_structural": locked,
        "text_key_collision_check_status": "pending_question_authoring",
        "checks": checks,
        "diagnostics": diagnostics,
        "planned_question_id_count": len(planned_ids),
        "planned_question_ids_sha256": _fingerprint(planned_ids),
        "family_count": len(rows),
        "strata_counts": dict(sorted(strata_counts.items())),
        "distinct_candidate_source_count": len(source_use),
        "candidate_source_overlap_with_development_exposed_sources": {
            "count": len(overlap),
            "sources": overlap,
            "note": "overlap is expected under the shared frozen corpus design; conflict pairs remain blocked by the separate G1-G4 reuse resolution",
        },
        "blocked_conflict_slots": blocked_conflict_slots,
        "exposure_registry": {
            "keys_sha256": exposure["keys_sha256"],
            "exposed_text_count": exposure["exposed_text_count"],
            "exposed_source_count": len(exposed_sources),
            "source_ids_sha256": exposure["source_ids_sha256"],
        },
        "lock_digest": _fingerprint({
            "frame_sha256": _sha(FRAME),
            "roster_sha256": _sha(ROSTER),
            "exposure_keys_sha256": exposure["keys_sha256"],
            "planned_question_ids_sha256": _fingerprint(planned_ids),
        }),
        "gold_inferred": False, "gold_frozen": False, "hidden_execution_allowed": False,
        "provenance": {
            "frame_sha256": _sha(FRAME), "roster_sha256": _sha(ROSTER),
            "allocation_sha256": _sha(ALLOCATION), "manifest_sha256": _sha(V8_MANIFEST),
        },
    }
    OUT_LOCK.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(result), encoding="utf-8")
    return result


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# v8 隐藏候选框暴露感知结构锁定",
        "",
        f"**状态：** `{r['status']}`；`locked_structural={r['locked_structural']}`；文本键碰撞检查：`{r['text_key_collision_check_status']}`。",
        "",
        f"- 锁摘要：`{r['lock_digest']}`",
        f"- 预声明家族：{r['family_count']}；规划题目 ID：{r['planned_question_id_count']}",
        f"- 候选来源文档：{r['distinct_candidate_source_count']}",
        f"- 阻塞的冲突槽位：{r['blocked_conflict_slots']}",
        "",
        "## 检查",
        "",
    ]
    for k, v in r["checks"].items():
        lines.append(f"- `{k}`: `{v}`")
    lines += ["", "## 诊断", ""]
    lines += [f"- {d}" for d in r["diagnostics"]] or ["- 无"]
    lines += ["", "## 说明", "", "- 仅完成结构层面的暴露键/来源互斥锁定；隐藏题面尚未编写，text-key 碰撞检查须在 180 题编写后完成。", "- `hidden_execution_allowed=false`。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    print(json.dumps({"status": r["status"], "locked": r["locked_structural"], "diagnostics": len(r["diagnostics"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

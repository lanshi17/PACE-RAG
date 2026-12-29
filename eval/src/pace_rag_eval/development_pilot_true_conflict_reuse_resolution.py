"""Resolve whether recorded true-conflict groups G1-G4 may be reused in hidden slots.

A recorded true-conflict group is ineligible for hidden conflict slots when any of
its two source documents is already used by a frozen development/supplementary
family (source exposure).  Missing both sides means the group must be replaced by
a new independent same-scope true-conflict group with bilateral locatable sources
and clinical adjudication.
"""

from __future__ import annotations

import argparse, hashlib, json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
TC = R / "development-pilot-true-conflict-result.json"
SUPP_GOLD = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_supplementary_gold_v1.json"
CLEARED_GOLD = R / "development-pilot-cleared-gold-draft-v1.json"
RESOURCED_GOLD = R / "development-pilot-supplementary-gold-draft-v1.json"
MISSING_DRAFTS = R / "development-pilot-supplementary-missing-source-drafts-v1.json"
DEV_FAMILIES = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/dev_families.json"
EVIDENCE = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/evidence_candidates.json"
OUT_JSON = R / "development-pilot-true-conflict-reuse-resolution.json"
OUT_MD = R / "development-pilot-true-conflict-reuse-resolution.md"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def build() -> dict[str, Any]:
    tc = _read(TC)
    supp = _read(SUPP_GOLD)
    source_to_families: dict[str, set[str]] = {}
    for q in supp.get("questions", []):
        for s in q.get("source_evidence_ids", []):
            source_to_families.setdefault(s, set()).add(q["family_id"])
    for fn in (CLEARED_GOLD, RESOURCED_GOLD):
        p = R / fn
        if p.is_file():
            fams = _read(p).get("families")
            if isinstance(fams, list):
                for f in fams:
                    for s in f.get("source_evidence_ids", []):
                        source_to_families.setdefault(s, set()).add(f["family_id"])
    if MISSING_DRAFTS.is_file():
        for f in _read(MISSING_DRAFTS).get("family_drafts", []):
            source_to_families.setdefault(f["available_source_id"], set()).add(f["family_id"])
    # active canonical dev families sources via evidence candidates
    ev = {r["evidence_id"]: r for r in _read(EVIDENCE)["records"]}
    for f in _read(DEV_FAMILIES)["records"]:
        if not f.get("variants"):
            continue
        for eid in f.get("candidate_evidence_ids", []):
            s = ev.get(eid, {}).get("source_id")
            if s:
                source_to_families.setdefault(s, set()).add("DEV:" + f["scenario_family_id"])

    groups = []
    for g in tc.get("groups") or []:
        sides = [("source_a", g.get("source_a")), ("source_b", g.get("source_b"))]
        exposures = []
        for label, sid in sides:
            fams = sorted(source_to_families.get(sid, []))
            exposures.append({"side": label, "source_id": sid, "exposed_in_families": fams, "exposed": bool(fams)})
        any_exposed = any(x["exposed"] for x in exposures)
        both_clean = all(not x["exposed"] for x in exposures)
        decision = "blocked_development_source_exposure" if any_exposed else "eligible_for_hidden_conflict_slot"
        groups.append({
            "group_id": g.get("group_id"),
            "status": g.get("status"),
            "sources": [g.get("source_a"), g.get("source_b")],
            "source_exposures": exposures,
            "exposed_source_count": sum(1 for x in exposures if x["exposed"]),
            "decision": decision,
            "hidden_conflict_slot_eligible": both_clean,
            "reason": (
                "one or both source documents are already used by frozen development/supplementary families; "
                "reusing the same conflict pair in a hidden slot would breach source/exposure isolation"
            ) if any_exposed else "no development/supplementary source exposure detected",
        })
    eligible = [g for g in groups if g["hidden_conflict_slot_eligible"]]
    blocked = [g for g in groups if not g["hidden_conflict_slot_eligible"]]
    return {
        "schema_version": "pace-dev-pilot-true-conflict-reuse-resolution-v1",
        "scope": "development_only_conflict_reuse_resolution_not_hidden_execution",
        "status": f"{len(blocked)}_of_{len(groups)}_recorded_groups_blocked_for_hidden_use_require_new_independent_groups",
        "recorded_group_count": len(groups),
        "eligible_group_count": len(eligible),
        "blocked_group_count": len(blocked),
        "eligible_group_ids": [g["group_id"] for g in eligible],
        "blocked_group_ids": [g["group_id"] for g in blocked],
        "groups": groups,
        "required_new_independent_groups": max(0, int(tc.get("required_independent_same_scope_groups", 4)) - len(eligible)),
        "requirement_for_new_groups": [
            "same problem, same applicable scope, same time point, incompatible actions",
            "two original sources with locatable full text and page-level locators for both sides",
            "neither source used by any frozen development/supplementary family",
            "independent clinical adjudication recorded before hidden preregistration",
        ],
        "gold_inferred": False, "gold_frozen": False, "hidden_execution_allowed": False,
        "provenance": {
            "true_conflict_sha256": hashlib.sha256(TC.read_bytes()).hexdigest(),
            "supplementary_gold_sha256": hashlib.sha256(SUPP_GOLD.read_bytes()).hexdigest(),
        },
    }


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# G1–G4 真冲突组隐藏槽位复用裁决",
        "",
        f"**状态：** `{r['status']}`；可复用 {r['eligible_group_count']}/{r['recorded_group_count']}，需新增独立组 {r['required_new_independent_groups']}。",
        "",
        "## 逐组暴露情况",
        "",
    ]
    for g in r["groups"]:
        lines.append(f"- **{g['group_id']}**：`{g['decision']}` — {g['reason']}")
        for e in g["source_exposures"]:
            lines.append(f"  - {e['side']} `{e['source_id']}`：exposed={e['exposed']} families={e['exposed_in_families']}")
    lines += ["", "## 新组要求", ""]
    lines += [f"- {x}" for x in r["requirement_for_new_groups"]]
    lines += ["", "`gold_frozen=false`、`hidden_execution_allowed=false`。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({"status": r["status"], "eligible": r["eligible_group_count"], "need_new": r["required_new_independent_groups"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

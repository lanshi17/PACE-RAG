"""Fill the v9 hidden allocation record from the frozen v9 frame/roster/questions.

Leaves the canonical v7/v8 hidden_allocation.json untouched and writes a
separate v9 allocation record bound to the 60 v9 families / 180 question IDs
and the technically frozen v9 gold file.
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
DATASET = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1"
FRAME = R / "hidden-candidate-frame-v9.json"
ROSTER = R / "hidden-roster-predeclaration-v9.json"
GOLD_FROZEN = DATASET / "hidden_v9_gold_frozen.json"
OUT_JSON = DATASET / "hidden_v9_allocation.json"
OUT_MD = R / "hidden-v9-allocation.md"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build() -> dict[str, Any]:
    frame = _read(FRAME)
    roster = _read(ROSTER)
    gold = _read(GOLD_FROZEN)
    if not gold.get("gold_frozen"):
        raise ValueError("v9 gold is not technically frozen")
    gold_ids = {q["question_id"] for q in gold.get("questions", [])}
    frame_by = {r["family"]: r for r in frame["rows"]}
    slots = []
    assigned = 0
    authored = 0
    for slot in roster["slots"]:
        fid = slot["predeclared_family_id"]
        row = frame_by[fid]
        qids = [f"{fid}-01", f"{fid}-02", f"{fid}-03"]
        if not set(qids).issubset(gold_ids):
            raise ValueError(f"gold question ids missing for {fid}")
        assigned += 1
        authored += len(qids)
        slots.append({
            "allocation_slot_id": slot["allocation_slot_id"],
            "task_id": slot["task_id"],
            "status": "allocated_v9_technical_gold_frozen_pending_human_signoffs",
            "scenario_family_id": fid,
            "clinical_template_id": None,
            "question_ids": qids,
            "source_family_ids": row.get("candidate_sources", []),
            "version_chain_ids": [],
            "coverage_dimension": slot["coverage_dimension"],
            "true_conflict_group_id": row.get("true_conflict_group_id"),
            "source_requirement": row.get("source_requirement"),
        })
    if assigned != 60 or authored != 180 or len(slots) != 60:
        raise ValueError("v9 allocation must contain 60 families / 180 questions")
    result = {
        "schema_version": "pace-hidden-allocation-v9",
        "scope": "v9_hidden_allocation_record_only_not_hidden_execution",
        "status": "allocated_v9_60_families_180_questions_technical_gold_frozen_pending_human_signoffs",
        "planned_family_slots": 60,
        "planned_variants_per_family": 3,
        "actual_assigned_families": assigned,
        "actual_authored_questions": authored,
        "gold_frozen": True,
        "gold_frozen_type": "model_assisted_technical_quality_freeze",
        "independent_human_clinical_signoff": False,
        "hidden_execution_allowed": False,
        "confirmed_N": None,
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "slots": slots,
        "provenance": {
            "frame_sha256": _sha(FRAME),
            "roster_sha256": _sha(ROSTER),
            "gold_frozen_sha256": _sha(GOLD_FROZEN),
            "canonical_v8_hidden_allocation_sha256": _sha(DATASET / "hidden_allocation.json"),
        },
    }
    return result


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = [
        "# v9 隐藏配额记录回填",
        "",
        f"**状态：** `{r['status']}`；已分配 {r['actual_assigned_families']}/60 族、已绑定题目 {r['actual_authored_questions']}/180；技术 gold 已冻结；`hidden_execution_allowed=false`。",
        "",
        f"- 文件：`{OUT_JSON.relative_to(REPO_ROOT)}`",
        f"- Gold 冻结 SHA256：`{_sha(GOLD_FROZEN)}`",
        "- 独立人类临床签核仍为 `false`；不修改 canonical v8 `hidden_allocation.json`。",
        "",
    ]
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"status": r["status"], "families": r["actual_assigned_families"], "questions": r["actual_authored_questions"], "gold_frozen": r["gold_frozen"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

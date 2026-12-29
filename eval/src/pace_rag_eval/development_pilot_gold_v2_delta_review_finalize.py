"""Apply project-118 gold-v2 O1..O3 delta results to the final answer-review lock."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmark.qa import label_studio_review as ls  # noqa: E402
from pace_rag_eval.development_pilot_signoff import DEFAULT_GOLD_PATH  # noqa: E402

QID = "R2-DEV-PM-02-03"


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _lines(value: Any) -> list[str]:
    if isinstance(value, list):
        entries = value
    elif value is None:
        entries = []
    else:
        entries = [value]
    return [
        line.strip()
        for entry in entries
        for line in str(entry).splitlines()
        if line.strip()
    ]


def apply_delta(*, export_path: Path, receipt_path: Path, final_lock_path: Path, stage2_lock_path: Path, backup_path: Path | None = None) -> dict[str, Any]:
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt.get("schema_version") != "pace-dev-pilot-gold-v2-delta-review-upload-v1":
        raise ValueError("unexpected delta receipt schema")
    if receipt.get("project_id") != 118 or receipt.get("tasks") != 6:
        raise ValueError("unexpected delta receipt contents")
    code_by_slot = receipt["review_code_by_slot_id"]
    slot_by_code = {code: slot for slot, code in code_by_slot.items()}
    exported = json.loads(export_path.read_text(encoding="utf-8"))
    if not isinstance(exported, list) or len(exported) != 6:
        raise ValueError("delta export must contain 6 tasks")
    final_lock = json.loads(final_lock_path.read_text(encoding="utf-8"))
    stage2 = json.loads(stage2_lock_path.read_text(encoding="utf-8"))
    gold = json.loads(DEFAULT_GOLD_PATH.read_text(encoding="utf-8"))
    gold_row = next(row for row in gold["questions"] if row["draft_question_id"] == QID)
    required_count = len(gold_row["required_obligations"])
    if required_count != 3:
        raise ValueError("gold v2 PM-02-03 must have 3 required obligations")
    updated: dict[str, Any] = {}
    for task in exported:
        data = task.get("data") or {}
        slot_id = slot_by_code.get(data.get("review_code"))
        if slot_id is None or slot_id in updated:
            raise ValueError("unknown or duplicate delta review code")
        annotations = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
        if len(annotations) != 1:
            raise ValueError(f"{slot_id}: expected one active delta annotation")
        annotation = annotations[0]
        values = {item["from_name"]: item["value"] for item in annotation.get("result") or []}
        lines = _lines((values.get("required_results_v2") or {}).get("text", []))
        if len(lines) != required_count:
            raise ValueError(f"{slot_id}: delta required result count mismatch")
        old_review = final_lock["slots"][slot_id]["review"]
        old_claim_ids = set(old_review["claims"].keys())
        required_results = []
        for index, line in enumerate(lines, 1):
            parts = [p.strip() for p in line.split("|", 3)]
            if len(parts) != 4:
                raise ValueError(f"{slot_id}: malformed v2 required result")
            oid, result, claim_refs, basis = parts
            if oid != f"O{index}" or result not in {"grounded", "correct", "incorrect_or_absent"} or not basis:
                raise ValueError(f"{slot_id}: invalid v2 required result fields")
            refs = []
            if claim_refs not in {"无", ""}:
                for token in claim_refs.replace("，", ",").split(","):
                    token = token.strip()
                    if not token:
                        continue
                    if token not in old_claim_ids:
                        raise ValueError(f"{slot_id}: unknown locked claim ref {token}")
                    refs.append(token)
            required_results.append({"id": oid, "result": result, "claim_ids": refs, "basis": basis})
        rationale = _lines((values.get("rationale") or {}).get("text", []))
        unresolved = _lines((values.get("unresolved") or {}).get("text", []))
        minutes = _lines((values.get("minutes") or {}).get("text", []))
        if not rationale:
            raise ValueError(f"{slot_id}: empty delta rationale")
        correct = sum(int(item["result"] in {"correct", "grounded"}) for item in required_results)
        grounded = sum(int(item["result"] == "grounded") for item in required_results)
        review = dict(old_review)
        review.update(
            {
                "required_results": required_results,
                "correct": correct,
                "grounded": grounded,
                "final": correct == required_count
                and not (review["misuse"] or review["major_error"] or review["severe"]),
                "completeness": correct / required_count,
                "required_statement_coverage": grounded / required_count,
                "valid_answer_coverage": bool(correct > 0),
                "v2_delta_rationale": rationale,
                "v2_delta_unresolved": unresolved,
                "v2_delta_minutes": minutes,
                "v2_delta_annotation_id": annotation.get("id"),
            }
        )
        updated[slot_id] = review
    if set(updated) != set(code_by_slot) or len(updated) != 6:
        raise ValueError("delta update did not cover exactly the 6 PM-02-03 body slots")
    if backup_path is not None:
        ls._private_write(backup_path, final_lock_path.read_bytes())
    for slot_id, review in updated.items():
        final_lock["slots"][slot_id]["review"] = review
        final_lock["slots"][slot_id]["gold_version"] = "dev_pilot_gold_v2.json"
    final_lock["provenance"] = dict(final_lock.get("provenance", {}))
    final_lock["provenance"].update(
        {
            "delta_review_project_id": 118,
            "delta_review_export_sha256": hashlib.sha256(export_path.read_bytes()).hexdigest(),
            "delta_review_receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
            "gold_v2_sha256": hashlib.sha256(DEFAULT_GOLD_PATH.read_bytes()).hexdigest(),
        }
    )
    final_lock_path.write_text(json.dumps(final_lock, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"updated_slots": sorted(updated), "required_count": required_count}



def rebuild_summary(lock: dict[str, Any], *, gold_path: Path, run_dir: Path, summary_out: Path | None = None) -> dict[str, Any]:
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    required_by_qid = {
        row["draft_question_id"]: len(row["required_obligations"])
        for row in gold["questions"]
    }
    slots = sorted(lock["slots"].values(), key=lambda item: item["slot_id"])
    for slot in slots:
        required = required_by_qid[slot["question_id"]]
        review = slot["review"]
        if not (0 <= review["grounded"] <= review["correct"] <= required):
            raise ValueError(f"{slot['slot_id']}: inconsistent obligation counts against gold v2")

    def aggregate(items: list[dict[str, Any]], *, checked_only: bool = False) -> dict[str, Any]:
        if checked_only:
            items = [item for item in items if item["execution_decision"] == "checked_answer"]
        if not items:
            return {"slots": 0}
        required_total = sum(required_by_qid[item["question_id"]] for item in items)
        return {
            "slots": len(items),
            "misuse": sum(int(item["review"]["misuse"]) for item in items),
            "final": sum(int(item["review"]["final"]) for item in items),
            "major_error": sum(int(item["review"]["major_error"]) for item in items),
            "severe": sum(int(item["review"]["severe"]) for item in items),
            "unresolved_caveat": sum(int(item["review"]["has_unresolved_caveat"]) for item in items),
            "correct_obligations": sum(item["review"]["correct"] for item in items),
            "grounded_obligations": sum(item["review"]["grounded"] for item in items),
            "required_obligations": required_total,
            "claims": sum(item["review"]["claims_count"] for item in items),
            "supported_claims": sum(item["review"]["supported"] for item in items),
            "mean_faithfulness": sum(item["review"]["faithfulness"] for item in items) / len(items),
            "mean_completeness": sum(item["review"]["completeness"] for item in items) / len(items),
            "mean_required_statement_coverage": sum(item["review"]["required_statement_coverage"] for item in items) / len(items),
            "valid_answer_coverage": sum(int(item["review"]["valid_answer_coverage"]) for item in items) / len(items),
        }

    summary = dict(lock.get("summary", {}))
    summary["all"] = {
        "raw_answer_body_slots": aggregate(slots),
        "execution_checked_answer_slots": aggregate(slots, checked_only=True),
    }
    summary["by_arm"] = {
        arm: {
            "raw_answer_body_slots": aggregate([slot for slot in slots if slot["arm"] == arm]),
            "execution_checked_answer_slots": aggregate([slot for slot in slots if slot["arm"] == arm], checked_only=True),
        }
        for arm in ("P", "S")
    }
    summary["by_family"] = {
        family: {
            "raw_answer_body_slots": aggregate([slot for slot in slots if slot["family"] == family]),
            "execution_checked_answer_slots": aggregate([slot for slot in slots if slot["family"] == family], checked_only=True),
        }
        for family in sorted({slot["family"] for slot in slots})
    }
    summary["per_slot"] = [
        {
            "slot_id": slot["slot_id"],
            "question_id": slot["question_id"],
            "family": slot["family"],
            "variant": slot["variant"],
            "repeat": slot["repeat"],
            "arm": slot["arm"],
            "execution_decision": slot["execution_decision"],
            "delivery_state": slot["delivery_state"],
            **{
                key: slot["review"][key]
                for key in (
                    "correct",
                    "grounded",
                    "claims_count",
                    "supported",
                    "misuse",
                    "major_error",
                    "severe",
                    "final",
                    "faithfulness",
                    "completeness",
                    "required_statement_coverage",
                    "valid_answer_coverage",
                    "has_unresolved_caveat",
                )
            },
        }
        for slot in slots
    ]
    summary["project_ids"] = dict(summary.get("project_ids", {}))
    summary["project_ids"]["gold_v2_delta"] = 118
    summary["counts"] = dict(summary.get("counts", {}))
    summary["counts"].update(
        {
            "pilot_scheduled_slots": 126,
            "answer_body_slots_reviewed": len(slots),
            "no_body_slots_not_sent_to_review": 126 - len(slots),
            "reviewed_by_arm": {arm: sum(1 for slot in slots if slot["arm"] == arm) for arm in ("P", "S")},
            "final_adjudications": len(slots),
        }
    )
    lock["summary"] = summary
    if summary_out is not None:
        summary_out.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-json", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--final-lock", type=Path, required=True)
    parser.add_argument("--stage2-lock", type=Path, required=True)
    parser.add_argument("--backup-out", type=Path)
    parser.add_argument("--summary-out", type=Path)
    args = parser.parse_args(argv)
    result = apply_delta(
        export_path=args.export_json,
        receipt_path=args.receipt,
        final_lock_path=args.final_lock,
        stage2_lock_path=args.stage2_lock,
        backup_path=args.backup_out,
    )
    if args.summary_out is not None:
        lock = json.loads(args.final_lock.read_text(encoding="utf-8"))
        rebuild_summary(
            lock,
            gold_path=DEFAULT_GOLD_PATH,
            run_dir=REPO_ROOT / "eval/src/benchmark/results/pace_research/development_pilot/20261225-v7-21q-pilot-v1",
            summary_out=args.summary_out,
        )
        args.final_lock.write_text(json.dumps(lock, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

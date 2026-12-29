"""Ingest arbitration annotations and finalize pilot answer-review scoring.

Reads the third-reader arbitration export for project 116, validates it against
the locked A/B stage-2 disagreements, computes per-slot final answer-review
metrics, writes a private raw-decision lock and a public aggregate summary next
to the pilot execution ledger.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmark.qa import label_studio_review as ls  # noqa: E402
from pace_rag_eval.development_pilot_answer_review import DEFAULT_RUN_DIR  # noqa: E402
from pace_rag_eval.development_pilot_answer_review_stage2 import _lines  # noqa: E402
from pace_rag_eval.development_pilot_answer_review_arbitration import (  # noqa: E402
    RELATIONS,
)
from pace_rag_eval.development_pilot_answer_review_stage2 import USES  # noqa: E402

SCHEMA_VERSION = "pace-dev-pilot-answer-review-final-v1"
SCOPE = "development_only_pilot_answer_review_final_not_hidden_execution"

METRICS = (
    "misuse",
    "final",
    "faithfulness",
    "completeness",
    "required_statement_coverage",
    "valid_answer_coverage",
)


def _pretty_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_final_annotation(
    *,
    slot_id: str,
    annotation: dict[str, Any],
    answer: str,
    gold_row: dict[str, Any],
) -> dict[str, Any]:
    if annotation.get("was_cancelled"):
        raise ValueError(f"{slot_id}: cancelled arbitration annotation")
    values = {item["from_name"]: item["value"] for item in annotation.get("result") or []}
    claim_ids = set()
    claims: dict[str, dict[str, Any]] = {}
    judgments: list[dict[str, Any]] = []
    raw_lines = _lines((values.get("final_claim_source_judgments") or {}).get("text", []))
    for line in raw_lines:
        parts = [part.strip() for part in line.split("|", 6)]
        if len(parts) != 7:
            raise ValueError(f"{slot_id}: malformed final_claim_source_judgments")
        cid, span, use, evidence_id, relation, misuse, basis = parts
        if (
            not cid
            or not span
            or span not in answer
            or use not in USES
            or evidence_id not in gold_row["candidate_evidence_ids"]
            or relation not in RELATIONS
            or misuse not in {"yes", "no"}
            or not basis
        ):
            raise ValueError(f"{slot_id}: invalid final claim-source judgment row")
        if cid in claims and claims[cid]["span"] != span:
            raise ValueError(f"{slot_id}: inconsistent span for final claim {cid}")
        claims.setdefault(cid, {"span": span, "use": use, "sources": []})
        claim_ids.add(cid)
        item = {
            "claim_id": cid,
            "span": span,
            "use": use,
            "evidence_id": evidence_id,
            "relation": relation,
            "misuse": misuse == "yes",
            "basis": basis,
        }
        claims[cid]["sources"].append(item)
        judgments.append(item)
    if not claims:
        raise ValueError(f"{slot_id}: no final claims")
    if any(item["misuse"] and item["use"] != "当前" for item in judgments):
        # Preserve the reviewer's decision without inventing a different use label.
        pass
    required_lines = _lines((values.get("final_required_results") or {}).get("text", []))
    if len(required_lines) != len(gold_row["required_obligations"]):
        raise ValueError(f"{slot_id}: required result count mismatch")
    required_results: list[dict[str, Any]] = []
    for index, line in enumerate(required_lines, 1):
        parts = [part.strip() for part in line.split("|", 3)]
        if len(parts) != 4:
            raise ValueError(f"{slot_id}: malformed final_required_results")
        _, result, claim_refs, basis = parts
        if result not in {"grounded", "correct", "incorrect_or_absent"} or not basis:
            raise ValueError(f"{slot_id}: invalid final required result")
        refs = []
        if claim_refs not in {"无", ""}:
            for token in claim_refs.replace("，", ",").split(","):
                token = token.strip()
                if not token:
                    continue
                if token not in claim_ids:
                    raise ValueError(f"{slot_id}: unknown final claim reference {token!r}")
                refs.append(token)
        required_results.append(
            {"id": f"O{index}", "result": result, "claim_ids": refs, "basis": basis}
        )
    forbidden_lines = _lines((values.get("final_forbidden_results") or {}).get("text", []))
    if len(forbidden_lines) != len(gold_row["forbidden_assertions"]):
        raise ValueError(f"{slot_id}: forbidden result count mismatch")
    forbidden_results: list[dict[str, Any]] = []
    for index, line in enumerate(forbidden_lines, 1):
        parts = [part.strip() for part in line.split("|", 2)]
        if len(parts) != 3:
            raise ValueError(f"{slot_id}: malformed final_forbidden_results")
        _, violated, basis = parts
        if violated not in {"yes", "no"} or not basis:
            raise ValueError(f"{slot_id}: invalid final forbidden result")
        forbidden_results.append(
            {"id": f"F{index}", "violated": violated == "yes", "basis": basis}
        )
    major_choices = (values.get("major_error") or {}).get("choices") or []
    severe_choices = (values.get("severe") or {}).get("choices") or []
    if major_choices not in (["yes"], ["no"]) or severe_choices not in (["yes"], ["no"]):
        raise ValueError(f"{slot_id}: missing major_error/severe choice")
    unresolved = _lines((values.get("unresolved") or {}).get("text", []))
    rationale = _lines((values.get("rationale") or {}).get("text", []))
    if not rationale:
        raise ValueError(f"{slot_id}: missing final rationale")
    # Derive per-claim support/misuse without inventing an expected support set.
    claim_rows: dict[str, dict[str, Any]] = {}
    for cid, claim in claims.items():
        sources = claim["sources"]
        misuse = any(item["misuse"] for item in sources)
        supported = (not misuse) and any(
            item["relation"] in {"supports", "partial"} for item in sources
        )
        claim_rows[cid] = {
            "span": claim["span"],
            "use": claim["use"],
            "sources": sources,
            "supported": supported,
            "misuse": misuse,
        }
    claim_count = len(claim_rows)
    supported_count = sum(int(item["supported"]) for item in claim_rows.values())
    correct_count = sum(
        int(item["result"] in {"correct", "grounded"}) for item in required_results
    )
    grounded_count = sum(int(item["result"] == "grounded") for item in required_results)
    misuse_flag = any(item["misuse"] for item in claim_rows.values())
    forbidden_violated = any(item["violated"] for item in forbidden_results)
    major_error = (major_choices[0] == "yes") or forbidden_violated
    severe = severe_choices[0] == "yes"
    required_count = len(gold_row["required_obligations"])
    final = correct_count == required_count and not (misuse_flag or major_error or severe)
    unresolved_notes = unresolved
    has_caveat = bool(
        unresolved_notes
        and not all(str(x).strip() in {"无", "无。", ""} or str(x).startswith("无") for x in unresolved_notes)
    )
    review = {
        "claims": {
            cid: {key: value for key, value in item.items() if key != "sources"}
            for cid, item in claim_rows.items()
        },
        "claim_source_judgments": judgments,
        "required_results": required_results,
        "forbidden_results": forbidden_results,
        "correct": correct_count,
        "grounded": grounded_count,
        "claims_count": claim_count,
        "supported": supported_count,
        "misuse": misuse_flag,
        "major_error": major_error,
        "severe": severe,
        "final": final,
        "faithfulness": supported_count / claim_count if claim_count else 0.0,
        "completeness": correct_count / required_count,
        "required_statement_coverage": grounded_count / required_count,
        "valid_answer_coverage": bool(correct_count > 0),
        "unresolved_notes": unresolved_notes,
        "has_unresolved_caveat": has_caveat,
        "rationale": rationale,
        "minutes": _lines((values.get("minutes") or {}).get("text", [])),
    }
    return review


def finalize(
    *,
    arbitration_export: Path,
    arbitration_receipt: Path,
    stage2_lock: Path,
    run_dir: Path = DEFAULT_RUN_DIR,
    lock_out: Path | None = None,
    summary_out: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    receipt = json.loads(arbitration_receipt.read_text(encoding="utf-8"))
    if receipt.get("schema_version") != "pace-dev-pilot-answer-review-arbitration-upload-v1":
        raise ValueError("unexpected arbitration receipt schema")
    if receipt.get("project_id") != 116 or receipt.get("tasks") != 42:
        raise ValueError("unexpected arbitration receipt contents")
    stage2 = json.loads(stage2_lock.read_text(encoding="utf-8"))
    if stage2.get("summary", {}).get("disagreements") != 42:
        raise ValueError("stage-2 lock does not record 42 disagreement slots")
    code_by_slot = receipt["review_code_by_slot_id"]
    slot_by_code = {code: slot for slot, code in code_by_slot.items()}
    exported = json.loads(arbitration_export.read_text(encoding="utf-8"))
    if not isinstance(exported, list) or len(exported) != 42:
        raise ValueError("arbitration export must contain 42 tasks")
    run_slots_path = Path(run_dir) / "slots.jsonl"
    run_manifest = json.loads((Path(run_dir) / "manifest.json").read_text(encoding="utf-8"))
    if run_manifest.get("slots_sha256") != _sha256_file(run_slots_path):
        raise ValueError("pilot slots ledger hash mismatch")
    run_slots = {
        row["slot_id"]: row
        for row in (
            json.loads(line)
            for line in run_slots_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    }
    body_slot_ids = {
        slot_id
        for slot_id, row in run_slots.items()
        if isinstance(row.get("answer"), str) and row["answer"].strip()
    }
    if len(body_slot_ids) != 42 or set(code_by_slot) != body_slot_ids:
        raise ValueError("arbitration roster differs from all pilot answer-body slots")

    finals: dict[str, Any] = {}
    for task in exported:
        data = task.get("data") or {}
        slot_id = slot_by_code.get(data.get("review_code"))
        if slot_id is None or slot_id in finals:
            raise ValueError("unknown or duplicate arbitration review code")
        annotations = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
        if len(annotations) != 1:
            raise ValueError(f"{slot_id}: expected one arbitration annotation")
        slot_data = stage2["slots"][slot_id]
        review = _parse_final_annotation(
            slot_id=slot_id,
            annotation=annotations[0],
            answer=slot_data["answer"],
            gold_row=slot_data["gold_row"],
        )
        execution = run_slots[slot_id]
        if execution["decision"] not in {"checked_answer", "review_required"}:
            raise ValueError(f"{slot_id}: unexpected execution decision for answer body")
        finals[slot_id] = {
            "slot_id": slot_id,
            "question_id": slot_data["question_id"],
            "family": slot_data["family"],
            "variant": slot_data["variant"],
            "repeat": slot_data["repeat"],
            "arm": slot_data["arm"],
            "execution_decision": execution["decision"],
            "delivery_state": (
                "checked" if execution["decision"] == "checked_answer" else "review_required"
            ),
            "review": review,
            "annotation_id": annotations[0].get("id"),
            "completed_by": annotations[0].get("completed_by"),
            "created_at": annotations[0].get("created_at"),
        }
    if set(finals) != set(stage2["slots"]):
        raise ValueError("final review roster incomplete")

    def _aggregate(slots: list[dict[str, Any]]) -> dict[str, Any]:
        if not slots:
            return {"slots": 0}
        review_slots = [slot for slot in slots if slot["execution_decision"] == "checked_answer"]
        def _means(items: list[dict[str, Any]]) -> dict[str, Any]:
            if not items:
                return {"slots": 0}
            return {
                "slots": len(items),
                "misuse": sum(int(item["review"]["misuse"]) for item in items),
                "final": sum(int(item["review"]["final"]) for item in items),
                "major_error": sum(int(item["review"]["major_error"]) for item in items),
                "severe": sum(int(item["review"]["severe"]) for item in items),
                "unresolved_caveat": sum(
                    int(item["review"]["has_unresolved_caveat"]) for item in items
                ),
                "correct_obligations": sum(item["review"]["correct"] for item in items),
                "grounded_obligations": sum(item["review"]["grounded"] for item in items),
                "required_obligations": sum(
                    len(stage2["slots"][item["slot_id"]]["gold_row"]["required_obligations"])
                    for item in items
                ),
                "claims": sum(item["review"]["claims_count"] for item in items),
                "supported_claims": sum(item["review"]["supported"] for item in items),
                "mean_faithfulness": sum(item["review"]["faithfulness"] for item in items)
                / len(items),
                "mean_completeness": sum(item["review"]["completeness"] for item in items)
                / len(items),
                "mean_required_statement_coverage": sum(
                    item["review"]["required_statement_coverage"] for item in items
                )
                / len(items),
                "valid_answer_coverage": sum(
                    int(item["review"]["valid_answer_coverage"]) for item in items
                )
                / len(items),
            }
        return {
            "raw_answer_body_slots": _means(slots),
            "execution_checked_answer_slots": _means(review_slots),
        }

    all_slots = sorted(finals.values(), key=lambda item: item["slot_id"])
    for_arm = {
        arm: _aggregate([slot for slot in all_slots if slot["arm"] == arm])
        for arm in ("P", "S")
    }
    for_family = {
        family: _aggregate([slot for slot in all_slots if slot["family"] == family])
        for family in sorted({slot["family"] for slot in all_slots})
    }
    public_summary = {
        "schema_version": SCHEMA_VERSION,
        "scope": SCOPE,
        "project_ids": {"stage1": 113, "stage2_A": 114, "stage2_B": 115, "arbitration": 116},
        "counts": {
            "pilot_scheduled_slots": 126,
            "execution_decisions": dict(
                Counter(row["decision"] for row in run_slots.values())
            ),
            "answer_body_slots_reviewed": len(all_slots),
            "no_body_slots_not_sent_to_review": 126 - len(all_slots),
            "reviewed_by_arm": dict(Counter(slot["arm"] for slot in all_slots)),
            "reviewed_by_execution_decision": dict(
                Counter(slot["execution_decision"] for slot in all_slots)
            ),
            "final_adjudications": len(all_slots),
        },
        "all": _aggregate(all_slots),
        "by_arm": for_arm,
        "by_family": for_family,
        "per_slot": [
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
            for slot in all_slots
        ],
        "provenance": {
            "arbitration_export_sha256": _sha256_file(arbitration_export),
            "arbitration_receipt_sha256": _sha256_file(arbitration_receipt),
            "stage2_lock_sha256": _sha256_file(stage2_lock),
            "run_manifest_sha256": _sha256_file(Path(run_dir) / "manifest.json"),
            "run_slots_sha256": _sha256_file(run_slots_path),
        },
        "clinical_signoff": False,
        "hidden_execution_allowed": False,
    }
    locked = {
        "schema_version": SCHEMA_VERSION,
        "scope": SCOPE,
        "slots": finals,
        "summary": public_summary,
        "provenance": public_summary["provenance"],
    }
    if lock_out is not None:
        ls._private_write(lock_out, _pretty_bytes(locked))
    if summary_out is not None:
        summary_out.parent.mkdir(parents=True, exist_ok=True)
        summary_out.write_bytes(_pretty_bytes(public_summary))
    return locked, public_summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--arbitration-export", type=Path, required=True)
    parser.add_argument("--arbitration-receipt", type=Path, required=True)
    parser.add_argument("--stage2-lock", type=Path, required=True)
    parser.add_argument("--lock-out", type=Path)
    parser.add_argument("--summary-out", type=Path)
    args = parser.parse_args(argv)
    locked, summary = finalize(
        arbitration_export=args.arbitration_export,
        arbitration_receipt=args.arbitration_receipt,
        stage2_lock=args.stage2_lock,
        run_dir=args.run_dir,
        lock_out=args.lock_out,
        summary_out=args.summary_out,
    )
    print(
        json.dumps(
            {
                "reviewed": summary["counts"]["answer_body_slots_reviewed"],
                "p_slots": summary["counts"]["reviewed_by_arm"],
                "all": summary["all"]["raw_answer_body_slots"],
                "by_arm": {
                    arm: summary["by_arm"][arm]["raw_answer_body_slots"]
                    for arm in ("P", "S")
                },
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

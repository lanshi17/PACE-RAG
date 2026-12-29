"""Build a non-mutating canonical freeze proposal for the approved CE-02 rewrite.

The frozen 7-family pilot panel must not be silently mutated.  This package
records the approved rewrite family and gold draft, hashes, and the explicit
protocol/version action required before any canonical update.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
CANDIDATES_DEFAULT = EVAL_DIR / "reports/development-pilot-rewrite-candidates.json"
DRAFT_DEFAULT = EVAL_DIR / "reports/development-pilot-rewrite-ce02-gold-draft.json"
SIGNOFF_DEFAULT = EVAL_DIR / "reports/development-pilot-rewrite-ce02-gold-signoff-result.json"
OUT_DEFAULT = EVAL_DIR / "reports/development-pilot-rewrite-ce02-canonical-proposal.json"
SCHEMA_VERSION = "pace-dev-rewrite-ce02-canonical-proposal-v1"
FAMILY_ID = "R2-DEV-CE-02"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_proposal(candidates_path: Path = CANDIDATES_DEFAULT, draft_path: Path = DRAFT_DEFAULT, signoff_path: Path = SIGNOFF_DEFAULT) -> dict[str, Any]:
    candidates = _read(candidates_path)
    draft = _read(draft_path)
    signoff = _read(signoff_path)
    if signoff.get("status") != "approved_pending_canonical_dev_family_and_gold_freeze":
        raise ValueError("CE-02 signoff is not approved pending canonical freeze")
    if signoff.get("signoff_decision") != "approve_as_development_rewrite_gold":
        raise ValueError("CE-02 signoff decision is not approval")
    if not isinstance(signoff.get("clinical_signoff_attested"), bool) or signoff.get("clinical_signoff_attested") is not True:
        raise ValueError("CE-02 signoff must carry boolean clinical_signoff_attested=true")
    if draft.get("family_id") != FAMILY_ID or len(draft.get("questions", [])) != 3:
        raise ValueError("CE-02 draft gold mismatch")
    if draft.get("gold_frozen") or draft.get("hidden_execution_allowed"):
        raise ValueError("CE-02 draft must remain unfrozen and hidden-disabled")
    matching_candidates = [
        row for row in candidates.get("records", []) if row.get("scenario_family_id") == FAMILY_ID
    ]
    if len(matching_candidates) != 1:
        raise ValueError("expected exactly one CE-02 candidate family in rewrite candidates")
    candidate = matching_candidates[0]
    expected_ids = sorted(q["draft_question_id"] for q in draft["questions"])
    approved_raw = signoff.get("approved_draft_question_ids")
    if not isinstance(approved_raw, list):
        raise ValueError("approved_draft_question_ids must be a list")
    approved_ids = sorted(
        token.strip()
        for line in approved_raw
        for token in str(line).replace("，", ",").split(",")
        if token.strip() and token.strip() not in {"无", "N/A", "None", "none"}
    )
    if approved_ids != expected_ids:
        raise ValueError("approved question ids do not match draft gold")
    gold_path = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_gold_v2.json"
    canonical_family_count = None
    canonical_question_count = None
    if gold_path.is_file():
        gold = _read(gold_path)
        canonical_family_count = len({q.get("family_id") for q in gold.get("questions", [])})
        canonical_question_count = len(gold.get("questions", []))
    rationale = (
        f"The frozen canonical gold v2 contains {canonical_family_count} families / {canonical_question_count} questions; "
        "restoring CE-02 requires an explicit new protocol/gold version and revised expected-set validation, not an in-place mutation."
        if canonical_family_count is not None
        else "Restoring CE-02 requires an explicit new protocol/gold version and revised expected-set validation, not an in-place mutation."
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_ce02_canonical_freeze_proposal_not_applied",
        "status": "ready_for_canonical_freeze_decision",
        "family_id": FAMILY_ID,
        "task_id": draft.get("task_id"),
        "approved_draft_question_ids": approved_ids,
        "change_axis": candidate.get("change_axis"),
        "candidate_family": candidate,
        "draft_gold_summary": {
            "status": draft.get("status"),
            "variant_types": [q.get("variant_type") for q in draft["questions"]],
            "required_obligation_counts": [len(q.get("required_obligations", [])) for q in draft["questions"]],
            "evidence_ids": draft["questions"][0].get("candidate_evidence_ids"),
        },
        "canonical_mutation": {
            "applied": False,
            "canonical_dev_families_modified": False,
            "canonical_gold_modified": False,
            "gold_frozen": False,
            "clinical_signoff_frozen": False,
            "reason": rationale,
            "canonical_gold_family_count": canonical_family_count,
            "canonical_gold_question_count": canonical_question_count,
        },
        "required_decisions_before_apply": [
            "choose a new protocol/gold version and update frozen expected-family checks",
            "decide whether to expand the pilot panel with the rewrite family or defer it to a future panel",
            "re-run gold/signoff gate on the new canonical version",
            "recompute exposure/source connectivity and any affected preflight bindings",
        ],
        "clinical_signoff_attested": bool(signoff.get("clinical_signoff_attested")),
        "source_limitation": signoff.get("uncertainty_reason"),
        "gold_inferred": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "candidates_sha256": _sha(candidates_path),
            "draft_sha256": _sha(draft_path),
            "signoff_sha256": _sha(signoff_path),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, default=CANDIDATES_DEFAULT)
    parser.add_argument("--draft", type=Path, default=DRAFT_DEFAULT)
    parser.add_argument("--signoff", type=Path, default=SIGNOFF_DEFAULT)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    args = parser.parse_args(argv)
    try:
        result = build_proposal(args.candidates, args.draft, args.signoff)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail_closed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "out": str(args.out), "family_id": FAMILY_ID}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

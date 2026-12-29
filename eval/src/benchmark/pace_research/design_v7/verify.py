"""Offline v7 freeze check. The public path needs no platform, model, PDF or private records."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmark.pace_research.design_review.audit import REPO, digest, read, require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_v6 import arbitration, verify as v6
from benchmark.pace_research.design_v7 import controls, planning

DOCS = REPO / "docs/2026-12-22"
MATERIALS = DOCS / "v7"
FREEZE = MATERIALS / "freeze.json"
RECHECK = MATERIALS / "annotation-check.json"
FROZEN_AT = "2026-12-22T03:15:06Z"
OBSERVED_AT = "2026-12-22T02:50:56Z"
PARENT_RULES = "4e0ecebf054adadce00114a5402072e044cd72c6571d0094bc4b36ce55bbef52"


def published_counts():
    initial = read(v6.DOCS / "v5/initial-lock.json")["summary"]
    returned = read(v6.MATERIALS / "arbitration.json")
    require(
        initial["matched_SQL_tasks"] == initial["matched_SQL_annotations"] == returned["questions"] == 27
        and initial["stop_records"] == 0
        and returned["groups"] == returned["provenance"]["matched_submissions"] == 9
        and returned["provenance"]["recommendation_aliases_only"] == {"resolved": 9}
        and returned["approved_gold"] == 0
        and returned["clinical_signoff"] is False,
        "unexpected source counts or signoff",
    )
    common = dict(
        sql_identical_to_prior_snapshot=True,
        cancelled=0,
        drafts=0,
        predictions=0,
        duplicate_submissions=0,
        missing_results=0,
    )
    return {
        "as_of_utc": OBSERVED_AT,
        "scope": "repeat_read_only_SQL_of_development_projects_no_new_independent_reviews",
        "project_59": dict(common, tasks=27, matched_submissions=27, unit="question"),
        "project_60": dict(common, tasks=9, matched_submissions=9, unit="three_question_group"),
        "distinct_questions_across_stages": 27,
        "new_submissions_since_seals": 0,
        "project_60_second_channel_verified": False,
        "positions": returned["positions"],
        "AB_structural_flags": returned["structural_counts"]["AB_flagged"],
        "software_adjudications": 0,
        "approved_gold_in_records": 0,
        "answer_pilot_in_records": False,
    }


def check_custody(root: Path):
    """Only aggregate counts can leave this routine. Do not emit reviewer fields or blind codes."""
    visit = root.parent / "recheck-20261222T025056Z"
    require((visit / "observed-utc.txt").read_text().strip() == OBSERVED_AT, "wrong observation date")
    sources = {59: root / "project59-sql.json", 60: root.parent / "project60-live" / arbitration.SQL_NAME}
    for pid, sealed in sources.items():
        current = visit / f"project{pid}-sql.json"
        require(digest(current) == digest(sealed), "read-only return differs from prior snapshot")
        sql = read(current)
        tasks, annotations = sql["tasks"], sql["annotations"]
        ids = {t["id"] for t in tasks}
        require(
            len(ids)
            == len(tasks)
            == len(annotations)
            == len({a["id"] for a in annotations})
            == (27 if pid == 59 else 9)
            and ids == {a["task_id"] for a in annotations}
            and sql["draft_count"] == 0
            and all(
                t["is_labeled"] == t["total_annotations"] == 1
                and t["cancelled_annotations"] == t["total_predictions"] == 0
                for t in tasks
            )
            and all(not a["was_cancelled"] and json.loads(a["result"]) for a in annotations),
            "unexpected assignment, cancellation, draft or missing result",
        )
    # Recheck the bound roster, form choices and original opinions, including project 59's API copy.
    summary, _ = arbitration.worksheet(root)
    require(summary == read(v6.MATERIALS / "arbitration.json"), "private counts drift")


def bindings():
    # Bind scientific inputs directly. The mutable project index and legacy archive links
    # are not study inputs. The exact original v6 machine file is separately pinned in Git.
    research = REPO / "eval/src/benchmark/pace_research"
    files = [
        DOCS / "pace-confirmatory-protocol-v7.md",
        DOCS / "pace-experiment-design-review-v7.md",
        RECHECK,
        MATERIALS / "controls.json",
        MATERIALS / "sizing-control.json",
        REPO / "tests/test_pace_design_v7.py",
        v6.DRAFT,
        v6.DOCS / "pace-confirmatory-protocol-v6.md",
        v6.REVIEW,
        v6.FREEZE,
        v6.DOCS / "v5/initial-lock.json",
        *(v6.MATERIALS / name for name in ("analysis-plan.md", "field-guide.md", "arbitration.json")),
        REPO / "eval/src/benchmark/qa/dataset/pace_conditions_v1/hidden_allocation.json",
        *(
            research / "design_review" / name
            for name in (
                "analysis.py",
                "calibration.py",
                "rehearsal.py",
                "sampling.py",
                "stress.py",
            )
        ),
        research / "design_validation/judgments.py",
        research / "design_followup/contract.py",
        research / "strong_simple_s.py",
        REPO / "src/prenatal_rag/application/qa.py",
        REPO / "src/prenatal_rag/evidence/joint_selection.py",
        *sorted((research / "design_v6").glob("*.py")),
        *sorted((research / "design_v7").glob("*.py")),
    ]
    return {str(path.relative_to(REPO)): digest(path) for path in files}


def expected():
    parent = read(v6.DRAFT)
    inherited = {
        k: v for k, v in parent.items() if k not in ("parent_protocol", "diagnostic_snapshot_sha256")
    }
    require(fingerprint(inherited) == PARENT_RULES, "v6 scientific rules changed")
    return {
        "schema_version": "pace-design-freeze-v7",
        "frozen_at_utc": FROZEN_AT,
        "status": v6.FROZEN_STATUS,
        "protocol": "docs/2026-12-22/pace-confirmatory-protocol-v7.md",
        "review": "docs/2026-12-22/pace-experiment-design-review-v7.md",
        "rounds": [22, 23, 24],
        "result": "design_passed_within_fixed_corpus_scope",
        "parent": {
            "version": "v6",
            "original_commit": "4aa52cfc518495f6ff3974c7538ac01ef1be5395",
            "original_machine_sha256": "31fd0042905660d6ac2252ff20bfe8ab880da3ea9bcf6e9d72e9b71ae11d2623",
            "reviewed_commit": "a4dacb8ac13090ecc6cba6939624c0edc5e6597b",
            "reviewed_machine_sha256": "ea84fd626674f79186ec91414efa32a9c910123024da2d7fb261227463aba919",
            "release_base_commit": "3a621cd2d2e8ad56347f8fbcad82437604e146bc",
            "machine_file": str(v6.DRAFT.relative_to(REPO)),
            "inherited_except": ["parent_protocol", "diagnostic_snapshot_sha256"],
            "inherited_sha256": PARENT_RULES,
        },
        "primary_hypothesis": parent["primary_hypothesis"],
        "primary_tests_unchanged": True,
        "planning": {
            **parent["planning"],
            "success_rule": planning.RULE,
            "counted_interpretations": [planning.PART, planning.FULL],
            "joint_numerical_alone_sufficient": False,
        },
        "closed_gates": dict.fromkeys(v6.CLOSED, False),
        "confirmed_N": None,
        "immutability": "new version and design review required for any bound change",
        "sha256": bindings(),
    }


def verify(record, *, custody_root=None, grid=False):
    require(fingerprint(record) == fingerprint(expected()), "v7 freeze or bound material drift")
    require(fingerprint(read(RECHECK)) == fingerprint(published_counts()), "annotation count drift")
    require(fingerprint(read(MATERIALS / "controls.json")) == fingerprint(controls.run()), "control drift")
    if grid:
        require(
            fingerprint(read(MATERIALS / "sizing-control.json")) == fingerprint(controls.grid_check()),
            "sizing control drift",
        )
    if custody_root is not None:
        check_custody(custody_root)
    return {
        "scope": "design_and_snapshot_consistency_only",
        "design_frozen": True,
        "bound_files": len(record["sha256"]),
        "private_recheck": custody_root is not None,
        "sizing_control_replayed": grid,
        "confirmed_N": None,
        **dict.fromkeys(v6.CLOSED, False),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--custody", type=Path, help="Optional local project 59 custody root.")
    parser.add_argument("--grid", action="store_true", help="Replay the two full synthetic sizing cells.")
    args = parser.parse_args()
    print(
        json.dumps(verify(read(FREEZE), custody_root=args.custody, grid=args.grid), indent=2, sort_keys=True)
    )

"""Audit a local design snapshot. Does not contact the platform, sign a study or issue approval."""

from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from benchmark.pace_research.design_followup import (
    contract,
    limits,
    opportunity,
    readers,
    reconcile,
    verification,
)
from benchmark.pace_research.design_review import analysis as a
from benchmark.pace_research.design_review import calibration as c
from benchmark.pace_research.design_review import verify_v3
from benchmark.pace_research.design_review.audit import (
    R2,
    REPO,
    digest,
    read,
    require,
    source_path,
)
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.qa import label_studio_review as ls

OUTPUT = REPO / "docs/2026-12-21"
DRAFT = OUTPUT / "pace-confirmatory-protocol-v4.draft.json"
MATERIALS = OUTPUT / "v4"
ARTIFACTS = (
    "README.md",
    "contract.json",
    "fixed-gates.json",
    "form-smoke.json",
    "headroom.json",
    "limits.json",
    "priority.json",
    "reader-audit.json",
    "verification.json",
)


def verify_source_package(path):
    """Check an optional local handoff without making the original PDFs a repository dependency."""
    sources = read(R2 / "evidence_candidates.json")["records"]
    expected = {r["doi"].replace("/", "_") + ".pdf": r["pdf_sha256"] for r in sources}
    with ZipFile(path) as bundle:
        require(
            Counter(bundle.namelist()) == Counter([*expected, "README.txt"])
            and len(expected) == 8,
            "unexpected source package members",
        )
        for name, checksum in expected.items():
            require(
                sha256(bundle.read(name)).hexdigest() == checksum, "source PDF drift"
            )
        require(
            digest(path)
            == "6ff957fc3750ddf12e653e7ab3c96e0a60c879bc393fed3f360a2b719836f566",
            "source package or handoff note changed",
        )
    return len(expected)


def expected():
    parent = read(verify_v3.DRAFT)
    files = [
        verify_v3.DRAFT,
        readers.RECOVERY,
        reconcile.RECEIPT,
        OUTPUT / "pace-confirmatory-protocol-v4.md",
        OUTPUT / "pace-experiment-design-review-v4.md",
        OUTPUT / "pace-r2-third-reader-platform-preflight.md",
        *(MATERIALS / name for name in ARTIFACTS),
        *sorted(Path(__file__).resolve().parent.glob("*.py")),
        R2 / "template_overlap_audit_v3.json",
        *(R2 / f"review_package_{s}_provenance.json" for s in "AB"),
        *(
            REPO / p
            for p in (
                "eval/src/benchmark/qa/label_studio_review.py",
                "prenatal_rag/retrieval/bm25.py",
                "prenatal_rag/application/answer.py",
                "prenatal_rag/application/coverage_ack.py",
                "prenatal_rag/evidence/pace_package.py",
                "prenatal_rag/postcheck/claim_guard.py",
                "prenatal_rag/evidence/coverage_balance.py",
                "prenatal_rag/citation_syntax.py",
                "prenatal_rag/citations/backref.py",
                "tests/test_pace_design_followup.py",
                "tests/test_pace_review_export.py",
            )
        ),
    ]
    return {
        "schema_version": "pace-confirmatory-protocol-v4-draft",
        "date": "2026-12-21",
        "status": "unsigned_proposal_after_exposed_development_only",
        "scope": "fixed_mix_prenatal_question_answering_no_clinical_release",
        **{
            k: parent[k]
            for k in (
                "registered",
                "clinical_signoff",
                "statistical_signoff",
                "hidden_execution_allowed",
                "automatic_acceptance",
                "H2_supported",
                "primary_hypothesis",
                "exploratory_only",
                "arms",
                "common_search",
                "sampling",
                "estimand",
                "proposed_intersection",
                "planning",
                "unmet_before_confirmation",
            )
        },
        "evidence_review_passed": False,
        "pending_expert_records": {
            "third_initial_project": 59,
            "uploaded_questions": 27,
            "initial_annotations_at_upload": 0,
            "current_online_completion": None,
            "third_read_lock_verified": False,
            "workflow": "internal_sequential_account_password_rotation_procedural_blinding",
            "prior_list_positions": 449,
            "adjudication_project_released": False,
            "approved_development_gold": 0,
            "answer_pilot_observed": False,
        },
        "prespecified_for_v4_review": {
            "retrieval": "plan_search_facets",
            "answer_facets_after_selection": "decompose_question",
            "old_all_queries_answer_contract": "development_sensitivity_only",
            "original_P_S_only": True,
            "roles": ["guideline"],
            "comparison_intent": False,
            "freeze_eligibility_before_repetitions": True,
            "development_controls_only": [
                *parent["additional_development_contrasts"],
                "S_reorder_only",
                "P_role_coverage_by_primary_bonus",
                "direct_only",
                "canonical_direct_only",
                "P_without_similarity",
                "fixed_draft_citation_binding",
            ],
            "pre_generation_opportunity": [
                "neither",
                "P_only",
                "both_identical",
                "both_different",
            ],
            "added_R2_search_texts_for_exclusion": 14,
            "independence_or_semantic_equivalence_inferred": False,
            "requires_joint_pilot_distribution_including_family_log_factors": True,
            "parameter_grid_is_an_illustration_only": True,
        },
        "diagnostic_snapshot_sha256": {
            str(p.relative_to(REPO)): digest(source_path(str(p.relative_to(REPO))))
            for p in files
        },
    }


def check_platform_snapshot():
    saved = read(reconcile.RECEIPT)
    roster = saved["task_id_by_worksheet"]
    tasks = ls.build_r2_third_initial_tasks()
    require(
        digest(reconcile.RECEIPT) == reconcile.RECEIPT_SHA256
        and saved == ls._third_receipt(59, roster)
        and set(roster) == {t["data"]["worksheet_code"] for t in tasks}
        and set(roster.values()) == set(range(9304, 9331)),
        "wrong project, worksheet or template",
    )
    smoke = read(MATERIALS / "form-smoke.json")
    require(
        all(smoke[k] == saved[k] for k in ("tasks_sha256", "label_config_sha256"))
        and smoke["clinical_judgments_created"] == 0
        and smoke["production_upload_receipt"] is False,
        "disposable smoke record drift",
    )
    ls._validate_config(reconcile.config())


def check_simulation(data):
    require(
        data["bootstrap_draws"] == a.DRAWS
        and data["bootstrap_seed"] == a.SEED
        and data["confirmed_N"] is None
        and not data["hidden_execution_allowed"]
        and data["gate_percent"] == opportunity.GATE
        and data["conditional_both_weights_S_then_P"] == opportunity.BOTH,
        "simulation assumptions changed",
    )
    rows = data["rows"]
    wanted = Counter(
        (s * 60, name) for s in opportunity.SCALES for name in opportunity.SCENARIOS
    )
    require(
        Counter((r["N"], r["scenario"]) for r in rows) == wanted,
        "incomplete stress grid",
    )
    for r in rows:
        n, w = r["N"], r["worlds"]
        p = r["parameters"]
        require(
            w == c.WORLDS
            and r["seed"] == opportunity.SEED
            and sum(r["simulated_gate_counts_questions"].values())
            == n * w * len(a.VARIANTS)
            and set(r["simulated_gate_counts_questions"]) == set(opportunity.GATE)
            and all(p[k] == v for k, v in opportunity.SCENARIOS[r["scenario"]].items()),
            "fixed gate counts or settings differ",
        )
        law, s, z = opportunity._law(p["added_risk"], p["same_inputs"])
        require(
            r["pre_loss_law_S_then_P"] == {k: round(v, 9) for k, v in law.items()}
            and all(
                abs(
                    r["pre_loss_P_minus_S"][key]
                    - sum(q * (z[i, j] - s[i, j]) for i, q in enumerate(law.values()))
                )
                < 1e-10
                for j, key in enumerate(a.METRICS)
            ),
            "mean contrast or law changed",
        )
        joint = r["v3_joint_passed"]
        require(
            0 <= joint <= r["v2_joint_passed"] <= r["point_target_passed"] <= w
            and all(joint <= r["v3_each_passed"][key] <= w for key in a.METRICS)
            and r["joint_rate"] == joint / w
            and r["simultaneous_MC_lower"]
            == c.planning_lower_bound(joint, w, len(rows)),
            "incompatible decision rates",
        )


def check_priority(data):
    require(
        data["external_calls"] == 0
        and data["old_store_digests_unchanged"] is True
        and data["hidden_execution_allowed"] is False,
        "unexpected scope",
    )
    panels = data["panels"]
    counts = {
        "development50": (50, 22, 12),
        "exposed_PRE12": (12, 7, 4),
        "same_15_original_pools_two_GA_inputs": (30, 1, 0),
        "R2_author_anchors_year_screen_only": (27, 6, 6),
    }
    require(panels.keys() == counts.keys(), "missing panel")
    for name, (n, p, s) in counts.items():
        panel = panels[name]
        calls, contrasts = panel["first_calls"], panel["contrasts"]
        require(
            panel["questions"] == n
            and sum(panel["feasible_direct_counts"].values()) == n
            and calls["P"] == calls["D"] == calls["D_no_cap"] == p
            and calls["S"] == calls["S_reorder_only"] == s
            and contrasts["P_vs_D"]["same_eligibility"] == n
            and contrasts["P_vs_S"]["both_reached"] == s
            and contrasts["S_vs_S_reorder_only"]["different_sets"] == 0,
            "unexpected eligibility or membership",
        )
        for k, v in panel["facets_on_reached_questions"].items():
            require(
                v["all"]
                == v["explicit_gap"]
                + v["covered_with_direct"]
                + v["covered_without_direct"]
                and v["all"] >= calls[k],
                "facets do not partition the called questions",
            )
    require(
        read(MATERIALS / "headroom.json") == opportunity.headroom(panels),
        "opportunity bound drift",
    )


def verify(draft, *, full=False):
    require(
        fingerprint(draft) == fingerprint(expected()),
        "v4 unsigned status, plan or binding drift",
    )
    parent = verify_v3.verify(read(verify_v3.DRAFT), full=full)
    check_platform_snapshot()
    check_simulation(read(MATERIALS / "fixed-gates.json"))
    check_priority(read(MATERIALS / "priority.json"))
    require(
        readers.audit() == read(MATERIALS / "reader-audit.json"), "reader audit drift"
    )
    require(limits.run() == read(MATERIALS / "limits.json"), "pairing bound drift")
    require(
        verification.run() == read(MATERIALS / "verification.json"),
        "fixed drafts drift",
    )
    if full:
        from benchmark.pace_research.design_followup import priority

        require(contract.run() == read(MATERIALS / "contract.json"), "contract drift")
        require(
            priority.run() == read(MATERIALS / "priority.json"), "old pool replay drift"
        )
        require(
            opportunity.run() == read(MATERIALS / "fixed-gates.json"),
            "fixed-gate simulation drift",
        )
    return {
        "scope": "offline_snapshot_no_live_project_status_or_reviewer_authentication",
        "full_local_replay": full,
        "v3_files": parent["snapshot_files"],
        "v4_files": len(draft["diagnostic_snapshot_sha256"]),
        "simulation_cells_v3": parent["simulation_cells"],
        "simulation_cells_v4": len(read(MATERIALS / "fixed-gates.json")["rows"]),
        "initial_upload_tasks": 27,
        "third_read_lock_verified": False,
        "pending_adjudication": parent["pending_adjudication"],
        "clinical_gold": 0,
        **{
            k: parent[k]
            for k in (
                "actual_hidden_questions",
                "confirmed_N",
                "clinical_signoff",
                "statistical_signoff",
                "hidden_execution_allowed",
                "H2_supported",
            )
        },
        "evidence_review_passed": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--raw-a", type=Path)
    parser.add_argument("--raw-b", type=Path)
    parser.add_argument("--source-zip", type=Path)
    args = parser.parse_args()
    require(
        bool(args.raw_a) == bool(args.raw_b),
        "need both historical exports for external check",
    )
    result = verify(read(DRAFT), full=args.full)
    if args.raw_a:
        readers.cross_check_originals(args.raw_a, args.raw_b)
    result["separately_matched_original_AB_exports"] = bool(args.raw_a)
    result["separately_matched_local_PDFs"] = (
        verify_source_package(args.source_zip) if args.source_zip else None
    )
    print(json.dumps(result, indent=2))

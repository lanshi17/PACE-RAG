"""Tests for rewrite proposal audit and candidate packaging."""

from __future__ import annotations

import json
from pathlib import Path

from pace_rag_eval.development_pilot_rewrite_audit import audit
from pace_rag_eval.development_pilot_rewrite_candidates import build_candidates


def _parsed_payload() -> dict:
    ce = {
        "candidate_evidence_ids": ["E-GROWTH", "E-REPORT", "E-CALIPER"],
        "reused_history_question_id": "PU-L1-019",
        "change_axis": "chart_instruction_concordance",
        "new_base_conditions": {
            "exam": "fetal_biometry",
            "purpose": ["gestational_age", "size_assessment"],
            "chart_instruction_concordance": "different",
        },
        "new_condition_conditions": {
            "exam": "fetal_biometry",
            "purpose": ["gestational_age", "size_assessment"],
            "chart_instruction_concordance": "same",
        },
        "new_invariant_conditions": {
            "exam": "fetal_biometry",
            "purpose": ["gestational_age", "size_assessment"],
            "chart_instruction_concordance": "different",
        },
        "new_base_question": "base question",
        "new_condition_question": "condition question",
        "new_invariant_question": "invariant question",
        "rewrite_basis": "basis",
    }
    ga = {
        "candidate_evidence_ids": ["E-AMNIO"],
        "reused_history_question_id": "PU-L4-004",
        "change_axis": "dating_source",
        "new_base_conditions": {
            "procedure": "amniocentesis",
            "gestational_age_days": 122,
            "dating_source": "reliable_lmp",
        },
        "new_condition_conditions": {
            "procedure": "amniocentesis",
            "gestational_age_days": 122,
            "dating_source": "first_trimester_crl_ultrasound",
        },
        "new_invariant_conditions": {
            "procedure": "amniocentesis",
            "gestational_age_days": 122,
            "dating_source": "reliable_lmp",
        },
        "new_base_question": "base question",
        "new_condition_question": "condition question",
        "new_invariant_question": "invariant question",
        "rewrite_basis": "basis",
    }
    return {"R2-DEV-CE-02": ce, "R2-DEV-GA-01": ga}


def test_rewrite_audit_blocks_ga01_and_passes_ce02(tmp_path: Path) -> None:
    parsed_path = tmp_path / "parsed.json"
    parsed_path.write_text(json.dumps(_parsed_payload(), ensure_ascii=False), encoding="utf-8")
    report = audit(parsed_path=parsed_path)
    assert report["status"] == "blocked_rewrite_condition_discriminability"
    assert report["needs_revision_families"] == ["R2-DEV-GA-01"]
    rows = {row["family_id"]: row for row in report["rows"]}
    assert rows["R2-DEV-CE-02"]["status"] == "pass_structural_and_linkage"
    assert all(rows["R2-DEV-CE-02"]["structural_checks"].values())
    assert rows["R2-DEV-GA-01"]["status"] == "needs_revision"
    assert rows["R2-DEV-GA-01"]["issue"]["code"] == "fail_condition_change_not_answer_changing"
    assert rows["R2-DEV-GA-01"]["structural_checks"]["evidence_store_anchors"] is True


def test_rewrite_candidates_package_keeps_only_approved_family_ready(tmp_path: Path) -> None:
    parsed_path = tmp_path / "parsed.json"
    parsed_path.write_text(json.dumps(_parsed_payload(), ensure_ascii=False), encoding="utf-8")
    report = build_candidates(parsed_path)
    assert report["status"] == "one_ready_one_blocked"
    assert report["candidate_families"] == 1
    assert report["blocked_families"] == 1
    assert report["records"][0]["scenario_family_id"] == "R2-DEV-CE-02"
    assert report["records"][0]["gold_review_project_id"] == 123
    assert report["records"][0]["candidate_package_only"] is True
    assert report["records"][0]["gold_frozen"] is False
    assert report["blocked"][0]["family_id"] == "R2-DEV-GA-01"
    assert report["blocked"][0]["required_revision_project"] == 122
    assert report["canonical_dev_families_modified"] is False
    assert report["gold_inferred"] is False

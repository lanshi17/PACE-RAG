"""Tests for VC-08/VC-09 missing-source review, gold draft, and review finalize."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pace_rag_eval.development_pilot_supplementary_missing_source_gold_draft import build_draft
from pace_rag_eval.development_pilot_supplementary_missing_source_gold_review_finalize import build as build_review_result
from pace_rag_eval.development_pilot_supplementary_missing_source_review_compare import compare

FAMILIES = ("R2-DEV-VC-08", "R2-DEV-VC-09")
VARIANTS = ("base", "condition_change", "invariant_control")
FIELDS = ("scope_validity", "required_obligations", "forbidden_assertions", "change_axis_judgment", "decision_basis", "uncertainty_reason")


def _fixture(tmp_path: Path, *, differ: bool = True) -> tuple[Path, Path, Path, Path]:
    exports, receipts = {}, {}
    for tag, project_id, base_id in (("a", 167, 17485), ("b", 168, 17491)):
        export = []
        receipt = {
            "schema_version": f"pace-dev-pilot-supplementary-missing-source-review-{tag}-upload-v1",
            "project_id": project_id,
            "tasks": 6,
            "task_id_by_worksheet_code": {},
        }
        idx = 0
        for fam in FAMILIES:
            for variant in VARIANTS:
                task_id = base_id + idx
                idx += 1
                code = f"rw-miss-{fam.lower().replace('r2-dev-', '')}-{variant}-{tag}-01"
                receipt["task_id_by_worksheet_code"][code] = task_id
                values = {f: [f"{f} value {tag if differ else 'same'}"] for f in FIELDS}
                if not differ:
                    values = {f: [f"{f} value"] for f in FIELDS}
                result = [{"from_name": f, "value": {"text": values[f]}} for f in FIELDS]
                export.append({
                    "id": task_id,
                    "data": {"worksheet_code": code, "family_id": fam, "variant_type": variant},
                    "annotations": [{"id": task_id + 1, "was_cancelled": False, "result": result}],
                })
        ep = tmp_path / f"{tag}.json"
        rp = tmp_path / f"{tag}-receipt.json"
        ep.write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")
        rp.write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
        exports[tag] = ep
        receipts[tag] = rp
    return exports["a"], exports["b"], receipts["a"], receipts["b"]


def test_missing_source_compare_reports_text_differences(tmp_path: Path) -> None:
    a, b, ar, br = _fixture(tmp_path)
    report = compare(a, b, ar, br)
    assert report["status"] == "a_b_text_differences_require_substantive_adjudication"
    assert report["family_count"] == 2
    assert report["variant_key_count"] == 6
    assert report["difference_field_count"] == 36


def test_missing_source_compare_exact_agreement(tmp_path: Path) -> None:
    a, b, ar, br = _fixture(tmp_path, differ=False)
    report = compare(a, b, ar, br)
    assert report["status"] == "a_b_exact_agreement_pending_adjudication_and_gold_review"
    assert report["difference_field_count"] == 0


def test_missing_source_compare_missing_export_fails(tmp_path: Path) -> None:
    a, b, ar, br = _fixture(tmp_path)
    with pytest.raises(FileNotFoundError):
        compare(tmp_path / "missing.json", b, ar, br)


def test_missing_source_gold_draft_has_six_questions() -> None:
    draft = build_draft()
    assert draft["status"] == "2_families_6_variants_gold_rubric_draft_pending_gold_review_and_clinical_signoff"
    assert len(draft["questions"]) == 6
    assert {q["family_id"] for q in draft["questions"]} == set(FAMILIES)
    for q in draft["questions"]:
        assert q["source_locators"]
        assert q["required_obligations"]
        assert q["forbidden_assertions"]
        assert q["caveats"]


def test_missing_source_gold_review_finalize_all_passed() -> None:
    result = build_review_result()
    assert result["status"] == "all_6_missing_source_gold_rubrics_review_passed_pending_clinical_signoff"
    assert result["pass_count"] == 6
    assert result["question_count"] == 6
    assert result["gold_frozen"] is False
    assert result["hidden_execution_allowed"] is False

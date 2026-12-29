"""Tests for CE-02 rewrite gold-rubric A/B comparison."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pace_rag_eval.development_pilot_ce02_gold_review_compare import compare_reviews

VARIANTS = ("base", "condition_change", "invariant_control")
A_CODES = {
    "base": "rw-ce-02-base-01",
    "condition_change": "rw-ce-02-condition_change-01",
    "invariant_control": "rw-ce-02-invariant_control-01",
}
B_CODES = {
    "base": "rw-ce-02-b-base-01",
    "condition_change": "rw-ce-02-b-condition_change-01",
    "invariant_control": "rw-ce-02-b-invariant_control-01",
}
BASE_VALUES = {
    "applicability": ["E-GROWTH=Applicable", "E-REPORT=Applicable", "E-CALIPER=Applicable"],
    "required_obligations": ["O1", "O2"],
    "forbidden_assertions": ["F1"],
    "conditional_change_obligations": ["无"],
    "invariant_obligations": ["无"],
    "decision_basis": ["basis A"],
    "uncertainty_reason": ["无"],
    "minutes": ["未知"],
}


def _write_review(tmp_path: Path, *, project_id: int, schema: str, codes: dict[str, str], overrides: dict[str, list[str]] | None = None) -> tuple[Path, Path]:
    id_base = 1 if project_id == 123 else 4
    receipt = {
        "schema_version": schema,
        "project_id": project_id,
        "tasks": 3,
        "task_id_by_worksheet_code": {},
    }
    tasks = []
    for index, variant in enumerate(VARIANTS, 1):
        code = codes[variant]
        task_id = id_base + index
        receipt["task_id_by_worksheet_code"][code] = task_id
        values = dict(BASE_VALUES)
        if variant == "condition_change":
            values["conditional_change_obligations"] = ["C1"]
        if variant == "invariant_control":
            values["invariant_obligations"] = ["I1"]
        if overrides and variant in overrides:
            values["required_obligations"] = overrides[variant]
        result = [
            {"from_name": name, "value": {"text": lines}}
            for name, lines in values.items()
        ]
        tasks.append(
            {
                "id": task_id,
                "data": {"worksheet_code": code, "variant_type": variant},
                "annotations": [{"id": 100 + task_id, "was_cancelled": False, "result": result}],
            }
        )
    export_path = tmp_path / f"export-{project_id}.json"
    receipt_path = tmp_path / f"receipt-{project_id}.json"
    export_path.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
    return export_path, receipt_path


def test_a_b_agree(tmp_path: Path) -> None:
    a_export, a_receipt = _write_review(
        tmp_path,
        project_id=123,
        schema="pace-dev-pilot-rewrite-ce02-gold-review-upload-v1",
        codes=A_CODES,
    )
    b_export, b_receipt = _write_review(
        tmp_path,
        project_id=124,
        schema="pace-dev-pilot-rewrite-ce02-gold-review-b-upload-v1",
        codes=B_CODES,
    )
    report = compare_reviews(a_export, b_export, a_receipt, b_receipt)
    assert report["status"] == "a_b_agree_pending_arbitration_and_signoff"
    assert report["difference_field_count"] == 0
    assert report["gold_frozen"] is False


def test_a_b_disagree(tmp_path: Path) -> None:
    a_export, a_receipt = _write_review(
        tmp_path,
        project_id=123,
        schema="pace-dev-pilot-rewrite-ce02-gold-review-upload-v1",
        codes=A_CODES,
    )
    b_export, b_receipt = _write_review(
        tmp_path,
        project_id=124,
        schema="pace-dev-pilot-rewrite-ce02-gold-review-b-upload-v1",
        codes=B_CODES,
        overrides={"base": ["O1", "O2", "O3"]},
    )
    report = compare_reviews(a_export, b_export, a_receipt, b_receipt)
    assert report["status"] == "a_b_disagree_arbitration_required"
    assert report["difference_field_count"] == 1


def test_missing_b_export_fails_closed(tmp_path: Path) -> None:
    a_export, a_receipt = _write_review(
        tmp_path,
        project_id=123,
        schema="pace-dev-pilot-rewrite-ce02-gold-review-upload-v1",
        codes=A_CODES,
    )
    _, b_receipt = _write_review(
        tmp_path,
        project_id=124,
        schema="pace-dev-pilot-rewrite-ce02-gold-review-b-upload-v1",
        codes=B_CODES,
    )
    with pytest.raises(FileNotFoundError):
        compare_reviews(a_export, tmp_path / "missing-b.json", a_receipt, b_receipt)


def test_placeholder_equivalent_does_not_count_as_difference(tmp_path: Path) -> None:
    a_export, a_receipt = _write_review(
        tmp_path,
        project_id=123,
        schema="pace-dev-pilot-rewrite-ce02-gold-review-upload-v1",
        codes=A_CODES,
    )
    b_export, b_receipt = _write_review(
        tmp_path,
        project_id=124,
        schema="pace-dev-pilot-rewrite-ce02-gold-review-b-upload-v1",
        codes=B_CODES,
    )
    b_rows = json.loads(b_export.read_text(encoding="utf-8"))
    for item in b_rows[0]["annotations"][0]["result"]:
        if item["from_name"] == "uncertainty_reason":
            item["value"]["text"] = ["N/A"]
        if item["from_name"] == "forbidden_assertions":
            item["value"]["text"] = ["F1", "N/A"]
    b_export.write_text(json.dumps(b_rows, ensure_ascii=False), encoding="utf-8")
    report = compare_reviews(a_export, b_export, a_receipt, b_receipt)
    assert report["status"] == "a_b_agree_pending_arbitration_and_signoff"
    assert report["difference_field_count"] == 0

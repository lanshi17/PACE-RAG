"""Tests for project-125 stratum mapping/predeclaration validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pace_rag_eval.development_pilot_stratum_mapping_finalize import finalize_mapping

DIMS = {
    "GA": ["exact_boundary", "straddling_interval", "within_window_control"],
    "PM": ["population_scope", "technical_feasibility", "method_reference_compatibility"],
    "UN": ["missing_condition", "partial_information", "sufficient_information_control"],
    "VC": ["version_scope", "confirmed_same_scope_conflict", "apparent_scope_difference", "missing_source_behavior"],
    "CE": ["same_source_complement", "duplicate_origin", "budget_competition"],
}


def _fixture(tmp_path: Path, *, drop_dim: str | None = None) -> tuple[Path, Path]:
    receipt = {
        "schema_version": "pace-dev-pilot-stratum-mapping-review-upload-v1",
        "project_id": 125,
        "tasks": 5,
        "task_id_by_task_layer": {},
    }
    tasks = []
    task_ids = {}
    for index, (layer, dims) in enumerate(DIMS.items(), 1):
        task_id = 200 + index
        task_ids[layer] = task_id
        receipt["task_id_by_task_layer"][layer] = task_id
        listed_dims = [d for d in dims if d != drop_dim]
        values = {
            "family_assignments": [f"R2-DEV-{layer}-01 | {layer} | {dims[0]} | draft | rationale"],
            "missing_coverage_dimensions": [f"{d} | 0 | 2 | notes" for d in listed_dims],
            "supplementary_family_specs": ["无"],
            "rationale": ["rationale"],
            "uncertainty_reason": ["无"],
            "minutes": ["未知"],
        }
        result = [{"from_name": name, "value": {"text": lines}} for name, lines in values.items()]
        tasks.append({
            "id": task_id,
            "data": {"task_id": layer},
            "annotations": [{"id": 300 + index, "was_cancelled": False, "result": result}],
        })
    export_path = tmp_path / "export.json"
    receipt_path = tmp_path / "receipt.json"
    export_path.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
    return export_path, receipt_path


def test_mapping_finalize_success(tmp_path: Path) -> None:
    export, receipt = _fixture(tmp_path)
    report = finalize_mapping(export, receipt)
    assert report["status"] == "mapping_and_predeclaration_captured_pending_freeze_and_exposure_update"
    assert report["family_assignment_count"] == 5
    assert report["missing_dimension_count"] == 16
    assert report["supplementary_spec_count"] == 0
    assert report["gold_frozen"] is False


def test_mapping_finalize_rejects_missing_dimension(tmp_path: Path) -> None:
    export, receipt = _fixture(tmp_path, drop_dim="within_window_control")
    with pytest.raises(ValueError, match="missing_coverage_dimensions must cover all task dimensions"):
        finalize_mapping(export, receipt)

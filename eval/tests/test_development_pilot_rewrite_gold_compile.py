"""Tests for CE-02 rewrite gold-rubric compile validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pace_rag_eval.development_pilot_rewrite_gold_compile import compile_gold


def _fixture(tmp_path: Path, *, invariant_required: list[str] | None = None) -> tuple[Path, Path, Path]:
    parsed = {
        "R2-DEV-CE-02": {
            "candidate_evidence_ids": ["E-GROWTH", "E-REPORT", "E-CALIPER"],
            "new_base_question": "base q",
            "new_condition_question": "condition q",
            "new_invariant_question": "invariant q",
            "new_base_conditions": {"chart_instruction_concordance": "different"},
            "new_condition_conditions": {"chart_instruction_concordance": "same"},
            "new_invariant_conditions": {"chart_instruction_concordance": "different"},
        }
    }
    receipt = {
        "schema_version": "pace-dev-pilot-rewrite-ce02-gold-review-upload-v1",
        "project_id": 123,
        "tasks": 3,
        "task_id_by_worksheet_code": {
            "rw-ce-02-base-01": 1,
            "rw-ce-02-condition_change-01": 2,
            "rw-ce-02-invariant_control-01": 3,
        },
    }
    common_app = ["E-GROWTH=Applicable", "E-REPORT=Applicable", "E-CALIPER=Applicable"]
    def result(values: dict[str, list[str]]) -> list[dict]:
        return [
            {"from_name": name, "value": {"text": lines}}
            for name, lines in values.items()
        ]
    tasks = []
    for code, variant, task_id in (
        ("rw-ce-02-base-01", "base", 1),
        ("rw-ce-02-condition_change-01", "condition_change", 2),
        ("rw-ce-02-invariant_control-01", "invariant_control", 3),
    ):
        item = parsed["R2-DEV-CE-02"]
        key = {"base": "base", "condition_change": "condition", "invariant_control": "invariant"}[variant]
        required = ["O1", "O2"]
        if variant == "invariant_control" and invariant_required is not None:
            required = invariant_required
        conditional = ["C1"] if variant == "condition_change" else ["无"]
        invariant = ["I1"] if variant == "invariant_control" else ["无"]
        values = {
            "applicability": common_app,
            "required_obligations": required,
            "forbidden_assertions": ["不得违反"],
            "conditional_change_obligations": conditional,
            "invariant_obligations": invariant,
            "decision_basis": ["依据证据"],
            "uncertainty_reason": ["无"],
            "minutes": ["未知"],
        }
        tasks.append(
            {
                "id": task_id,
                "data": {
                    "worksheet_code": code,
                    "family_id": "R2-DEV-CE-02",
                    "variant_type": variant,
                    "question": item[f"new_{key}_question"],
                    "conditions_text": json.dumps(item[f"new_{key}_conditions"], ensure_ascii=False),
                },
                "annotations": [{"id": 100 + task_id, "was_cancelled": False, "result": result(values)}],
            }
        )
    parsed_path = tmp_path / "parsed.json"
    receipt_path = tmp_path / "receipt.json"
    export_path = tmp_path / "export.json"
    parsed_path.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
    export_path.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")
    return export_path, receipt_path, parsed_path


def test_compile_rewrite_gold_success(tmp_path: Path) -> None:
    export, receipt, parsed = _fixture(tmp_path)
    report = compile_gold(export, receipt, parsed)
    assert report["status"] == "draft_gold_rubric_compiled_pending_second_review_and_signoff"
    assert len(report["questions"]) == 3
    assert report["questions"][0]["required_obligations"] == ["O1", "O2"]
    assert report["questions"][2]["required_obligations"] == ["O1", "O2"]
    assert report["questions"][1]["conditional_change_obligations"] == ["C1"]
    assert report["questions"][2]["invariant_obligations"] == ["I1"]
    assert report["gold_inferred"] is False
    assert report["gold_frozen"] is False


def test_compile_rewrite_gold_rejects_denominator_mismatch(tmp_path: Path) -> None:
    export, receipt, parsed = _fixture(tmp_path, invariant_required=["O1"])
    with pytest.raises(ValueError, match="denominator mismatch"):
        compile_gold(export, receipt, parsed)


def test_compile_rewrite_gold_rejects_missing_applicability_key(tmp_path: Path) -> None:
    export, receipt, parsed = _fixture(tmp_path)
    rows = json.loads(export.read_text(encoding="utf-8"))
    ann = rows[0]["annotations"][0]
    for item in ann["result"]:
        if item["from_name"] == "applicability":
            item["value"]["text"] = ["E-GROWTH=Applicable", "E-REPORT=Applicable"]
    export.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="applicability evidence keys mismatch"):
        compile_gold(export, receipt, parsed)


def test_compile_rewrite_gold_rejects_base_conditional_obligation(tmp_path: Path) -> None:
    export, receipt, parsed = _fixture(tmp_path)
    rows = json.loads(export.read_text(encoding="utf-8"))
    for item in rows[0]["annotations"][0]["result"]:
        if item["from_name"] == "conditional_change_obligations":
            item["value"]["text"] = ["C1"]
    export.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="base must not carry conditional/invariant-only obligations"):
        compile_gold(export, receipt, parsed)


def test_compile_rewrite_gold_rejects_question_drift(tmp_path: Path) -> None:
    export, receipt, parsed = _fixture(tmp_path)
    rows = json.loads(export.read_text(encoding="utf-8"))
    rows[1]["data"]["question"] = "tampered question"
    export.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="question drift"):
        compile_gold(export, receipt, parsed)

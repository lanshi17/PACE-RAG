from __future__ import annotations

import json
from pathlib import Path

import pytest

from pace_rag_eval.development_pilot_supplementary_gold_review_finalize import build_result, normalize_decision

FIELDS = ("rubric_decision", "required_obligations_review", "forbidden_assertions_review", "conditional_invariant_alignment", "source_support_assessment", "decision_basis", "uncertainty_reason")


def test_normalize_decision() -> None:
    assert normalize_decision("通过") == "pass"
    assert normalize_decision("通过。") == "pass"
    assert normalize_decision("通过，无需修改") == "pass"
    assert normalize_decision("pass, needs no revision") == "pass"
    assert normalize_decision("需修改") == "revise"
    assert normalize_decision("拒绝") == "reject"
    assert normalize_decision("待定") == "unrecognized"


def test_build_result_passes(tmp_path: Path) -> None:
    tasks = []
    rows = []
    mapping = {}
    for i in range(1, 16):
        fid = f"R2-DEV-F{i:02d}"
        code = f"code-{i}"
        data = {
            "worksheet_code": code, "family_id": fid, "variant_type": "base",
            "source_locators_text": json.dumps({"draft_question_id": f"{fid}-01"}),
        }
        tasks.append({"data": data})
        mapping[code] = i
        vals = {f: ["ok"] for f in FIELDS}
        vals["rubric_decision"] = ["通过"]
        rows.append({
            "id": i, "data": data,
            "annotations": [{"id": i + 100, "was_cancelled": False, "result": [{"from_name": f, "value": {"text": vals[f]}} for f in FIELDS]}],
        })
    tp = tmp_path / "tasks.json"; ep = tmp_path / "export.json"; rp = tmp_path / "receipt.json"
    tp.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")
    ep.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    rp.write_text(json.dumps({"schema_version": "pace-dev-pilot-supplementary-gold-review-upload-v1", "project_id": 152, "tasks": 15, "task_id_by_worksheet_code": mapping}), encoding="utf-8")
    report = build_result(ep, rp, tp)
    assert report["status"] == "all_15_gold_rubrics_review_passed_pending_clinical_signoff"
    assert report["decision_counts"]["pass"] == 15


def test_build_result_missing_annotation_fails_closed(tmp_path: Path) -> None:
    tasks = [{"data": {"worksheet_code": f"c{i}", "family_id": f"R2-DEV-F{i:02d}", "variant_type": "base", "source_locators_text": "{}"}} for i in range(1, 16)]
    rows = [{"id": i, "data": tasks[i - 1]["data"], "annotations": []} for i in range(1, 16)]
    tp = tmp_path / "tasks.json"; ep = tmp_path / "export.json"; rp = tmp_path / "receipt.json"
    tp.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")
    ep.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    rp.write_text(json.dumps({"schema_version": "pace-dev-pilot-supplementary-gold-review-upload-v1", "project_id": 152, "tasks": 15, "task_id_by_worksheet_code": {f"c{i}": i for i in range(1, 16)}}), encoding="utf-8")
    with pytest.raises(ValueError):
        build_result(ep, rp, tp)

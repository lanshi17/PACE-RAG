"""Tests for 19-family re-sourced double-review A/B comparison."""

from __future__ import annotations

import json
from pathlib import Path

from pace_rag_eval.development_pilot_supplementary_resourced_review_compare import compare

FAMILIES = [f"R2-DEV-T{i:02d}" for i in range(19)]
VARIANTS = ("base", "condition_change", "invariant_control")
FIELDS = ("scope_validity", "required_obligations", "forbidden_assertions", "change_axis_judgment", "decision_basis", "uncertainty_reason")


def _fixture(tmp_path: Path, *, change_one: bool = False) -> tuple[Path, Path, Path, Path]:
    exports = {}; receipts = {}
    for tag, project_id, base_id in (("A", 143, 60000), ("B", 144, 61000)):
        export = []; receipt = {"schema_version": f"pace-dev-pilot-supplementary-resourced-double-review-{tag.lower()}-upload-v1", "project_id": project_id, "tasks": 57, "task_id_by_worksheet_code": {}}
        idx = 0
        for fam in FAMILIES:
            for variant in VARIANTS:
                idx += 1; task_id = base_id + idx
                code = f"rw-{fam.lower()}-{variant}-{tag.lower()}-01"
                receipt["task_id_by_worksheet_code"][code] = task_id
                values = {f: [f"{f} value"] for f in FIELDS}
                if change_one and tag == "B" and idx == 1:
                    values["scope_validity"] = ["different"]
                result = [{"from_name": f, "value": {"text": values[f]}} for f in FIELDS]
                export.append({"id": task_id, "data": {"worksheet_code": code, "family_id": fam, "variant_type": variant}, "annotations": [{"id": task_id + 1, "was_cancelled": False, "result": result}]})
        ep = tmp_path / f"{tag}.json"; rp = tmp_path / f"{tag}-receipt.json"
        ep.write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")
        rp.write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
        exports[tag] = ep; receipts[tag] = rp
    return exports["A"], exports["B"], receipts["A"], receipts["B"]


def test_compare_disagree(tmp_path: Path) -> None:
    a, b, ar, br = _fixture(tmp_path, change_one=True)
    report = compare(a, b, ar, br)
    assert report["status"] == "a_b_disagree_arbitration_required"
    assert report["family_count"] == 19
    assert report["variant_key_count"] == 57
    assert report["difference_field_count"] == 1


def test_compare_missing_export_fails_closed(tmp_path: Path) -> None:
    a, b, ar, br = _fixture(tmp_path)
    import pytest
    with pytest.raises(FileNotFoundError):
        compare(tmp_path / "missing.json", b, ar, br)

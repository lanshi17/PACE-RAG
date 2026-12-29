from __future__ import annotations

import json
from pathlib import Path

import pytest

from pace_rag_eval.development_pilot_supplementary_revisions_compare import compare

FAMILIES = [f"R2-DEV-T{i:02d}" for i in range(8)]
VARIANTS = ("base", "condition_change", "invariant_control")
FIELDS = ("scope_validity", "required_obligations", "forbidden_assertions", "change_axis_judgment", "decision_basis", "uncertainty_reason")


def _fixture(tmp_path: Path, *, change_one: bool = False):
    paths = {}
    for tag, pid, base in (("a", 148, 70000), ("b", 149, 71000)):
        rows = []; receipt = {
            "schema_version": f"pace-dev-pilot-supplementary-resourced-revisions-review-{tag}-upload-v1",
            "project_id": pid, "tasks": 24, "task_id_by_worksheet_code": {},
        }
        idx = 0
        for fid in FAMILIES:
            for vt in VARIANTS:
                idx += 1; tid = base + idx; code = f"c-{fid}-{vt}-{tag}-{idx}"
                receipt["task_id_by_worksheet_code"][code] = tid
                vals = {f: [f"{f} value"] for f in FIELDS}
                if change_one and tag == "b" and idx == 1:
                    vals["scope_validity"] = ["different"]
                rows.append({
                    "id": tid,
                    "data": {"worksheet_code": code, "family_id": fid, "variant_type": vt},
                    "annotations": [{"id": tid + 1, "was_cancelled": False, "result": [{"from_name": f, "value": {"text": vals[f]}} for f in FIELDS]}],
                })
        ep = tmp_path / f"{tag}.json"; rp = tmp_path / f"{tag}-receipt.json"
        ep.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        rp.write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
        paths[tag] = (ep, rp)
    return paths["a"][0], paths["b"][0], paths["a"][1], paths["b"][1]


def test_compare_exact_match(tmp_path: Path) -> None:
    ea, eb, ra, rb = _fixture(tmp_path)
    report = compare("v1", export_a=ea, export_b=eb, receipt_a=ra, receipt_b=rb)
    assert report["status"] == "a_b_annotations_complete_exact_match"
    assert report["family_count"] == 8 and report["variant_key_count"] == 24
    assert report["difference_field_count"] == 0


def test_compare_requires_adjudication(tmp_path: Path) -> None:
    ea, eb, ra, rb = _fixture(tmp_path, change_one=True)
    report = compare("v1", export_a=ea, export_b=eb, receipt_a=ra, receipt_b=rb)
    assert report["status"] == "a_b_annotations_complete_lexical_diff_requires_adjudication"
    assert report["difference_field_count"] == 1


def test_compare_empty_annotations_fails_closed(tmp_path: Path) -> None:
    ea, eb, ra, rb = _fixture(tmp_path)
    rows = json.loads(ea.read_text(encoding="utf-8"))
    rows[0]["annotations"] = []
    ea.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError):
        compare("v1", export_a=ea, export_b=eb, receipt_a=ra, receipt_b=rb)

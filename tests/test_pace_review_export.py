"""Exercise the offline annotation converter using deliberately synthetic task data."""

import hashlib
import json
import stat
from xml.etree import ElementTree as ET

import pytest

from benchmark.qa import label_studio_review as ls
from benchmark.qa.label_studio_review import (
    _annotation_result,
    _validate_config,
    build_r2_third_initial_config,
    build_r2_third_initial_tasks,
    export_r2_package,
    export_r2_third_initial,
)
from benchmark.pace_research.design_review import pilot_materials


def annotation_field(name, entries):
    return {"from_name": name, "type": "textarea", "value": {"text": entries}}


def test_lists_survive_all_entries_and_line_breaks_without_mutating_inputs(tmp_path):
    base, export, output = (tmp_path / name for name in ("blank", "raw", "package"))
    row = {"draft_question_id": "fixture"}
    annotation = {
        "result": [
            annotation_field("must_have", ["alpha", "beta\n gamma "]),
            annotation_field("forbidden_claims", ["one", "two"]),
            annotation_field("condition_change", ["first", "second"]),
            annotation_field("invariant_control", ["one\ntwo"]),
            annotation_field("derived_reason", ["a", "b"]),
            {"from_name": "applicability", "type": "choices", "value": {"choices": ["Unknown"]}},
        ]
    }
    task = {"data": row, "annotations": [annotation]}
    base.write_text(json.dumps({"rows": [row]}))
    export.write_text(json.dumps([task]))
    export_r2_package(export, base, output)
    (result,) = json.loads(output.read_text())["rows"]
    assert result["clinical_fields"] == {
        "适用性判定": "Unknown",
        "必需陈述": ["alpha", "beta", "gamma"],
        "禁止断言": ["one", "two"],
    }
    assert result["conditional_fields"] == {"应变项": ["first", "second"], "应保持项": ["one", "two"]}
    assert result["derived_relationship"]["理由"] == "a\nb"
    assert json.loads(base.read_text()) == {"rows": [row]}
    assert json.loads(export.read_text()) == [task]
    export.write_text(json.dumps([task, {**task, "data": {"draft_question_id": "unexpected"}}]))
    with pytest.raises(ValueError, match="roster"):
        export_r2_package(export, base, output)


@pytest.mark.parametrize(
    "fields",
    [
        [annotation_field("must_have", "abc")],
        [annotation_field("must_have", ["x", 1])],
        [annotation_field("must_have", ["x"]), annotation_field("must_have", ["y"])],
        [{"from_name": "applicability", "type": "choices", "value": {"choices": ["Unknown", "Applicable"]}}],
    ],
)
def test_ambiguous_annotations_never_silently_drop_or_replace_a_judgment(fields):
    with pytest.raises(ValueError):
        _annotation_result({"result": fields})


def test_r2_third_initial_tasks_match_the_blinded_first_read_allowlist():
    tasks = build_r2_third_initial_tasks()
    expected_codes = [
        line[3:] for line in pilot_materials.first_read().splitlines() if line.startswith("## ")
    ]
    assert len(tasks) == 27
    assert [task["data"]["worksheet_code"] for task in tasks] == expected_codes
    assert all(set(task["data"]) == {
        "worksheet_code", "question", "source_locators_html", "instructions_text"
    } for task in tasks)
    assert all("draft_question_id" not in task["data"] for task in tasks)
    assert all("family_id" not in task["data"] and "variant_type" not in task["data"] for task in tasks)
    assert all("closest_hist_id" not in str(task["data"]) for task in tasks)
    assert all("heuristic_score" not in str(task["data"]) for task in tasks)
    assert all("clinical_fields" not in str(task["data"]) for task in tasks)
    assert all("conditional_fields" not in str(task["data"]) for task in tasks)
    assert all("DOI " in task["data"]["source_locators_html"] for task in tasks)
    _validate_config(build_r2_third_initial_config())


def test_stop_independent_of_required_review_fields():
    root = ET.fromstring(build_r2_third_initial_config())
    assert root.find("./Choices[@name='independence_confirm']/Choice[@alias='cannot_confirm_stop']") is not None
    assert not root.findall("./View[@whenChoiceValue='cannot_confirm_stop']//*[@required]")
    gated = root.find("./View[@whenChoiceValue='confirmed']")
    assert gated.get("whenTagName") == "independence_confirm"
    assert len(gated.findall(".//*[@required='true']")) == 6


def _third_read_annotation(index):
    result = [
        {"from_name": name, "type": "choices", "value": {"choices": [option]}}
        for name, option in (
            ("independence_confirm", "confirmed"), ("intent", "answer"), ("source_check", "checked")
        )
    ] + [
        annotation_field("known_missing", ["已知事实与缺失条件"]),
        annotation_field("scope_use", ["适用范围及允许用途"]),
        annotation_field("obligations", ["测试甲\n测试乙", "测试丙"]),
        annotation_field("uncertainty_reason", ["无"]),
    ]
    for entry in result:
        entry["to_name"] = "worksheet_code" if entry["from_name"] == "independence_confirm" else "question"
        entry["origin"] = "manual"
    return {
        "id": index + 1000, "project": 101, "task": index, "completed_by": {"id": 7, "email": "test@invalid"},
        "created_at": "2026-12-20T12:00:00Z", "updated_at": "2026-12-20T12:00:00Z", "result": result,
    }


@pytest.fixture
def batch(tmp_path):
    tasks = [
        dict(task, id=i, project=101, annotations=[_third_read_annotation(i)], total_annotations=1)
        for i, task in enumerate(build_r2_third_initial_tasks(), start=1)
    ]
    receipt = tmp_path / "receipt.json"
    receipt.write_bytes(ls._pretty_bytes(ls._third_receipt(101, ls._third_roster(tasks, 101))))
    return tasks, receipt


def test_third_initial_export_locks_complete_independent_raw_reviews(tmp_path, batch):
    exported, receipt = batch
    export_path = tmp_path / "label-studio-export.json"
    output_path = tmp_path / "third-reader-initial.json"
    summary_path = tmp_path / "third-reader-initial.lock-manifest.json"
    exported[0]["annotations"][0]["result"][2]["value"]["choices"] = ["incomplete"]
    exported[0]["annotations"][0]["result"][-1]["value"]["text"] = ["待核页码"]
    del exported[1]["annotations"][0]["result"][0]["origin"]
    export_path.write_bytes(ls._pretty_bytes(exported[::-1]))
    result = export_r2_third_initial(export_path, output_path, summary_path, receipt_path=receipt)
    locked = json.loads(output_path.read_text(encoding="utf-8"))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert result["rows"] == len(locked["rows"]) == 27
    assert locked["scope"] == "development_only_independent_first_read_raw_judgments"
    assert locked["status"] == "locked_for_reconciliation_only_not_clinical_gold"
    assert all("family_id" not in row and "variant_type" not in row for row in locked["rows"])
    assert all(row["obligations"] == "测试甲\n测试乙\n测试丙" for row in locked["rows"])
    assert summary["independence_self_declared"] is True
    assert summary["independence_verified_by_software"] is False
    assert summary["pending_source_checks"] == summary["submissions_without_origin"] == 1
    assert summary["locked_sha256"] == hashlib.sha256(output_path.read_bytes()).hexdigest()
    assert summary["raw_export_sha256"] == hashlib.sha256(export_path.read_bytes()).hexdigest()
    assert summary["receipt_sha256"] == hashlib.sha256(receipt.read_bytes()).hexdigest()
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in (summary_path, output_path))
    assert "test@invalid" not in summary_path.read_text() + output_path.read_text()
    with pytest.raises(FileExistsError):
        export_r2_third_initial(export_path, output_path, receipt_path=receipt)


@pytest.mark.parametrize(
    "mutation, message",
    [
        ("missing", "all 27"), ("duplicate", "duplicate"), ("stop", "could not be confirmed"),
        ("id", "Duplicate"), ("project", "project"), ("wrong_target", "target"),
        ("unknown_source", "reason"), ("changed_data", "drift"), ("receipt", "receipt"),
        ("draft", "clean"), ("abandoned", "active"), ("mixed", "Mixed"), ("pred", "prediction"),
        ("imported", "provenance"), ("origin", "origin"), ("fields", "incomplete"),
        ("crossed", "provenance"), ("updated", "timestamps"), ("comment", "clean"),
    ],
)
def test_third_initial_rejects_changed_or_unblinded_exports(tmp_path, batch, mutation, message):
    exported, receipt = batch
    task = exported[0]
    ann = task["annotations"][0]
    result = ann["result"]
    if mutation == "missing":
        exported.pop()
    elif mutation == "duplicate":
        exported[-1] = task
    elif mutation == "stop":
        result[0]["value"]["choices"] = ["cannot_confirm_stop"]
        ann["result"] = result[:1]
        del exported[1:]
    elif mutation == "id":
        ann["id"] = exported[-1]["annotations"][0]["id"]
    elif mutation == "project":
        task["project"] += 1
    elif mutation == "wrong_target":
        result[-1]["to_name"] = "worksheet_code"
    elif mutation == "unknown_source":
        result[2]["value"]["choices"] = ["incomplete"]
    elif mutation == "changed_data":
        task["data"]["question"] += "x"
    elif mutation == "receipt":
        receipt.write_bytes(ls._pretty_bytes({**json.loads(receipt.read_bytes()), "tasks": 26}))
    elif mutation == "draft":
        task["drafts"] = [{}]
    elif mutation == "abandoned":
        ann["was_cancelled"] = True
    elif mutation == "mixed":
        ann["completed_by"] = 8
    elif mutation == "pred":
        task["predictions"] = [{}]
    elif mutation == "imported":
        ann["bulk_created"] = True
    elif mutation == "origin":
        result[0]["origin"] = "prediction"
    elif mutation == "fields":
        result.pop()
    elif mutation == "crossed":
        ann["task"] += 1
    elif mutation == "updated":
        ann["updated_at"] = "2026-11-19T00:00:00Z"
    elif mutation == "comment":
        task["comment_count"] = 1
    export_path = tmp_path / "export.json"
    export_path.write_bytes(ls._pretty_bytes(exported))
    with pytest.raises(ValueError, match=message):
        export_r2_third_initial(export_path, tmp_path / "locked.json", receipt_path=receipt)
    assert not (tmp_path / "locked.json").exists()


def test_repeated_upload_only_creates_one_project_and_never_appends(monkeypatch):
    projects, tasks = [], []

    def fake_api(base, key, method, path, payload=None, **kwargs):
        if method == "GET" and path.startswith("/api/projects/?"):
            return {"count": len(projects), "results": projects}
        if method == "POST" and path == "/api/projects/":
            projects.append(dict(payload, id=4, total_annotations_number=0, total_predictions_number=0))
            return projects[-1]
        if path == "/api/projects/4/":
            return dict(projects[0], task_number=len(tasks))
        if path.startswith("/api/tasks?"):
            return {"total": len(tasks), "tasks": tasks}
        assert method == "POST" and path.startswith("/api/projects/4/import?")
        tasks.extend(dict(t, id=i, project=4) for i, t in enumerate(payload, 1))

    monkeypatch.setattr(ls, "api_request", fake_api)
    args = ("http://localhost:8080", "test", ls.THIRD_TITLE, ls.THIRD_DESCRIPTION)
    receipt = ls.upload_third_initial(*args)
    assert receipt == ls.upload_third_initial(*args)
    assert len(projects) == 1 and len(tasks) == 27
    assert not projects[0]["show_skip_button"]
    projects[0]["total_annotations_number"] += 1
    with pytest.raises(ValueError, match="Do not reimport"):
        ls.upload_third_initial(*args)
    projects[0]["total_annotations_number"] -= 1
    tasks.pop()
    with pytest.raises(ValueError, match="all 27"):
        ls.upload_third_initial(*args)
    assert len(projects) == 1 and len(tasks) == 26


def test_personal_token_exchanged_once_and_never_sent_to_plain_remote_host(monkeypatch):
    calls = []

    def refresh(*args):
        calls.append(args)
        return {"access": "test-response"}

    monkeypatch.setattr(ls, "api_request", refresh)
    assert ls._api_token("http://localhost:8080", "a.b.c") == "Bearer test-response"
    assert ls._api_token("http://127.0.0.1:8080", "test-key") == "test-key"
    with pytest.raises(ValueError):
        ls._api_token("http://test.invalid", "a.b.c")
    assert calls == [("http://localhost:8080", "", "POST", "/api/token/refresh/", {"refresh": "a.b.c"})]


def test_manual_import_bound_before_reviews_only(tmp_path, batch):
    submitted, _ = batch
    raw, receipt, lock = (tmp_path / path for path in ("export", "receipt-ui", "private-lock"))
    raw.write_bytes(ls._pretty_bytes(submitted))
    with pytest.raises(ValueError, match="untouched"):
        ls.bind_unlabelled_export(raw, receipt)
    blank = [dict(t, annotations=[], total_annotations=0) for t in submitted]
    raw.write_bytes(ls._pretty_bytes(blank))
    result = ls.bind_unlabelled_export(raw, receipt)
    assert result["configuration_requires_manual_check"] and result["verified_tasks"] == 27
    raw.write_bytes(ls._pretty_bytes(submitted))
    assert export_r2_third_initial(raw, lock, receipt_path=receipt)["rows"] == 27
    assert json.loads((tmp_path / "private-lock.lock-manifest.json").read_bytes())["binding_source"] == "manual_blank_export"

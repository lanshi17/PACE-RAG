"""Tests for the v7 development-pilot A/B-opinion review task builder/uploader."""

from __future__ import annotations

import json
import hashlib

import pytest

from benchmark.qa import label_studio_review as ls
from pace_rag_eval.development_pilot_ab_review import (
    TITLE,
    DESCRIPTION,
    build_canonical_from_export,
    build_config,
    build_tasks,
    main,
    upload_ab_review,
)
from pace_rag_eval.development_pilot_signoff import (
    load_expected,
    render_gold_template,
)


def test_tasks_cover_only_the_21_eligible_questions_and_bind_codes():
    expected = load_expected()
    tasks = build_tasks()
    assert len(tasks) == 21
    codes = [task["data"]["worksheet_code"] for task in tasks]
    assert len(set(codes)) == 21
    assert set(codes) == {
        __import__("hashlib").sha256(qid.encode()).hexdigest()[:10]
        for qid in expected["eligible_question_ids"]
    }
    for task in tasks:
        data = task["data"]
        assert set(data) == {
            "worksheet_code",
            "question",
            "conditions_text",
            "variant_type",
            "candidate_evidence_ids_text",
            "evidence_html",
            "opinions_text",
            "instructions_text",
        }
        blob = json.dumps(data, ensure_ascii=False)
        assert "R2-DEV-GA-01" not in blob
        assert "R2-DEV-CE-02" not in blob
        assert "prior_A" not in blob and "prior_B" not in blob
        assert "意见甲" in data["opinions_text"] and "意见乙" in data["opinions_text"]
        assert "E-" in data["evidence_html"]


def test_config_is_valid_and_exposes_required_adjudication_fields():
    config = build_config()
    ls._validate_config(config)
    for name in (
        "applicability",
        "required_obligations",
        "forbidden_assertions",
        "conditional_change_obligations",
        "invariant_obligations",
        "decision_basis",
        "disposition",
    ):
        assert f'name="{name}"' in config


def test_cli_prepares_tasks_without_upload(tmp_path):
    tasks_out = tmp_path / "tasks.json"
    config_out = tmp_path / "form.xml"
    assert main(["--tasks-out", str(tasks_out), "--config-out", str(config_out)]) == 0
    assert json.loads(tasks_out.read_text(encoding="utf-8")) == build_tasks()
    ls._validate_config(config_out.read_text(encoding="utf-8"))


def test_repeated_upload_creates_one_project_and_rejects_started_or_changed_batch(monkeypatch):
    projects, tasks = [], []

    def fake_listing_and_creation(base, key, method, path, payload=None, **kwargs):
        if method == "GET" and path.startswith("/api/projects/?"):
            return {"count": len(projects), "results": projects}
        if method == "POST" and path == "/api/projects/":
            projects.append(
                dict(
                    payload,
                    id=4,
                    total_annotations_number=0,
                    total_predictions_number=0,
                )
            )
            return projects[-1]
        if path == "/api/projects/4/":
            return dict(projects[0], task_number=len(tasks))
        if path.startswith("/api/tasks?"):
            return {"total": len(tasks), "tasks": tasks}
        assert method == "POST" and path.startswith("/api/projects/4/import?")
        tasks.extend(dict(task, id=i, project=4) for i, task in enumerate(payload, 1))
        return {}

    monkeypatch.setattr(ls, "api_request", fake_listing_and_creation)
    first = upload_ab_review("http://localhost:8080", "test", TITLE, DESCRIPTION)
    second = upload_ab_review("http://localhost:8080", "test", TITLE, DESCRIPTION)
    assert first == second
    assert first["tasks"] == 21
    assert len(projects) == 1 and len(tasks) == 21
    assert projects[0]["show_skip_button"] is False
    assert projects[0]["show_annotation_history"] is False
    projects[0]["total_annotations_number"] += 1
    with pytest.raises(ValueError, match="Do not reimport"):
        upload_ab_review("http://localhost:8080", "test", TITLE, DESCRIPTION)
    projects[0]["total_annotations_number"] -= 1
    tasks.pop()
    with pytest.raises(ValueError, match="all 21"):
        upload_ab_review("http://localhost:8080", "test", TITLE, DESCRIPTION)
    assert len(projects) == 1 and len(tasks) == 20


def _resolved_export() -> list[dict]:
    tasks = build_tasks()
    template = render_gold_template()
    rows = {
        hashlib.sha256(row["draft_question_id"].encode()).hexdigest()[:10]: row
        for row in template["questions"]
    }
    exported = []
    for index, task in enumerate(tasks):
        row = rows[task["data"]["worksheet_code"]]
        variant = row["variant_type"]
        fields = {
            "applicability": {
                "text": [
                    f"{eid}=Applicable" for eid in row["candidate_evidence_ids"]
                ]
            },
            "required_obligations": {"text": [f"义务：{row['draft_question_id']}"]},
            "forbidden_assertions": {"text": [f"禁止：{row['draft_question_id']}"]},
            "conditional_change_obligations": {
                "text": ["条件改变义务"] if variant == "condition_change" else ["无"]
            },
            "invariant_obligations": {
                "text": ["等义保持义务"] if variant == "invariant_control" else ["无"]
            },
            "decision_basis": {"text": ["甲乙核对一致，按证据原文裁决"]},
            "disposition": {"choices": ["已裁决"]},
            "minutes": {"text": ["1"]},
        }
        result = [
            {
                "from_name": name,
                "to_name": "question",
                "type": "choices" if name == "disposition" else "textarea",
                "value": value,
            }
            for name, value in fields.items()
        ]
        exported.append(
            {
                "id": 14080 + index,
                "project": 111,
                "data": dict(task["data"]),
                "annotations": [
                    {
                        "id": 18185 + index,
                        "task": 14080 + index,
                        "project": 111,
                        "completed_by": 1,
                        "created_at": "2026-12-25T11:29:01Z",
                        "updated_at": "2026-12-25T11:29:01Z",
                        "result": result,
                    }
                ],
            }
        )
    return exported


def test_resolved_export_builds_canonical_gold_and_signoff(tmp_path):
    export_path = tmp_path / "export.json"
    export_path.write_text(
        json.dumps(_resolved_export(), ensure_ascii=False), encoding="utf-8"
    )

    gold, signoff, summary = build_canonical_from_export(export_path)

    assert summary == {
        "tasks": 21,
        "resolved": 21,
        "annotations": 21,
        "accounts": 1,
        "signed_at": "2026-12-25T11:29:01Z",
        "dispositions": ["已裁决"],
    }
    assert gold["status"] == "approved"
    assert gold["gold_frozen"] is True
    assert len(gold["questions"]) == 21
    assert signoff["clinical_signoff"] is True
    assert len(signoff["approved_question_ids"]) == 21


def test_unresolved_or_invalid_export_fails_closed(tmp_path):
    exported = _resolved_export()
    exported[0]["annotations"][0]["result"][-2]["value"]["choices"] = ["未决，需补核"]
    path = tmp_path / "pending.json"
    path.write_text(json.dumps(exported, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="not resolved"):
        build_canonical_from_export(path)

    exported = _resolved_export()
    exported[0]["annotations"][0]["result"][0]["value"]["text"] = ["E-MRI23=Unknown-ish"]
    path = tmp_path / "bad-applicability.json"
    path.write_text(json.dumps(exported, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid or duplicate applicability"):
        build_canonical_from_export(path)

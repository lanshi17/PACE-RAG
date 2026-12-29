"""Offline handoff rehearsals only. No real platform calls or private directory dependency."""

from copy import deepcopy
import json
import sqlite3
from xml.etree import ElementTree as ET

import pytest

from benchmark.pace_research.design_followup import reconcile
from benchmark.pace_research.design_review.audit import digest, read
from benchmark.pace_research.design_validation import (
    arbitration,
    custody,
    expert_records as er,
    isolation,
    platform_sql,
)
from benchmark.qa import label_studio_review as ls


def _choice(name, label, target="question"):
    return {
        "from_name": name,
        "type": "choices",
        "to_name": target,
        "value": {"choices": [label]},
    }


def _text(name, value, target="question"):
    return {
        "from_name": name,
        "type": "textarea",
        "to_name": target,
        "value": {"text": [value]},
    }


def _annotation(task, fields, time="2026-12-21T01:00:00+00:00"):
    return {
        "id": task["id"] + 1000000,
        "task": task["id"],
        "project": task["project"],
        "completed_by": 12,
        "created_at": time,
        "updated_at": time,
        "lead_time": None,
        "import_id": None,
        "was_cancelled": False,
        "bulk_created": False,
        "ground_truth": False,
        "parent_annotation": None,
        "parent_prediction": None,
        "result": fields,
    }


def _sql(tasks, settings):
    rows, completions = [], []
    for task in tasks:
        rows.append(
            {
                **{
                    k: task[k]
                    for k in (
                        "id",
                        "total_annotations",
                        "cancelled_annotations",
                        "comment_count",
                        "total_predictions",
                        "unresolved_comment_count",
                    )
                },
                "project_id": task["project"],
                "data": json.dumps(task["data"]),
                "meta": "{}",
                "is_labeled": int(bool(task["annotations"])),
            }
        )
        for ann in task["annotations"]:
            completions.append(
                {
                    **{
                        k: ann[k]
                        for k in (
                            "id",
                            "lead_time",
                            "import_id",
                            "was_cancelled",
                            "bulk_created",
                            "ground_truth",
                        )
                    },
                    **{
                        k + "_id": ann[k]
                        for k in (
                            "task",
                            "project",
                            "completed_by",
                            "parent_annotation",
                            "parent_prediction",
                        )
                    },
                    **{
                        k: ann[k].removesuffix("+00:00")
                        for k in ("created_at", "updated_at")
                    },
                    "result": json.dumps(ann["result"]),
                }
            )
    return {
        "format": "pace-r2-sql-readonly-v1",
        "project": [settings],
        "draft_count": 0,
        "tasks": rows,
        "annotations": completions,
    }


def _task(data, pid, tid):
    return {
        "id": tid,
        "project": pid,
        "data": data,
        "annotations": [],
        "total_annotations": 0,
        "cancelled_annotations": 0,
        "total_predictions": 0,
        "comment_count": 0,
        "unresolved_comment_count": 0,
    }


def _write(root, name, data):
    ls._private_write(root / name, ls._pretty_bytes(data))


def _materials():
    receipt = read(reconcile.RECEIPT)
    settings = {
        "id": 59,
        "title": ls.THIRD_TITLE,
        "description": ls.THIRD_DESCRIPTION,
        "label_config": ls.build_r2_third_initial_config(),
        "maximum_annotations": 1,
        "show_skip_button": False,
        "show_collab_predictions": False,
        "enable_empty_annotation": False,
        "show_annotation_history": False,
    }
    tasks = []
    for i, t in enumerate(ls.build_r2_third_initial_tasks()):
        record = _task(
            t["data"], 59, receipt["task_id_by_worksheet"][t["data"]["worksheet_code"]]
        )
        obligations = "\n".join(
            f"{k} | 当前 | 测试 | 测试用{str(k)} | test-only"
            for k in range(1, 5 + int(i < 2))
        )
        fields = [
            _choice("independence_confirm", "确认可以独立初读", "worksheet_code"),
            _choice("intent", "应答"),
            _choice("source_check", "已核对原文和版本"),
            _text("obligations", obligations),
            _text("known_missing", "synthetic | multiline\nkept"),
            _text("scope_use", "synthetic"),
            _text("uncertainty_reason", "synthetic"),
        ]
        record.update(total_annotations=1, annotations=[_annotation(record, fields)])
        tasks.append(record)
    detail = dict(
        settings,
        task_number=27,
        total_annotations_number=27,
        total_predictions_number=0,
    )
    return _sql(tasks, settings), tasks, detail, receipt


def _first(root):
    for name, data in zip(
        ("project59-sql.json", "full.json", "project59.json", "upload-receipt.json"),
        _materials(),
        strict=True,
    ):
        if name == "upload-receipt.json":
            (root / name).write_bytes(reconcile.RECEIPT.read_bytes())
        else:
            _write(root, name, data)
    custody.derive(root, root / "lock")
    return digest(root / "lock/custody-lock.json")


def _platform(pid):
    state = {"detail": None, "tasks": []}

    def api(action, path, data=None):
        if action == "GET" and path.startswith("/api/projects/?"):
            return {"count": 0, "results": []}
        if action == "POST" and path == "/api/projects/":
            assert state["detail"] is None
            state["detail"] = dict(data, id=pid)
            return state["detail"]
        if action == "GET" and path == f"/api/projects/{pid}/":
            return dict(
                state["detail"],
                task_number=len(state["tasks"]),
                total_predictions_number=0,
                total_annotations_number=0,
            )
        if (
            action == "POST"
            and path == f"/api/projects/{pid}/import?commit_to_project=true"
        ):
            assert all(set(t) == {"data"} for t in data) and not state["tasks"]
            state["tasks"] = [
                _task(t["data"], pid, i + 70000) for i, t in enumerate(data)
            ]
            return {}
        if (
            action == "GET"
            and path == f"/api/tasks?project={pid}&page_size=100&fields=all"
        ):
            return {"tasks": state["tasks"], "total": len(state["tasks"])}
        if (
            action == "GET"
            and path
            == f"/api/projects/{pid}/export?exportType=JSON&download_all_tasks=true"
        ):
            return state["tasks"][::-1]
        raise AssertionError("Unexpected platform action")

    return state, api


def _arbitration(root):
    sealed = _first(root)
    _write(
        root,
        "handover.json",
        {
            "technical_lock_sha256": sealed,
            "project": 59,
            "third_internal_expert_independent": True,
            "not_author_or_first_two_readers": True,
            "centralized_entry_confirmed": True,
            "signed_out_and_password_rotated": True,
            "known_unblinding_reported": False,
            "baseline_review_texts_checked": 557,
            "screen_signals": {"contact": 0, "other_signals": 0},
        },
    )
    reconcile.prepare(
        root / "lock/canonical-export.json",
        root / "lock/initial.json",
        root / "lock/initial.lock-manifest.json",
        root / "second",
        handover_reviewed=True,
    )
    state, api = _platform(60)
    snapshot = arbitration.publish(root, sealed_lock=sealed, api=api)
    blank = _sql(state["tasks"], state["detail"])
    _write(root, "project60-sql-at-verification.json", blank)
    for i, task in enumerate(state["tasks"]):
        fields = [
            _text(k, "test only\nline 2", "group") for k in reconcile.FIELDS_TO_REVIEW
        ]
        fields.append(
            _choice(
                "disposition",
                "未决，需补核" if i == 0 else "建议采用，送临床负责人复核",
                "group",
            )
        )
        task.update(
            total_annotations=1,
            annotations=[_annotation(task, fields, "2026-12-21T04:00:00+00:00")],
        )
    return snapshot, blank, _sql(state["tasks"], state["detail"])


def test_choice_normalization_is_exact_lossless_and_detects_a_partial_stop():
    _, raw, _, _ = _materials()
    original = deepcopy(raw)
    xml = ls.build_r2_third_initial_config()
    result, counts = custody.normalize(raw, xml, stop_field="independence_confirm")
    assert raw == original and counts == {
        "independence_confirm": 27,
        "source_check": 27,
        "intent": 27,
    }
    assert (
        result[0]["annotations"][0]["result"][4]
        == raw[0]["annotations"][0]["result"][4]
    )
    assert custody.normalize(result, xml) == (result, {})
    for label in ("无法确认，停止本批", "cannot_confirm_stop"):
        stop = {"annotations": [{"result": [_choice("independence_confirm", label)]}]}
        with pytest.raises(ValueError, match="Stop the entire batch"):
            custody.normalize([stop], xml, stop_field="independence_confirm")
    raw[0]["annotations"][0]["result"][1]["value"]["choices"] = ["应答 "]
    with pytest.raises(ValueError, match="unrecognized"):
        custody.normalize(raw, xml)


@pytest.mark.parametrize(
    "field",
    [
        "submitted",
        "duplicate",
        "time",
        "comment",
        "data",
        "predictions",
        "receipt",
        "config",
        "mixed",
        "draft",
    ],
)
def test_sql_match_requires_exact_contents_and_task_provenance(field):
    sql, tasks, project, receipt = _materials()
    if field == "submitted":
        sql["annotations"][0]["result"] = "[]"
    if field == "duplicate":
        sql["annotations"][0]["id"] = sql["annotations"][1]["id"]
    if field == "time":
        sql["annotations"][0]["updated_at"] = "2026-12-21T01:00:01"
    if field == "data":
        sql["tasks"][0]["data"] = "{}"
    if field == "comment":
        sql["tasks"][0]["comment_count"] = 1
    if field == "predictions":
        sql["tasks"][0]["total_predictions"] = 1
    if field == "draft":
        sql["draft_count"] = 1
    if field == "config":
        project["show_skip_button"] = True
    if field == "mixed":
        sql["annotations"][0]["completed_by_id"] = 6
    if field == "receipt":
        receipt["project_id"] = 39
    with pytest.raises(ValueError):
        custody.cross_check(sql, tasks, project, receipt)


def test_full_simulated_arbitration_receipt_lossless_recovery_and_no_gold(tmp_path):
    snapshot, blank, sql = _arbitration(tmp_path)
    assert er.check_blank_sql(tmp_path, snapshot, blank) == 9
    status = er.verify_private(tmp_path, snapshot)
    assert (
        status["empty_ledger"]["total_list_positions"],
        status["third_read"]["third_obligation_rows"],
    ) == (559, 110)
    assert not status["empty_ledger"]["gold_created"]
    _write(tmp_path, "submitted.json", sql)
    report = er.collect_sql(tmp_path, snapshot, tmp_path / "submitted.json")
    assert report["disposition_counts"] == {"resolved": 8, "pending": 1}
    assert not report["clinical_signoff"] and report["approved_gold"] == 0
    assert read(tmp_path / "second-derivation.json")[
        "exact_choice_label_conversions"
    ] == {"disposition": 9}
    locked = read(tmp_path / "second-lock.json")
    assert all(r["mapping"] == "test only\nline 2" for r in locked["records"].values())
    assert (
        not locked["gold_created"]
        and locked["receipt_sha256"] == snapshot["private_binding_sha256"]
    )
    with pytest.raises(FileExistsError):
        er.collect_sql(tmp_path, snapshot, tmp_path / "submitted.json")
    (tmp_path / "second-receipt.json").write_text("{}")
    with pytest.raises(ValueError, match="drift"):
        arbitration.verify_uploaded(tmp_path, snapshot)


def test_sql_return_rejects_partial_import_and_source_drift(tmp_path):
    snapshot, blank, sql = _arbitration(tmp_path)
    for key in (
        "total_predictions",
        "cancelled_annotations",
        "comment_count",
        "unresolved_comment_count",
    ):
        broken = deepcopy(sql)
        broken["tasks"][0][key] = 1
        with pytest.raises(ValueError):
            er.sql_export(broken, snapshot)
    with pytest.raises(ValueError):
        er.sql_export(blank, snapshot)
    with pytest.raises(ValueError):
        er.sql_export(sql, snapshot, expect_blank=True)
    with pytest.raises(ValueError):
        er.sql_export(dict(sql, annotations=sql["annotations"][:-1]), snapshot)
    with pytest.raises(ValueError):
        er.sql_export(dict(sql, draft_count=1), snapshot)
    sql["annotations"][0]["parent_prediction_id"] = 87
    _write(tmp_path, "bad.json", sql)
    with pytest.raises(ValueError):
        er.collect_sql(tmp_path, snapshot, tmp_path / "bad.json")
    assert (
        not (tmp_path / "second-from-sql.json").exists()
        and not (tmp_path / "second-lock.json").exists()
    )
    with (tmp_path / "full.json").open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError, match="drift"):
        arbitration.verify_uploaded(tmp_path, snapshot)


def test_third_ledger_preserves_every_original_row_and_requires_resolution(tmp_path):
    _first(tmp_path)
    path = tmp_path / "lock/initial.json"
    initial = read(path)

    def check(data):
        return er.check_ledger(data, initial, initial_sha256=digest(path))

    data = er.ledger(initial, initial_sha256=digest(path))
    assert check(data)["total_list_positions"] == 559
    fid = next(iter(data["C"]))
    for key in ("A", "C"):
        copy = deepcopy(data)
        if key == "C":
            copy["C"][fid]["base"]["positions"].pop("C/1")
        else:
            copy["AB"]["families"][fid]["cases"]["base"]["mapping"].popitem()
        with pytest.raises(ValueError):
            check(copy)
    family = data["AB"]["families"][fid]
    family.update(
        disposition="resolved",
        rationale="test",
        concepts={"T": {"statement": "test", "basis": "test"}},
    )
    for item in family["cases"].values():
        item.update(required=["T"], scope_and_use="test", intent="clarify")
        for entry in item["mapping"].values():
            entry["concepts"] = ["T"]
    with pytest.raises(ValueError, match="unmapped third-reader"):
        check(data)
    for item in data["C"][fid].values():
        item.update(source_disposition="dummy", condition_or_uncertainty_review="dummy")
        for entry in item["positions"].values():
            entry["reason"] = "test"
    status = check(data)
    assert (
        status["family_status"] == {"resolved": 1, "pending": 8}
        and not status["clinical_content_validated"]
    )
    data["C"][fid]["base"]["positions"]["C/1"]["line_sha256"] = "wrong"
    with pytest.raises(ValueError, match="original text changed"):
        check(data)


def test_sql_scope_transaction_and_table_allowlist():
    db = sqlite3.connect(":memory:")
    try:
        db.executescript("""
        CREATE TABLE project(id, title, label_config, description, show_skip_button,show_collab_predictions,
          enable_empty_annotation,maximum_annotations,show_annotation_history, deleted_at, unrelated);
        CREATE TABLE task(id, data,project_id,is_labeled,total_annotations,cancelled_annotations,
          total_predictions,comment_count,unresolved_comment_count,meta);
        CREATE TABLE task_completion(id,task_id,project_id,result,was_cancelled,ground_truth,created_at,updated_at,
          lead_time,completed_by_id,import_id,bulk_created,parent_annotation_id,parent_prediction_id);
        CREATE TABLE tasks_annotationdraft(task_id);
        INSERT INTO project(id,title,unrelated) VALUES (60,'a','do-not-include'),(61,'b','other-project');
        INSERT INTO task(id,project_id) VALUES (1,60),(2,61);
        INSERT INTO task_completion(id,project_id) VALUES (1,60),(2,61);
        INSERT INTO tasks_annotationdraft VALUES (1),(2),(2);
        """)
        for wrong in (None, True, 61, "60"):
            with pytest.raises(ValueError):
                platform_sql.snapshot(db, wrong)
        data = platform_sql.snapshot(db, 60)
        assert (
            not db.in_transaction and db.execute("PRAGMA query_only").fetchone()[0] == 1
        )
        assert "unrelated" not in data["project"][0] and data["draft_count"] == 1
        assert [len(data[k]) for k in ("project", "tasks", "annotations")] == [1, 1, 1]
        with pytest.raises(sqlite3.OperationalError):
            db.execute("INSERT INTO task(id) VALUES(3)")
    finally:
        db.close()


def _overlap(tmp_path):
    root = tmp_path / "review"
    seal = isolation.prepare(root)
    state, api = _platform(77)
    handover = {
        "preceding_batch_closed": True,
        "signed_out_and_rotated": True,
        "assigned_independent_reviewer": True,
        "no_known_unblinding": True,
    }
    with pytest.raises(ValueError):
        isolation.publish(
            root, seal, api, handover=dict(handover, preceding_batch_closed=False)
        )
    assert not state["tasks"] and not state["detail"]
    report = isolation.publish(root, seal, api, handover=handover)
    tasks = state["tasks"]
    history = read(root / "custodian-only.json")["history"]
    assert (
        report["blank_tasks"] == len(tasks) == 27 and not report["private_key_uploaded"]
    )
    for i, task in enumerate(tasks):
        assert set(task["data"]) == {"guide", "question", "worksheet_code", "history"}
        assert len(task["data"]["history"].split("\n\n")) == 98
        fields = [
            _choice("independence_confirm", "确认可独立复核", "worksheet_code"),
            _choice(
                "relation",
                "发现关联"
                if i == 0
                else "存在疑点或材料不足"
                if i == 1
                else "未发现同义、衍生或复用",
            ),
            _text("links", history[0][0] if i == 0 else "无"),
            _text("basis", "synthetic"),
            _text("minutes", "未知" if i else "1.5"),
        ]
        task.update(annotations=[_annotation(task, fields)], total_annotations=1)
    return root, seal, tasks, report["binding_sha256"]


def test_no_original_hints_or_ids_on_stem_review_and_no_silent_reassignment(tmp_path):
    root, seal, tasks, receipt = _overlap(tmp_path)
    targets, old = isolation.material()
    assert len(targets) * len(old) == 2646
    assert not any(q in (root / "tasks.json").read_text() for q in (targets | old))
    assert not any(
        q in (root / "tasks.json").read_text()
        for q in ("closest_hist_id", "question_id", "系统答案", "source_id")
    )
    assert set(seal["files"]) == {"tasks.json", "form.xml", "custodian-only.json"}
    xml = ET.fromstring(isolation.config())
    assert (
        len(xml.findall("./View[@whenChoiceValue='confirmed']//*[@required='true']"))
        == 4
    )
    assert not xml.findall(
        "./View[@whenChoiceValue='cannot_confirm_stop']//*[@required]"
    )
    _write(root, "full.json", tasks)
    output = isolation.collect(root, seal, root / "full.json", receipt_sha256=receipt)
    assert output["decisions"] == {"linked": 1, "uncertain": 1, "clear": 25}
    assert not output["isolation_verified"] and output["clinical_gold"] == 0
    with pytest.raises(FileExistsError):
        isolation.prepare(root)
    with pytest.raises(FileExistsError):
        isolation.collect(root, seal, root / "full.json", receipt_sha256=receipt)
    with (root / "custodian-only.json").open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError, match="drift"):
        isolation.inspect(root, seal)


@pytest.mark.parametrize(
    "field",
    [
        "stop",
        "contamination",
        "unknown",
        "settings",
        "missing",
        "minutes",
        "wrong_group",
        "account",
    ],
)
def test_stem_review_problems_not_negative_labels(tmp_path, field):
    root, seal, tasks, receipt = _overlap(tmp_path)
    ann = tasks[0]["annotations"][0]
    if field == "stop":
        ann["result"] = [
            _choice("independence_confirm", "无法确认，停止本批", "worksheet_code")
        ]
        tasks = tasks[:1]
    if field == "contamination":
        tasks[2]["data"]["hint"] = "x"
    if field == "unknown":
        ann["result"][2]["value"]["text"] = ["H00000"]
    if field == "settings":
        receipt = "0" * 64
    if field == "missing":
        tasks.pop()
    if field == "minutes":
        ann["result"][-1]["value"]["text"] = ["nan"]
    if field == "wrong_group":
        tasks[2]["project"] = 60
    if field == "account":
        ann["completed_by"] = 3
    _write(root, "full.json", tasks)
    with pytest.raises(
        ValueError, match="Stop the entire batch" if field == "stop" else None
    ):
        isolation.collect(root, seal, root / "full.json", receipt_sha256=receipt)
    assert not (root / "unhinted-lock.json").exists()


def test_source_page_review_complete_return_and_drift(tmp_path, monkeypatch):
    from benchmark.pace_research.design_validation import source_review as sr, handoff

    # Two synthetic local files cover every page. Do not copy the clinical PDFs to test directories.
    root = tmp_path / "sources"
    folder = tmp_path / "eval/src/benchmark/data/raw"
    folder.mkdir(parents=True)
    docs = {}
    for i in range(2):
        p = folder / f"{i}.pdf"
        p.write_bytes(bytes([i, 1, 2]))
        docs[digest(p)] = {"pdf_file": p.name, "page_count": 3}
    monkeypatch.setattr(sr, "REPO", tmp_path)
    monkeypatch.setattr(sr, "_manifest", lambda: docs)
    seal = sr.prepare(root)
    assert (
        seal["tasks"] == 2
        and seal["pages"] == 6
        and not seal["published_by_preparation"]
    )
    state, api = _platform(81)
    receipt = handoff.publish(
        root,
        seal,
        api,
        settings=sr.settings(),
        inspect=sr.inspect,
        handover={
            "preceding_batch_closed": True,
            "signed_out_and_rotated": True,
            "assigned_independent_reviewer": True,
            "no_known_unblinding": True,
        },
    )
    for task in state["tasks"]:
        assert task["data"].keys() == {"guide", "worksheet_code", "question"}
        fields = [
            _choice("independence_confirm", "确认可独立复核", "worksheet_code"),
            _choice("status", "仍有待核内容"),
            _text("edition", "test"),
            _text("dates", "test"),
            _text("pages", "1 | 背景 | test\n2 | 混合 | test\n3 | 待核 | test"),
            _text("relations", "test"),
            _text("minutes", "未知"),
        ]
        task.update(annotations=[_annotation(task, fields)], total_annotations=1)
    _write(root, "return.json", state["tasks"])
    result = sr.collect(
        root, seal, root / "return.json", receipt_sha256=receipt["binding_sha256"]
    )
    assert result["declared_page_roles"] == {"背景": 2, "混合": 2, "待核": 2}
    assert result["pending_documents"] == 2 and not result["metadata_updated"]
    next((root / "pdf").iterdir()).write_bytes(b"drift")
    with pytest.raises(ValueError, match="drift|changed"):
        sr.inspect(root, seal)


@pytest.mark.parametrize(
    "text",
    [
        "1|背景|test",
        "1|指南|x\n1|待核|y",
        "1|错误|x\n2|指南|y",
        "1|待核|\n2|指南|y",
        "0|背景|x\n1|指南|x",
        "1|背景|x\n3|背景|x",
    ],
)
def test_bad_page_rows_remain_unresolved(text):
    from benchmark.pace_research.design_validation import source_review as sr

    with pytest.raises(ValueError):
        sr.parse_pages(text, 2)

"""Prepare/upload the whole-family rewrite review for the two excluded families.

GA-01 and CE-02 were excluded as confirmed reuse.  This task asks the reviewer
to propose a whole-family rewrite (three variants) that does not reuse the
historical question, while keeping the same public evidence base.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmark.qa import label_studio_review as ls  # noqa: E402
from pace_rag_eval.development_pilot_signoff import (  # noqa: E402
    ADJUDICATION,
    DEV_FAMILIES,
    EVIDENCE_CANDIDATES,
)

TITLE = "PACE R2 开发试标｜被排除两族整族改写复核 v2（GA-01、CE-02 含历史复用题）"
DESCRIPTION = (
    "仅限本轮指定出题/复核人。GA-01 与 CE-02 已被终裁认定为整族复用并排除出试标池；"
    "请基于同一公开证据为两族各提出全新三变体（base/condition_change/invariant_control），"
    "明确不与历史复用题重叠。本任务不创建 gold，不调用模型或网络，不授权隐藏执行。"
)
SCOPE = "development_only_excluded_family_whole_rewrite_review"
SCHEMA_VERSION = "pace-dev-pilot-family-rewrite-upload-v2"
QA_DATASET_DIR = EVAL_ROOT / "src/benchmark/qa/dataset"
INSTRUCTIONS = "\n".join(
    [
        "这两个家族已被 2026-12-23 终裁认定为整族复用：GA-01 复用 PU-L4-004，CE-02 复用 PU-L1-019。",
        "请按同一公开证据提出整族改写：必须同时保留三个变体：base、condition_change、invariant_control。",
        "base 与 invariant_control 语义等义、只换措辞；condition_change 仅改变一个可核事实。",
        "不得复用历史题的核心情境、措辞、must-have 义务或派生关系；任务中给出了历史复用题全文与关键义务，请逐项确认新族与其不重叠。",
        "每项填写：",
        "1. new_base_question、new_base_conditions（JSON 条件对象）",
        "2. new_condition_question、new_condition_conditions（JSON）、change_axis（改变的单一字段）",
        "3. new_invariant_question、new_invariant_conditions（JSON）",
        "4. rewrite_basis：与旧族及复用历史题的差异、证据支持与可判义务。",
        "不得填写姓名或账号；提交后不回改；如无法改写给出 uncertainty_reason。",
    ]
)


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _evidence_html(candidate_ids: list[str]) -> str:
    records = {
        row["evidence_id"]: row
        for row in json.loads(EVIDENCE_CANDIDATES.read_text(encoding="utf-8"))["records"]
    }
    blocks = []
    for eid in candidate_ids:
        item = records.get(eid)
        if item is None:
            raise ValueError(f"unknown evidence id: {eid}")
        meta = " / ".join(
            [
                f"evidence_id: {item['evidence_id']}",
                f"source_id: {item.get('source_id')}",
                f"document_version: {item.get('document_version')}",
                f"page: {item.get('page_start')}-{item.get('page_end')}",
                f"anchor_id: {item.get('evidence_store_anchor_id')}",
            ]
        )
        excerpt = html.escape(str(item.get("excerpt") or ""))
        blocks.append(
            f'<div class="evidence"><div><b>{html.escape(meta)}</b></div>'
            f'<pre style="white-space:pre-wrap">{excerpt}</pre></div>'
        )
    return "".join(blocks)


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 开发试标 · 整族改写复核（GA-01、CE-02）"/>
  <Text name="instructions" value="$instructions_text"/>
  <Header value="家族"/>
  <Text name="family_id" value="$family_id"/>
  <Text name="task_id" value="$task_id"/>
  <Text name="reused_history_question_id" value="$reused_history_question_id"/>
  <Header value="历史复用题（禁止复用其情境/措辞/义务）"/>
  <Text name="history_question" value="$history_question_text"/>
  <Text name="history_meta" value="$history_meta_text"/>
  <Header value="原族（已认定复用，仅参考）"/>
  <Text name="original_base_question" value="$original_base_question"/>
  <Text name="original_condition_question" value="$original_condition_question"/>
  <Text name="original_invariant_question" value="$original_invariant_question"/>
  <Text name="original_change_axis" value="$original_change_axis"/>
  <Header value="公开证据原文"/>
  <HyperText name="evidence" value="$evidence_html"/>
  <Header value="整族改写稿（全部必填）"/>
  <TextArea name="new_base_question" toName="family_id" rows="4" editable="true" required="true"/>
  <TextArea name="new_base_conditions" toName="family_id" rows="3" editable="true" required="true"/>
  <TextArea name="new_condition_question" toName="family_id" rows="4" editable="true" required="true"/>
  <TextArea name="new_condition_conditions" toName="family_id" rows="3" editable="true" required="true"/>
  <TextArea name="change_axis" toName="family_id" rows="2" editable="true" required="true"/>
  <TextArea name="new_invariant_question" toName="family_id" rows="4" editable="true" required="true"/>
  <TextArea name="new_invariant_conditions" toName="family_id" rows="3" editable="true" required="true"/>
  <TextArea name="rewrite_basis" toName="family_id" rows="5" editable="true" required="true"/>
  <TextArea name="uncertainty_reason" toName="family_id" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="family_id" rows="1" editable="true" required="false"/>
</View>"""


def _history_records() -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for name in ("sample_questions.json", "sample_questions_l4_safety.json", "preclinical_challenge_draft.json"):
        path = QA_DATASET_DIR / name
        if not path.is_file():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        rows = payload if isinstance(payload, list) else payload.get("questions") or payload.get("records") or []
        for row in rows:
            if isinstance(row, dict) and row.get("question_id"):
                records[str(row["question_id"])] = row
    return records


def build_tasks() -> list[dict[str, Any]]:
    dev = json.loads(DEV_FAMILIES.read_text(encoding="utf-8"))
    adjudication = json.loads(ADJUDICATION.read_text(encoding="utf-8"))
    history = _history_records()
    reuse_by_family: dict[str, list[str]] = {}
    for row in adjudication["adjudication"]["excluded_families"]:
        reuse_by_family.setdefault(row["scenario_family_id"], []).append(
            str(row.get("reuse_history_question_id"))
        )
    records = {
        row["scenario_family_id"]: row
        for row in dev["records"]
        if row["scenario_family_id"] in ("R2-DEV-GA-01", "R2-DEV-CE-02")
    }
    tasks = []
    for family in sorted(records):
        record = records[family]
        variants = {row["variant_type"]: row for row in record["variants"]}
        if set(variants) != {"base", "condition_change", "invariant_control"}:
            raise ValueError(f"{family}: incomplete variants")
        history_ids = sorted(set(reuse_by_family.get(family, [])))
        if not history_ids:
            raise ValueError(f"{family}: missing historical reuse question id")
        history_rows = [history.get(hid) for hid in history_ids]
        if any(row is None for row in history_rows):
            raise ValueError(f"{family}: historical reuse question text not found")
        history_text = "\n\n".join(
            f"[{row['question_id']}] {row['question']}"
            + (f"\n场景：{row.get('clinical_scenario')}" if row.get("clinical_scenario") else "")
            + (f"\nmust_have: {json.dumps(row.get('must_have_statements') or [], ensure_ascii=False)}" if row.get("must_have_statements") else "")
            for row in history_rows
        )
        tasks.append(
            {
                "data": {
                    "family_id": family,
                    "task_id": record.get("task_id") or "",
                    "reused_history_question_id": ",".join(history_ids),
                    "history_question_text": history_text,
                    "history_meta_text": json.dumps(
                        [
                            {
                                "question_id": row["question_id"],
                                "question_type": row.get("question_type"),
                                "difficulty": row.get("difficulty"),
                                "clinical_scenario": row.get("clinical_scenario"),
                            }
                            for row in history_rows
                        ],
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    "original_base_question": variants["base"]["question"],
                    "original_condition_question": variants["condition_change"]["question"],
                    "original_invariant_question": variants["invariant_control"]["question"],
                    "original_change_axis": str(record.get("change_axis") or ""),
                    "evidence_html": _evidence_html(list(record["candidate_evidence_ids"])),
                    "instructions_text": INSTRUCTIONS,
                }
            }
        )
    if len(tasks) != 2:
        raise ValueError("rewrite roster must contain GA-01 and CE-02")
    ls._validate_config(build_config())
    return tasks


def _roster(tasks: list[dict[str, Any]], project_id: int) -> dict[str, int]:
    expected = {task["data"]["family_id"]: task["data"] for task in build_tasks()}
    if len(tasks) != 2:
        raise ValueError("rewrite export must contain 2 tasks")
    mapping = {}
    for task in tasks:
        data = task.get("data") or {}
        family = data.get("family_id")
        if family not in expected or family in mapping or ls._id(task.get("id")) in mapping.values():
            raise ValueError("unknown or duplicate rewrite family/task ID")
        if ls._id(task.get("project")) != project_id or data != expected[family]:
            raise ValueError("rewrite project or task content drift")
        if task.get("predictions") or task.get("total_predictions") or task.get("meta"):
            raise ValueError("unexpected prediction or metadata in rewrite task")
        mapping[family] = ls._id(task.get("id"))
    return dict(sorted(mapping.items()))


def upload_rewrite(api_base: str, token: str, *, tasks_out: Path | None = None, config_out: Path | None = None, receipt_out: Path | None = None) -> dict[str, Any]:
    tasks = build_tasks()
    config = build_config()
    if tasks_out is not None:
        tasks_out.parent.mkdir(parents=True, exist_ok=True)
        tasks_out.write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if config_out is not None:
        config_out.parent.mkdir(parents=True, exist_ok=True)
        config_out.write_text(config, encoding="utf-8")
    query = ls.parse.urlencode({"title": TITLE, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("Narrow the project title before trying to create a batch")
    matches = [project for project in listing["results"] if project["title"] == TITLE]
    if len(matches) > 1:
        raise ValueError("Ambiguous rewrite project title")
    project = matches[0] if matches else ls.create_project(
        api_base, token, TITLE, DESCRIPTION, config, maximum_annotations=1, first_read=True
    )
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        expected_meta = {
            "id": project_id,
            "title": TITLE,
            "description": DESCRIPTION,
            "label_config": config,
            "maximum_annotations": 1,
            "show_skip_button": False,
            "enable_empty_annotation": False,
            "show_collab_predictions": False,
            "show_annotation_history": False,
            "total_annotations_number": 0,
            "total_predictions_number": 0,
        }
        if any(details.get(k) != v for k, v in expected_meta.items()) or details.get("expert_instruction"):
            raise ValueError("Rewrite project config differs or review has begun. Do not reimport")
        result = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(
            t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count")
            for t in rows
        ):
            raise ValueError("Incomplete or previously reviewed rewrite batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    roster = _roster(rows, project_id)
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "project_id": project_id,
        "tasks": len(roster),
        "task_id_by_family": roster,
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": SCOPE,
        "maximum_annotations": 1,
        "human_labels_uploaded": 0,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
        "adjudication_sha256": hashlib.sha256(ADJUDICATION.read_bytes()).hexdigest(),
    }
    if receipt_out is not None:
        ls._private_write(receipt_out, _pretty(receipt))
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080")
    parser.add_argument("--tasks-out", type=Path)
    parser.add_argument("--config-out", type=Path)
    parser.add_argument("--receipt-out", type=Path)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    tasks = build_tasks()
    config = build_config()
    if args.tasks_out:
        args.tasks_out.parent.mkdir(parents=True, exist_ok=True)
        args.tasks_out.write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.config_out:
        args.config_out.parent.mkdir(parents=True, exist_ok=True)
        args.config_out.write_text(config, encoding="utf-8")
    summary = {"title": TITLE, "tasks": len(tasks), "config_valid": True, "uploaded": False}
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit("Set LABEL_STUDIO_TOKEN in the environment or ignored eval/src/benchmark/.env")
        access = ls._api_token(args.api_base, token)
        dest = args.receipt_out or REPO_ROOT / "tmp/pace-r2-family-rewrite-project.json"
        receipt = upload_rewrite(
            args.api_base, access, tasks_out=args.tasks_out, config_out=args.config_out, receipt_out=dest
        )
        summary.update(
            {
                "uploaded": True,
                "project_id": receipt["project_id"],
                "verified_tasks": receipt["tasks"],
                "receipt": str(dest),
                "reviewer_path": f"/projects/{receipt['project_id']}/data?labeling=1",
            }
        )
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

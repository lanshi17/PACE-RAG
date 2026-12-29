"""Upload the review task for mapping development families to coverage strata and predeclaring the supplementary batch."""

from __future__ import annotations

import argparse
import hashlib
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
from pace_rag_eval.development_pilot_signoff import DEV_FAMILIES  # noqa: E402

TITLE = "PACE R2 开发试标｜配额层映射与补充开发批预声明复核（5 任务层）"
DESCRIPTION = (
    "仅限本轮指定复核人。请基于 task_blueprint 的 coverage_dimension 与当前开发族，"
    "逐任务给出 7 个合格/候选开发族的 coverage_dimension 映射、缺失层清单与在看任何结果前的"
    "补充开发批预声明草案。本任务不创建题面/gold，不调用模型或网络，不授权隐藏执行。"
)
SCOPE = "development_only_stratum_mapping_and_supplementary_batch_predeclaration"
SCHEMA_VERSION = "pace-dev-pilot-stratum-mapping-review-upload-v1"
TASK_BLUEPRINT = EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1/task_blueprint.json"
HIDDEN_ALLOCATION = EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_allocation.json"
INSTRUCTIONS = "\n".join(
    [
        "目标：为 16 个 coverage_dimension 配额层建立冻结的开发族归属，并预先列出补充开发批。",
        "当前开发族只带 task_id、没有冻结的 coverage_dimension 字段；请为每个 task 下的现有开发族/候选族逐项指定层。",
        "每行 family_assignments：family_id | task_id | coverage_dimension | status/role | rationale（每个现有/候选族恰好一行）。",
        "missing_coverage_dimensions：coverage_dimension | current_family_count | needed_additional_families | notes；",
        "  pilot_simulation 要求每层至少 2 个族；若当前不足 2 个，请在 needed_additional_families 写明差额。",
        "supplementary_family_specs：proposed_family_id | coverage_dimension | source_evidence_ids | intended_change_axis | status；",
        "  所有补充族必须在看到任何结果前预声明，不得复用隐藏题或按结果选择；无具体提案行则写“无”。",
        "不得修改现有题面/gold；不填写姓名或账号；整题一次提交，不回改。",
    ]
)


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 开发试标 · 配额层映射与补充开发批预声明"/>
  <Text name="instructions" value="$instructions_text"/>
  <Header value="任务层与蓝图范围"/>
  <Text name="task_id" value="$task_id"/>
  <Text name="task_context" value="$task_context_text"/>
  <Header value="当前开发族与候选族"/>
  <Text name="current_families" value="$current_families_text"/>
  <Header value="预声明内容（全部必填；无提案写“无”）"/>
  <TextArea name="family_assignments" toName="task_id" rows="8" editable="true" required="true"/>
  <TextArea name="missing_coverage_dimensions" toName="task_id" rows="8" editable="true" required="true"/>
  <TextArea name="supplementary_family_specs" toName="task_id" rows="5" editable="true" required="true"/>
  <TextArea name="rationale" toName="task_id" rows="5" editable="true" required="true"/>
  <TextArea name="uncertainty_reason" toName="task_id" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="task_id" rows="1" editable="true" required="false"/>
</View>"""


def build_tasks() -> list[dict[str, Any]]:
    blueprint = json.loads(TASK_BLUEPRINT.read_text(encoding="utf-8"))
    allocation = json.loads(HIDDEN_ALLOCATION.read_text(encoding="utf-8"))
    dev = json.loads(DEV_FAMILIES.read_text(encoding="utf-8"))
    quota = {}
    for slot in allocation["slots"]:
        dim = slot["coverage_dimension"]
        quota[dim] = quota.get(dim, 0) + 1
    records_by_task: dict[str, list[dict[str, Any]]] = {}
    for row in dev["records"]:
        records_by_task.setdefault(row.get("task_id") or "", []).append(row)
    tasks = []
    for task in blueprint["tasks"]:
        tid = task["task_id"]
        dims = task["coverage_dimensions"]
        context = {
            "task_name": task.get("name"),
            "scope": task.get("scope"),
            "coverage_dimensions": [
                {"coverage_dimension": dim, "hidden_slot_quota": quota.get(dim, 0)} for dim in dims
            ],
            "planned_dev_families": task.get("planned_dev_families"),
            "planned_hidden_families": task.get("planned_hidden_families"),
        }
        current_lines = []
        for row in sorted(records_by_task.get(tid, []), key=lambda x: x["scenario_family_id"]):
            current_lines.append(
                f"{row['scenario_family_id']} | status={row.get('status')} | template={row.get('clinical_template_id')} | "
                f"change_axis={row.get('change_axis')} | variants={len(row.get('variants') or [])} | "
                f"evidence={','.join(row.get('candidate_evidence_ids') or [])}"
            )
        if tid == "CE":
            current_lines.append(
                "R2-DEV-CE-02-R2 (rewrite candidate) | status=rewrite_draft_ready_for_gold_review | "
                "change_axis=chart_instruction_concordance | evidence=E-GROWTH,E-REPORT,E-CALIPER"
            )
        if tid == "GA":
            current_lines.append(
                "R2-DEV-GA-01-R2 (rewrite candidate) | status=blocked_missing_new_evidence | "
                "previous change_axis=dating_source | evidence=E-AMNIO"
            )
        if tid == "VC":
            current_lines.append(
                "R2-DEV-VC-02 (placeholder) | status=blocked_missing_bilateral_sources | variants=0 | "
                "requires new two-sided true-conflict sources"
            )
        tasks.append(
            {
                "data": {
                    "task_id": tid,
                    "instructions_text": INSTRUCTIONS,
                    "task_context_text": json.dumps(context, ensure_ascii=False, sort_keys=True),
                    "current_families_text": "\n".join(current_lines),
                }
            }
        )
    if len(tasks) != 5:
        raise ValueError("expected 5 task-level mapping tasks")
    ls._validate_config(build_config())
    return tasks


def upload_mapping(api_base: str, token: str, *, tasks_out: Path | None = None, config_out: Path | None = None, receipt_out: Path | None = None) -> dict[str, Any]:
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
        raise ValueError("Narrow project title before creating mapping batch")
    matches = [p for p in listing["results"] if p["title"] == TITLE]
    if len(matches) > 1:
        raise ValueError("ambiguous stratum mapping project title")
    project = matches[0] if matches else ls.create_project(api_base, token, TITLE, DESCRIPTION, config, maximum_annotations=1, first_read=True)
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        meta = {"id": project_id, "title": TITLE, "description": DESCRIPTION, "label_config": config, "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False, "show_collab_predictions": False, "show_annotation_history": False, "total_annotations_number": 0, "total_predictions_number": 0}
        if any(details.get(k) != v for k, v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("mapping project config differs or review has begun. Do not reimport")
        result = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count") for t in rows):
            raise ValueError("incomplete or previously reviewed mapping batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    expected = {task["data"]["task_id"]: task["data"] for task in tasks}
    if len(rows) != 5:
        raise ValueError("mapping export must contain 5 tasks")
    roster = {}
    for task in rows:
        data = task.get("data") or {}
        tid = data.get("task_id")
        if tid not in expected or tid in roster or ls._id(task.get("project")) != project_id or data != expected[tid]:
            raise ValueError("mapping project or task content drift")
        roster[tid] = ls._id(task.get("id"))
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "project_id": project_id,
        "tasks": len(roster),
        "task_id_by_task_layer": dict(sorted(roster.items())),
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": SCOPE,
        "maximum_annotations": 1,
        "human_labels_uploaded": 0,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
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
        dest = args.receipt_out or REPO_ROOT / "tmp/pace-r2-stratum-mapping-project.json"
        receipt = upload_mapping(args.api_base, access, tasks_out=args.tasks_out, config_out=args.config_out, receipt_out=dest)
        summary.update({"uploaded": True, "project_id": receipt["project_id"], "verified_tasks": receipt["tasks"], "receipt": str(dest), "reviewer_path": f"/projects/{receipt['project_id']}/data?labeling=1"})
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
